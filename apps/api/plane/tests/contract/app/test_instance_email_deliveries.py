# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""God mode Mail page: the delivery log and the test mail that lands in it (PLANE-42)."""

import smtplib
import uuid
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from plane.db.models import EmailDelivery, User
from plane.license.models import Instance, InstanceAdmin

pytestmark = pytest.mark.contract

URL = "/api/instances/email-deliveries/"
TEST_URL = "/api/instances/email-credentials-check/"
CONFIG = "plane.utils.mail.get_email_configuration"
# host, user, password, port, tls, ssl, from
SMTP = ("smtp.example.org", "plane@example.org", "secret", "587", "1", "0", "")


@pytest.fixture
def admin(db, create_user):
    instance = Instance.objects.create(
        instance_name="Test",
        instance_id=str(uuid.uuid4()),
        current_version="1.0.0",
        last_checked_at=timezone.now(),
        is_setup_done=True,
    )
    return InstanceAdmin.objects.create(instance=instance, user=create_user, role=20)


def delivery(status="sent", kind="test", recipient="a@example.org", age=timedelta(minutes=1), took=None, **fields):
    row = EmailDelivery.objects.create(kind=kind, recipient=recipient, status=status, attempts=1, **fields)
    created = timezone.now() - age
    EmailDelivery.objects.filter(pk=row.pk).update(
        created_at=created, sent_at=created + took if took is not None else None
    )
    return row


@pytest.mark.django_db
class TestDeliveryLog:
    def test_counts_median_reason_and_recipient(self, session_client, admin):
        User.objects.create(email="sophie@example.org", username="sophie", first_name="Sophie", last_name="Wagner")
        delivery(took=timedelta(seconds=1))
        delivery(took=timedelta(seconds=3), recipient="Sophie@example.org")
        delivery(
            status="failed",
            kind="password_reset",
            last_error="SMTPRecipientsRefused: {'x@example.org': (550, b'mailbox unavailable')}",
        )
        delivery(status="retrying", kind="password_reset", last_error="SMTPServerDisconnected: gone")
        delivery(status="failed", age=timedelta(days=3), last_error="No sender address: set the From address")

        response = session_client.get(URL)

        assert response.status_code == 200, response.data
        data = response.data
        assert data["last_24_hours"] == {"sending": 0, "retrying": 1, "sent": 2, "failed": 1}
        assert data["totals"] == {"sending": 0, "retrying": 1, "sent": 2, "failed": 2}
        assert data["median_seconds"] == 2.0
        assert data["last_failure"] == "550 mailbox unavailable"
        assert data["kinds"] == ["password_reset", "test"]
        assert data["max_tries"] == 6
        assert data["retry_window_seconds"] == 1860
        assert data["retention_days"] == 7
        assert data["next_before"] is None
        reasons = [row["reason"] for row in data["results"]]
        assert "550 mailbox unavailable" in reasons
        assert "gone" in reasons
        assert "No sender address: set the From address" in reasons
        known = [row["recipient_user"] for row in data["results"] if row["recipient"] == "Sophie@example.org"]
        assert known == [{"display_name": "Sophie Wagner", "avatar_url": None}]
        unknown = [row["recipient_user"] for row in data["results"] if row["recipient"] == "a@example.org"]
        assert set(unknown) == {None}

    def test_filters_by_status_and_kind_and_counts_within_the_kind(self, session_client, admin):
        delivery(status="failed", kind="password_reset")
        delivery(status="sent", kind="password_reset")
        delivery(status="failed", kind="test")

        response = session_client.get(URL, {"status": "failed", "kind": "password_reset"})

        assert [(r["status"], r["kind"]) for r in response.data["results"]] == [("failed", "password_reset")]
        assert response.data["totals"] == {"sending": 0, "retrying": 0, "sent": 1, "failed": 1}

    def test_pages_backwards_with_before(self, session_client, admin):
        for minutes in (1, 2, 3):
            delivery(recipient=f"{minutes}@example.org", age=timedelta(minutes=minutes))

        with patch("plane.license.api.views.mail.PAGE_SIZE", 2):
            first = session_client.get(URL)
            second = session_client.get(URL, {"before": first.data["next_before"].isoformat()})

        assert [r["recipient"] for r in first.data["results"]] == ["1@example.org", "2@example.org"]
        assert [r["recipient"] for r in second.data["results"]] == ["3@example.org"]
        assert second.data["next_before"] is None

    def test_a_broken_cursor_is_refused(self, session_client, admin):
        assert session_client.get(URL, {"before": "yesterday"}).status_code == 400

    def test_the_last_test_mail(self, session_client, admin):
        assert session_client.get(URL).data["last_test"] is None
        delivery(status="sent", age=timedelta(hours=2), took=timedelta(seconds=1))
        delivery(status="failed", last_error="TimeoutError: slow")
        delivery(status="sent", kind="password_reset", age=timedelta(seconds=1))

        last = session_client.get(URL).data["last_test"]

        assert (last["status"], last["reason"]) == ("failed", "slow")

    def test_only_an_instance_admin_reads_it(self, session_client, db, create_user):
        assert session_client.get(URL).status_code == 403


@pytest.mark.django_db
class TestTestMail:
    def test_lands_in_the_delivery_log(self, session_client, admin, mailoutbox):
        with patch(CONFIG, return_value=SMTP):
            response = session_client.post(TEST_URL, {"receiver_email": "me@example.org"}, format="json")

        assert response.status_code == 200, response.data
        assert [m.to for m in mailoutbox] == [["me@example.org"]]
        row = EmailDelivery.objects.get()
        assert (row.kind, row.recipient, row.status) == ("test", "me@example.org", "sent")

    def test_a_refusal_answers_with_its_reason_and_is_recorded(self, session_client, admin):
        refused = smtplib.SMTPAuthenticationError(535, b"bad credentials")
        with (
            patch(CONFIG, return_value=SMTP),
            patch("django.core.mail.EmailMultiAlternatives.send", side_effect=refused),
        ):
            response = session_client.post(TEST_URL, {"receiver_email": "me@example.org"}, format="json")

        assert response.status_code == 400
        assert response.data == {"error": "Invalid credentials provided"}
        assert EmailDelivery.objects.get().status == "failed"

    def test_without_a_sender_it_says_so(self, session_client, admin):
        with patch(CONFIG, return_value=("smtp.example.org", "apikey", "x", "587", "1", "0", "")):
            response = session_client.post(TEST_URL, {"receiver_email": "me@example.org"}, format="json")

        assert response.status_code == 400
        assert "sender" in response.data["error"]
        assert EmailDelivery.objects.get().status == "failed"

    def test_an_overlong_address_is_refused(self, session_client, admin):
        response = session_client.post(TEST_URL, {"receiver_email": "a" * 320 + "@example.org"}, format="json")

        assert response.status_code == 400
        assert not EmailDelivery.objects.exists()
