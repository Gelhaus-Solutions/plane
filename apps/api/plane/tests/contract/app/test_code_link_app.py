# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The code link (E33): GitHub's signed deliveries link branches, commits and pull requests to work items, a change
on the default branch moves the item to Review (D28), and the drift digest lists what the code and Plane disagree on."""

import json
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone
from rest_framework import status

from plane.bgtasks.code_link_task import build_code_link_digests, process_github_event
from plane.db.models import (
    AuditEvent,
    CodeLink,
    CodeLinkDigest,
    GithubAppInstallation,
    GithubAppRepository,
    GithubWebhookDelivery,
    Issue,
    IssueComment,
    Project,
    ProjectMember,
    State,
    Workspace,
    WorkspaceMember,
    User,
)
from plane.utils import code_link, code_link_drift, github_app, work_brief
from plane.utils.state_groups import default_states

pytestmark = pytest.mark.contract

SECRET = "whsec-test"
REPO = "Gelhaus-Solutions/plane"
INSTALLATION = 4242


@pytest.fixture(autouse=True)
def celery(mock_celery):
    """Nothing here reaches a broker: the move to Review announces itself through tasks."""
    return mock_celery


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Plane", identifier="PLN", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    for state in default_states(project):
        state.save()
    return project


def state_named(project, name):
    return State.objects.get(project=project, name=name)


@pytest.fixture
def item(project, create_user):
    return Issue.objects.create(
        name="Link the code", project=project, state=state_named(project, "In Progress"), created_by=create_user
    )


@pytest.fixture
def installation(db, workspace):
    row = GithubAppInstallation.objects.create(
        installation_id=INSTALLATION,
        workspace=workspace,
        account_login="Gelhaus-Solutions",
        account_type="Organization",
    )
    GithubAppRepository.objects.create(installation=row, github_id=1, full_name=REPO, default_branch="main")
    return row


def push(ref, messages, installation_id=INSTALLATION, deleted=False):
    return {
        "ref": ref,
        "deleted": deleted,
        "installation": {"id": installation_id},
        "repository": {"full_name": REPO, "default_branch": "main"},
        "commits": [
            {
                "id": f"{index:040x}",
                "distinct": True,
                "message": message,
                "timestamp": "2026-12-06T10:00:00+00:00",
                "url": f"https://github.com/{REPO}/commit/{index:040x}",
                "author": {"username": "enno", "name": "Enno"},
            }
            for index, message in enumerate(messages, start=1)
        ],
    }


def pull_request(action, title, head="feat/x", base="main", merged=False, state="open", number=7, draft=False):
    return {
        "action": action,
        "installation": {"id": INSTALLATION},
        "repository": {"full_name": REPO, "default_branch": "main"},
        "pull_request": {
            "number": number,
            "title": title,
            "html_url": f"https://github.com/{REPO}/pull/{number}",
            "state": state,
            "draft": draft,
            "merged": merged,
            "merged_at": "2026-12-06T11:00:00Z" if merged else None,
            "updated_at": "2026-12-06T11:00:00Z",
            "user": {"login": "enno"},
            "head": {"ref": head},
            "base": {"ref": base},
        },
    }


def reload_state(item):
    item.refresh_from_db()
    return item.state.name


class TestPush:
    @pytest.mark.django_db
    def test_a_commit_on_main_naming_an_item_links_it_and_moves_it_to_review(self, installation, item):
        outcome = code_link.handle("push", push("refs/heads/main", ["feat: link by identifier (PLN-1)"]))

        assert outcome == "linked 1, moved 1"
        [row] = CodeLink.objects.filter(issue=item)
        assert (row.kind, row.repository, row.state, row.author) == ("commit", REPO, "merged", "enno")
        assert row.on_default_branch and row.title == "feat: link by identifier (PLN-1)"
        assert reload_state(item) == "Review"
        event = AuditEvent.objects.get(action="work_item.moved_to_review")
        assert event.target_id == str(item.id) and event.actor_kind == "bot"

    @pytest.mark.django_db
    def test_the_same_delivery_twice_makes_one_link_and_one_move(self, installation, item):
        payload = push("refs/heads/main", ["fix: PLN-1"])
        code_link.handle("push", payload)
        assert code_link.handle("push", payload) == "linked 1, moved 0"
        assert CodeLink.objects.filter(issue=item).count() == 1
        assert AuditEvent.objects.filter(action="work_item.moved_to_review").count() == 1

    @pytest.mark.django_db
    def test_a_second_commit_after_a_person_moved_it_back_moves_it_again(self, installation, item):
        code_link.handle("push", push("refs/heads/main", ["fix: PLN-1"]))
        Issue.objects.filter(pk=item.pk).update(state=state_named(item.project, "In Progress"))
        assert code_link.handle("push", push("refs/heads/main", ["fix again: PLN-1", "more: PLN-1"])) == (
            "linked 2, moved 1"
        )
        assert reload_state(item) == "Review"

    @pytest.mark.django_db
    def test_a_commit_on_another_branch_links_the_commit_and_the_branch_without_moving(self, installation, item):
        outcome = code_link.handle("push", push("refs/heads/feat/pln-1-link-code", ["wip PLN-1"]))

        assert outcome == "linked 2, moved 0"
        kinds = {row.kind: row for row in CodeLink.objects.filter(issue=item)}
        assert kinds["commit"].state == "pushed" and not kinds["commit"].on_default_branch
        assert kinds["branch"].ref == "feat/pln-1-link-code" and kinds["branch"].state == "open"
        assert reload_state(item) == "In Progress"

    @pytest.mark.django_db
    def test_a_commit_naming_several_items_links_each(self, installation, item, project, create_user):
        other = Issue.objects.create(
            name="Another", project=project, state=state_named(project, "Todo"), created_by=create_user
        )
        code_link.handle("push", push("refs/heads/main", ["feat: both (PLN-1, PLN-2)"]))
        assert reload_state(item) == "Review" and reload_state(other) == "Review"

    @pytest.mark.django_db
    def test_closed_review_and_triage_items_stay_where_they_are(self, installation, project, create_user):
        done = Issue.objects.create(
            name="D", project=project, state=state_named(project, "Done"), created_by=create_user
        )
        review = Issue.objects.create(
            name="R", project=project, state=state_named(project, "Review"), created_by=create_user
        )
        code_link.handle("push", push("refs/heads/main", [f"fix PLN-{done.sequence_id} PLN-{review.sequence_id}"]))

        assert reload_state(done) == "Done" and reload_state(review) == "Review"
        assert CodeLink.objects.filter(issue=done).exists()
        assert not AuditEvent.objects.filter(action="work_item.moved_to_review").exists()

    @pytest.mark.django_db
    def test_unknown_projects_items_and_lower_case_text_name_nothing(self, installation, item):
        code_link.handle("push", push("refs/heads/main", ["fix ABC-1", "fix PLN-99", "fix pln-1"]))
        assert not CodeLink.objects.exists()
        assert reload_state(item) == "In Progress"

    @pytest.mark.django_db
    def test_an_item_of_another_workspace_is_not_reached(self, installation, item, create_user):
        elsewhere = Workspace.objects.create(name="Other", owner=create_user, slug="other")
        WorkspaceMember.objects.create(workspace=elsewhere, member=create_user, role=20)
        other_project = Project.objects.create(name="O", identifier="OTH", workspace=elsewhere, created_by=create_user)
        for state in default_states(other_project):
            state.save()
        outside = Issue.objects.create(name="Out", project=other_project, created_by=create_user)

        code_link.handle("push", push("refs/heads/main", [f"fix OTH-{outside.sequence_id}"]))
        assert not CodeLink.objects.exists()

    @pytest.mark.django_db
    def test_an_installation_no_workspace_linked_changes_nothing(self, installation, item):
        GithubAppInstallation.objects.filter(pk=installation.pk).update(workspace=None)
        assert code_link.handle("push", push("refs/heads/main", ["fix PLN-1"])) == "unlinked"
        assert not CodeLink.objects.exists() and reload_state(item) == "In Progress"

    @pytest.mark.django_db
    def test_a_suspended_or_removed_installation_changes_nothing(self, installation, item):
        GithubAppInstallation.objects.filter(pk=installation.pk).update(suspended_at=timezone.now())
        assert code_link.handle("push", push("refs/heads/main", ["fix PLN-1"])) == "unlinked"
        GithubAppInstallation.objects.filter(pk=installation.pk).update(suspended_at=None, removed_at=timezone.now())
        assert code_link.handle("push", push("refs/heads/main", ["fix PLN-1"])) == "unlinked"
        assert reload_state(item) == "In Progress"

    @pytest.mark.django_db
    def test_a_deleted_branch_push_and_a_tag_push_are_ignored(self, installation, item):
        assert code_link.handle("push", push("refs/heads/main", ["fix PLN-1"], deleted=True)) == "ignored"
        assert code_link.handle("push", push("refs/tags/v1", ["fix PLN-1"])) == "ignored"
        assert not CodeLink.objects.exists()


class TestPullRequest:
    @pytest.mark.django_db
    def test_an_opened_pull_request_links_by_title_and_branch_without_moving(
        self, installation, item, project, create_user
    ):
        other = Issue.objects.create(
            name="B", project=project, state=state_named(project, "Todo"), created_by=create_user
        )
        code_link.handle(
            "pull_request",
            pull_request("opened", "[PLN-1] Add the thing", head=f"feat/pln-{other.sequence_id}-add-thing"),
        )

        rows = {row.issue_id: row for row in CodeLink.objects.all()}
        assert set(rows) == {item.id, other.id}
        assert rows[item.id].kind == "pull_request" and rows[item.id].ref == "7" and rows[item.id].state == "open"
        assert reload_state(item) == "In Progress" and reload_state(other) == "Todo"

    @pytest.mark.django_db
    def test_a_draft_pull_request_is_a_draft(self, installation, item):
        code_link.handle("pull_request", pull_request("opened", "PLN-1 wip", draft=True))
        assert CodeLink.objects.get(issue=item).state == "draft"

    @pytest.mark.django_db
    def test_a_pull_request_merged_into_main_moves_the_item_to_review(self, installation, item):
        code_link.handle("pull_request", pull_request("opened", "PLN-1 Add the thing"))
        outcome = code_link.handle(
            "pull_request", pull_request("closed", "PLN-1 Add the thing", merged=True, state="closed")
        )

        assert outcome == "linked 1, moved 1"
        row = CodeLink.objects.get(issue=item)
        assert row.state == "merged" and row.on_default_branch
        assert reload_state(item) == "Review"

    @pytest.mark.django_db
    def test_a_pull_request_merged_into_another_branch_does_not_move_it(self, installation, item):
        code_link.handle(
            "pull_request",
            pull_request("closed", "PLN-1 stacked", base="feat/other", merged=True, state="closed"),
        )
        assert not CodeLink.objects.get(issue=item).on_default_branch
        assert reload_state(item) == "In Progress"

    @pytest.mark.django_db
    def test_a_pull_request_closed_unmerged_is_closed_and_does_not_move_it(self, installation, item):
        code_link.handle("pull_request", pull_request("closed", "PLN-1 nope", state="closed"))
        assert CodeLink.objects.get(issue=item).state == "closed"
        assert reload_state(item) == "In Progress"

    @pytest.mark.django_db
    def test_editing_a_merged_pull_request_later_does_not_move_it_again(self, installation, item):
        code_link.handle("pull_request", pull_request("closed", "PLN-1 done", merged=True, state="closed"))
        Issue.objects.filter(pk=item.pk).update(state=state_named(item.project, "In Progress"))
        code_link.handle("pull_request", pull_request("edited", "PLN-1 done, retitled", merged=True, state="closed"))
        assert reload_state(item) == "In Progress"
        assert CodeLink.objects.get(issue=item).title == "PLN-1 done, retitled"


class TestBranches:
    @pytest.mark.django_db
    def test_a_created_branch_links_and_a_deleted_one_is_marked(self, installation, item):
        base = {"installation": {"id": INSTALLATION}, "repository": {"full_name": REPO}, "ref_type": "branch"}
        code_link.handle("create", {**base, "ref": "feat/pln-1-thing"})
        assert CodeLink.objects.get(issue=item).state == "open"

        code_link.handle("delete", {**base, "ref": "feat/pln-1-thing"})
        assert CodeLink.objects.get(issue=item).state == "deleted"

    @pytest.mark.django_db
    def test_a_tag_is_not_a_branch(self, installation, item):
        payload = {
            "installation": {"id": INSTALLATION},
            "repository": {"full_name": REPO},
            "ref_type": "tag",
            "ref": "pln-1",
        }
        assert code_link.handle("create", payload) == "ignored"
        assert code_link.handle("delete", payload) == "ignored"
        assert not CodeLink.objects.exists()


class TestInstallations:
    account = {"login": "Gelhaus-Solutions", "type": "Organization"}

    @pytest.mark.django_db
    def test_a_new_installation_waits_for_a_workspace(self, db):
        code_link.handle(
            "installation",
            {
                "action": "created",
                "installation": {"id": 9, "account": self.account, "repository_selection": "all"},
                "repositories": [{"id": 5, "full_name": REPO, "private": True}],
            },
        )
        row = GithubAppInstallation.objects.get(installation_id=9)
        assert row.workspace_id is None and row.account_login == "Gelhaus-Solutions"
        assert row.repositories.get().full_name == REPO

    @pytest.mark.django_db
    def test_suspend_unsuspend_and_delete(self, installation):
        data = {"id": INSTALLATION, "account": self.account}
        code_link.handle("installation", {"action": "suspend", "installation": data})
        installation.refresh_from_db()
        assert installation.suspended_at is not None and installation.workspace_id is not None

        code_link.handle("installation", {"action": "unsuspend", "installation": data})
        installation.refresh_from_db()
        assert installation.suspended_at is None

        code_link.handle("installation", {"action": "deleted", "installation": data})
        installation.refresh_from_db()
        assert installation.removed_at is not None
        assert not installation.repositories.filter(removed_at__isnull=True).exists()

    @pytest.mark.django_db
    def test_repositories_come_and_go(self, installation):
        data = {"id": INSTALLATION, "account": self.account}
        code_link.handle(
            "installation_repositories",
            {
                "action": "added",
                "installation": data,
                "repositories_added": [{"id": 2, "full_name": "Gelhaus-Solutions/ops", "default_branch": "trunk"}],
                "repositories_removed": [],
            },
        )
        assert installation.repositories.get(github_id=2).default_branch == "trunk"

        code_link.handle(
            "installation_repositories",
            {"action": "removed", "installation": data, "repositories_added": [], "repositories_removed": [{"id": 1}]},
        )
        assert installation.repositories.get(github_id=1).removed_at is not None

    @pytest.mark.django_db
    def test_a_resync_drops_repositories_github_no_longer_lists(self, installation):
        code_link.upsert_repositories(installation, [{"id": 3, "full_name": "Gelhaus-Solutions/x"}], replace=True)
        assert installation.repositories.get(github_id=1).removed_at is not None
        assert installation.repositories.get(github_id=3).removed_at is None
        assert installation.synced_at is not None

    @pytest.mark.django_db
    def test_ping_and_unknown_events(self, installation):
        assert code_link.handle("ping", {}) == "pong"
        assert code_link.handle("star", {"installation": {"id": INSTALLATION}}) == "ignored"


class TestWebhookEndpoint:
    url = "/api/github/webhook/"

    @pytest.fixture(autouse=True)
    def secret(self):
        with patch.object(
            github_app,
            "settings",
            return_value={"app_id": "1", "slug": "x", "private_key": "k", "webhook_secret": SECRET},
        ):
            yield

    def post(self, api_client, body, event="push", delivery="d-1", signature=None):
        raw = json.dumps(body).encode()
        return api_client.post(
            self.url,
            data=raw,
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256=signature if signature is not None else github_app.sign(SECRET, raw),
            HTTP_X_GITHUB_EVENT=event,
            HTTP_X_GITHUB_DELIVERY=delivery,
        )

    @pytest.mark.django_db
    def test_a_signed_delivery_is_accepted_and_handed_to_the_worker(self, api_client, celery):
        response = self.post(api_client, {"zen": "x"})
        assert response.status_code == status.HTTP_202_ACCEPTED
        celery.assert_called_once_with("push", {"zen": "x"})
        assert GithubWebhookDelivery.objects.get().delivery_id == "d-1"

    @pytest.mark.django_db
    def test_a_redelivery_is_answered_and_not_done_twice(self, api_client, celery):
        self.post(api_client, {"zen": "x"})
        response = self.post(api_client, {"zen": "x"})
        assert response.status_code == status.HTTP_200_OK and response.json() == {"status": "duplicate"}
        assert celery.call_count == 1

    @pytest.mark.django_db
    def test_a_wrong_or_missing_signature_is_refused_and_does_nothing(self, api_client, celery):
        assert self.post(api_client, {"a": 1}, signature="sha256=00").status_code == status.HTTP_401_UNAUTHORIZED
        raw = json.dumps({"a": 1}).encode()
        response = api_client.post(self.url, data=raw, content_type="application/json", HTTP_X_GITHUB_EVENT="push")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert not celery.called and not GithubWebhookDelivery.objects.exists()

    @pytest.mark.django_db
    def test_a_body_signed_with_another_secret_is_refused(self, api_client, celery):
        raw = json.dumps({"a": 1}).encode()
        response = self.post(api_client, {"a": 1}, signature=github_app.sign("other", raw))
        assert response.status_code == status.HTTP_401_UNAUTHORIZED and not celery.called

    @pytest.mark.django_db
    def test_a_signed_body_that_is_not_json_or_has_no_event_is_a_bad_request(self, api_client, celery):
        raw = b"not json"
        response = api_client.post(
            self.url,
            data=raw,
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256=github_app.sign(SECRET, raw),
            HTTP_X_GITHUB_EVENT="push",
            HTTP_X_GITHUB_DELIVERY="d-2",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert self.post(api_client, {"a": 1}, event="", delivery="d-3").status_code == status.HTTP_400_BAD_REQUEST
        assert not celery.called

    @pytest.mark.django_db
    def test_without_a_secret_nothing_is_accepted(self, api_client, celery):
        with patch.object(github_app, "settings", return_value={"webhook_secret": ""}):
            raw = json.dumps({"a": 1}).encode()
            response = api_client.post(
                self.url,
                data=raw,
                content_type="application/json",
                HTTP_X_HUB_SIGNATURE_256=github_app.sign("", raw),
                HTTP_X_GITHUB_EVENT="push",
                HTTP_X_GITHUB_DELIVERY="d-4",
            )
        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE and not celery.called

    @pytest.mark.django_db
    def test_the_worker_applies_the_delivery(self, installation, item):
        process_github_event("push", push("refs/heads/main", ["fix PLN-1"]))
        assert reload_state(item) == "Review"

    @pytest.mark.django_db
    def test_the_worker_survives_a_malformed_delivery(self, installation):
        process_github_event("push", {"ref": "refs/heads/main", "installation": {"id": INSTALLATION}, "commits": [1]})


class TestWorkspaceEndpoints:
    @pytest.fixture(autouse=True)
    def configured(self):
        config = {"app_id": "1", "slug": "gelhaus-plane", "private_key": "k", "webhook_secret": SECRET}
        with patch.object(github_app, "settings", return_value=config):
            yield

    def base(self, workspace):
        return f"/api/workspaces/{workspace.slug}/github-app/"

    @pytest.mark.django_db
    def test_the_status_says_where_to_install_and_what_is_linked(self, session_client, workspace, installation):
        data = session_client.get(self.base(workspace)).json()
        assert data["configured"] is True
        assert data["install_url"] == "https://github.com/apps/gelhaus-plane/installations/new"
        [row] = data["installations"]
        assert row["account_login"] == "Gelhaus-Solutions" and row["repositories"] == 1

    @pytest.mark.django_db
    def test_linking_reads_the_installation_from_github_and_records_it(self, session_client, workspace):
        github = {
            "id": 77,
            "account": {"login": "Gelhaus-Solutions", "type": "Organization"},
            "repository_selection": "all",
        }
        with (
            patch.object(github_app, "installation", return_value=github),
            patch.object(github_app, "installation_repositories", return_value=[{"id": 1, "full_name": REPO}]),
        ):
            response = session_client.post(self.base(workspace), {"installation_id": 77}, format="json")

        assert response.status_code == status.HTTP_201_CREATED, response.content
        row = GithubAppInstallation.objects.get(installation_id=77)
        assert row.workspace_id == workspace.id and row.repositories.get().full_name == REPO
        assert AuditEvent.objects.filter(action="github_app.installation_linked").count() == 1
        repositories = session_client.get(self.base(workspace) + "repositories/").json()
        assert [entry["full_name"] for entry in repositories] == [REPO]

    @pytest.mark.django_db
    def test_an_installation_of_another_workspace_is_refused(
        self, session_client, workspace, installation, create_user
    ):
        elsewhere = Workspace.objects.create(name="Other", owner=create_user, slug="other")
        WorkspaceMember.objects.create(workspace=elsewhere, member=create_user, role=20)
        response = session_client.post(self.base(elsewhere), {"installation_id": INSTALLATION}, format="json")
        assert response.status_code == status.HTTP_409_CONFLICT
        installation.refresh_from_db()
        assert installation.workspace_id == workspace.id

    @pytest.mark.django_db
    def test_a_github_failure_or_a_bad_id_is_a_clear_error(self, session_client, workspace):
        response = session_client.post(self.base(workspace), {"installation_id": "x"}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        with patch.object(github_app, "installation", side_effect=github_app.GithubAppError("GitHub did not answer")):
            response = session_client.post(self.base(workspace), {"installation_id": 5}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.json()["error"] == "GitHub did not answer"
        assert not GithubAppInstallation.objects.exists()

    @pytest.mark.django_db
    def test_only_an_admin_links_syncs_or_unlinks(self, session_client, workspace, installation, create_user):
        WorkspaceMember.objects.filter(workspace=workspace, member=create_user).update(role=15)
        assert session_client.post(self.base(workspace), {"installation_id": 1}, format="json").status_code == 403
        url = f"{self.base(workspace)}installations/{installation.id}/"
        assert session_client.post(url).status_code == 403
        assert session_client.delete(url).status_code == 403
        assert session_client.get(self.base(workspace)).status_code == 200

    @pytest.mark.django_db
    def test_a_resync_and_an_unlink(self, session_client, workspace, installation):
        url = f"{self.base(workspace)}installations/{installation.id}/"
        with patch.object(github_app, "installation_repositories", return_value=[{"id": 8, "full_name": "G/y"}]):
            assert session_client.post(url).status_code == 200
        assert installation.repositories.get(github_id=1).removed_at is not None

        assert session_client.delete(url).status_code == 204
        installation.refresh_from_db()
        assert installation.workspace_id is None
        assert session_client.get(self.base(workspace)).json()["installations"] == []
        assert session_client.post(url).status_code == 404

    @pytest.mark.django_db
    def test_a_stranger_sees_nothing(self, api_client, workspace, installation, db):
        stranger = User.objects.create(email="stranger@example.com", username="stranger")
        api_client.force_authenticate(user=stranger)
        assert api_client.get(self.base(workspace)).status_code == 403
        assert api_client.get(self.base(workspace) + "repositories/").status_code == 403
        assert api_client.get(self.base(workspace) + "drift/").status_code == 403

    @pytest.mark.django_db
    def test_the_item_shows_its_code(self, session_client, workspace, installation, item):
        code_link.handle("push", push("refs/heads/main", ["feat: PLN-1"]))
        url = f"/api/workspaces/{workspace.slug}/projects/{item.project_id}/issues/{item.id}/code-links/"
        [row] = session_client.get(url).json()
        assert row["kind"] == "commit" and row["on_default_branch"] is True and row["author"] == "enno"
        brief = work_brief.brief(Issue.objects.get(pk=item.pk), "concise")
        assert [entry["ref"] for entry in brief["code_links"]] == [row["ref"]]

    @pytest.mark.django_db
    def test_a_non_member_of_the_project_cannot_read_its_item_s_code(self, api_client, workspace, installation, item):
        stranger = User.objects.create(email="stranger@example.com", username="stranger")
        WorkspaceMember.objects.create(workspace=workspace, member=stranger, role=15)
        api_client.force_authenticate(user=stranger)
        url = f"/api/workspaces/{workspace.slug}/projects/{item.project_id}/issues/{item.id}/code-links/"
        assert api_client.get(url).status_code in (403, 404)


class TestDrift:
    def age(self, item, days):
        Issue.objects.filter(pk=item.pk).update(updated_at=timezone.now() - timedelta(days=days))

    @pytest.mark.django_db
    def test_a_started_item_untouched_for_days_is_stale(self, workspace, item):
        self.age(item, 4)
        [entry] = code_link_drift.stale_items(workspace)
        assert entry["key"] == "PLN-1" and entry["state"] == "In Progress"

    @pytest.mark.django_db
    def test_a_recent_edit_comment_commit_or_claim_keeps_it_out(self, workspace, project, create_user, installation):
        def started(name):
            made = Issue.objects.create(
                name=name, project=project, state=state_named(project, "In Progress"), created_by=create_user
            )
            self.age(made, 10)
            return made

        edited = Issue.objects.create(
            name="edited", project=project, state=state_named(project, "In Progress"), created_by=create_user
        )
        commented = started("commented")
        IssueComment.objects.create(
            issue=commented, project=project, workspace=workspace, comment_stripped="still on it"
        )
        linked = started("linked")
        code_link.link(linked, "commit", REPO, "a" * 40, when=timezone.now() - timedelta(days=1))
        claimed = started("claimed")
        from plane.utils import agent_sessions, bots

        bot = bots.create_bot(workspace, "Claude", created_by=create_user)
        bots.add_to_project(bot, project, 15)
        session, _, _ = agent_sessions.register(
            bots.issue_token(bot, label="claude"), workspace, {"harness": "claude-code", "external_id": "s-1"}
        )
        agent_sessions.claim(claimed, session)
        quiet = started("quiet")

        keys = [entry["name"] for entry in code_link_drift.stale_items(workspace)]
        assert keys == [quiet.name]
        assert edited.name not in keys

    @pytest.mark.django_db
    def test_review_backlog_and_closed_items_are_not_stale(self, workspace, project, create_user):
        for name in ("Review", "Backlog", "Done", "Todo"):
            made = Issue.objects.create(
                name=name, project=project, state=state_named(project, name), created_by=create_user
            )
            self.age(made, 30)
        assert code_link_drift.stale_items(workspace) == []

    @pytest.mark.django_db
    def test_merged_in_code_but_still_open_is_listed_until_someone_moves_it(self, workspace, item, installation):
        code_link.link(
            item,
            "pull_request",
            REPO,
            7,
            state="merged",
            on_default_branch=True,
            when=timezone.now() - timedelta(hours=2),
        )
        [entry] = code_link_drift.merged_open_items(workspace)
        assert entry["key"] == "PLN-1"

        from plane.db.models import IssueActivity

        IssueActivity.objects.create(
            issue=item, project=item.project, workspace=workspace, field="state", verb="updated"
        )
        assert code_link_drift.merged_open_items(workspace) == []

    @pytest.mark.django_db
    def test_a_change_not_on_the_default_branch_is_not_merged(self, workspace, item):
        code_link.link(item, "commit", REPO, "b" * 40, state="pushed", on_default_branch=False)
        assert code_link_drift.merged_open_items(workspace) == []

    @pytest.mark.django_db
    def test_the_daily_task_stores_one_digest_per_workspace_and_day_and_forgets_old_deliveries(
        self, session_client, workspace, item, installation
    ):
        self.age(item, 5)
        old = GithubWebhookDelivery.objects.create(delivery_id="old", event="push")
        GithubWebhookDelivery.objects.filter(pk=old.pk).update(received_at=timezone.now() - timedelta(days=40))
        GithubWebhookDelivery.objects.create(delivery_id="new", event="push")

        build_code_link_digests()
        build_code_link_digests()

        digest = CodeLinkDigest.objects.get()
        assert [entry["key"] for entry in digest.stale] == ["PLN-1"] and digest.merged_open == []
        assert list(GithubWebhookDelivery.objects.values_list("delivery_id", flat=True)) == ["new"]

        data = session_client.get(f"/api/workspaces/{workspace.slug}/github-app/drift/").json()
        assert data["day"] == str(digest.day) and [entry["key"] for entry in data["stale"]] == ["PLN-1"]

    @pytest.mark.django_db
    def test_a_reader_gets_only_the_projects_they_see_in_full(
        self, session_client, create_user, workspace, item, installation
    ):
        self.age(item, 5)
        code_link.link(item, "commit", REPO, "c" * 40, on_default_branch=True, when=timezone.now() - timedelta(days=4))
        build_code_link_digests()
        url = f"/api/workspaces/{workspace.slug}/github-app/drift/"

        def listed():
            data = session_client.get(url).json()
            return [entry["key"] for entry in data["stale"] + data["merged_open"]]

        assert listed() == ["PLN-1", "PLN-1"]
        membership = ProjectMember.objects.filter(project=item.project, member=create_user)
        membership.update(role=5)
        assert listed() == []
        membership.update(role=15, is_active=False)
        assert listed() == []

    @pytest.mark.django_db
    def test_a_workspace_without_the_app_gets_no_digest(self, workspace, item):
        build_code_link_digests()
        assert not CodeLinkDigest.objects.exists()
