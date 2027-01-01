# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""A save of a page keeps the version it wrote. The task logs what goes wrong instead of raising it, so a mistake in
it loses the page's history without a sign."""

import json

import pytest

from plane.bgtasks.page_version_task import track_page_version
from plane.db.models import Page, PageVersion

DOCUMENT = {"type": "doc", "content": [{"type": "paragraph"}]}


def save(page, html, user):
    before = json.dumps({"description_html": page.description_html})
    page.description_html = html
    page.description_json = DOCUMENT
    page.description_binary = html.encode()
    page.save()
    track_page_version(str(page.id), before, str(user.id))


@pytest.mark.unit
@pytest.mark.django_db
def test_every_save_of_a_page_is_in_its_history(workspace, create_user, create_bot_user):
    page = Page.objects.create(workspace=workspace, owned_by=create_user, name="Notes")

    save(page, "<p>first</p>", create_user)
    version = PageVersion.objects.get(page=page)
    assert version.description_html == "<p>first</p>" and version.description_json == DOCUMENT
    assert bytes(version.description_binary) == b"<p>first</p>" and version.owned_by_id == create_user.id

    # the same person again within ten minutes: the same version, brought up to date
    save(page, "<p>second</p>", create_user)
    version = PageVersion.objects.get(page=page)
    assert version.description_html == "<p>second</p>" and bytes(version.description_binary) == b"<p>second</p>"

    # somebody else: a version of its own, and the one before stays
    save(page, "<p>third</p>", create_bot_user)
    versions = PageVersion.objects.filter(page=page).order_by("last_saved_at")
    assert [v.description_html for v in versions] == ["<p>second</p>", "<p>third</p>"]
