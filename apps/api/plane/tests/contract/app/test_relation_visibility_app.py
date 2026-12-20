# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Relations cross projects, so a work item can be related to one its reader may not open.

Nothing that lists relations names such an item: neither its title nor its key nor its id. That covers items in
projects the reader is not a member of, and other people's items in a project where the reader is a guest without
"view all".
"""

import io
import json
import zipfile
from uuid import uuid4

import pytest
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone
from rest_framework import status

from plane.bgtasks.export_task import issue_export_task
from plane.bgtasks.issue_activities_task import create_issue_relation_activity
from plane.db.models import (
    ExporterHistory,
    Issue,
    IssueActivity,
    IssueRelation,
    Project,
    ProjectMember,
    State,
    User,
    WorkspaceMember,
)
from plane.utils.epics import needs

pytestmark = pytest.mark.contract

BASE = "/api/workspaces/{slug}/projects/{project_id}"
RELATION_URL = BASE + "/issues/{issue_id}/issue-relation/"
EXPAND = "expand=issue_relation,issue_related"


class World:
    """A reader who is a member of OPEN, a restricted guest in GUEST and no member of HIDDEN."""

    def __init__(self, workspace, reader):
        self.workspace = workspace
        self.reader = reader
        self.other = self._user()
        self.open = self._project("Open", "OPEN", reader_role=15)
        self.guest = self._project("Guest", "GUEST", reader_role=5)
        self.hidden = self._project("Hidden", "HIDDEN", reader_role=None)

        self.anchor = self.issue(self.open, "Anchor item", self.reader)
        self.neighbour = self.issue(self.open, "Visible neighbour", self.other)
        self.own = self.issue(self.guest, "Visible own item", self.reader)
        # None of these may show up anywhere
        self.secret_blocker = self.issue(self.hidden, "Secret blocker", self.other)
        self.secret_blocked = self.issue(self.hidden, "Secret blocked", self.other)
        self.secret_foreign = self.issue(self.guest, "Secret foreign item", self.other)

        self.relate(self.anchor, self.secret_blocker, "blocked_by")
        self.relate(self.secret_blocked, self.anchor, "blocked_by")
        self.relate(self.anchor, self.secret_foreign, "relates_to")
        self.relate(self.anchor, self.neighbour, "relates_to")
        self.relate(self.own, self.anchor, "duplicate")

    def _user(self):
        unique = uuid4().hex[:8]
        user = User.objects.create(email=f"other-{unique}@plane.so", username=f"other_{unique}")
        WorkspaceMember.objects.create(workspace=self.workspace, member=user, role=15)
        return user

    def _project(self, name, identifier, reader_role):
        project = Project.objects.create(name=name, identifier=identifier, workspace=self.workspace)
        State.objects.create(name="Todo", group="unstarted", color="#000", project=project, default=True)
        ProjectMember.objects.create(project=project, member=self.other, workspace=self.workspace, role=20)
        if reader_role:
            ProjectMember.objects.create(
                project=project, member=self.reader, workspace=self.workspace, role=reader_role
            )
        return project

    def issue(self, project, name, author):
        # BaseModel.save otherwise nulls created_by under tests
        issue = Issue(name=name, project=project, workspace=self.workspace)
        issue.save(created_by_id=author.id)
        return issue

    def relate(self, issue, related, relation_type):
        IssueRelation.objects.create(
            issue=issue, related_issue=related, relation_type=relation_type, project=issue.project
        )

    def history(self, relation_type, other):
        """The entries relating the anchor to ``other`` leaves, written as the activity task writes them."""
        rows = []
        create_issue_relation_activity(
            requested_data=json.dumps({"relation_type": relation_type, "issues": [str(other.id)]}),
            current_instance=None,
            issue_id=str(self.anchor.id),
            project_id=str(self.open.id),
            workspace_id=self.workspace.id,
            actor_id=self.reader.id,
            issue_activities=rows,
            epoch=int(timezone.now().timestamp()),
        )
        return IssueActivity.objects.bulk_create(rows)

    @property
    def secrets(self):
        return [self.secret_blocker, self.secret_blocked, self.secret_foreign]

    def assert_hides_secrets(self, body):
        text = body if isinstance(body, str) else json.dumps(body, cls=DjangoJSONEncoder)
        for item in self.secrets:
            assert item.name not in text
            assert str(item.id) not in text
            assert f"{item.project.identifier}-{item.sequence_id}" not in text

    def url(self, path, **kwargs):
        return path.format(slug=self.workspace.slug, project_id=self.open.id, issue_id=self.anchor.id, **kwargs)


@pytest.fixture
def world(db, workspace, create_user):
    return World(workspace, create_user)


def names(rows):
    return sorted(row["name"] for row in rows)


@pytest.mark.django_db
class TestRelationList:
    def test_lists_only_the_items_the_reader_may_open(self, session_client, world):
        response = session_client.get(world.url(RELATION_URL))

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        world.assert_hides_secrets(body)
        assert names(body["relates_to"]) == ["Visible neighbour"]
        assert names(body["duplicate"]) == ["Visible own item"]
        assert body["blocked_by"] == []
        assert body["blocking"] == []


@pytest.mark.django_db
class TestRelationCreate:
    @pytest.mark.parametrize("relation_type", ["blocked_by", "blocking"])
    def test_neither_links_nor_names_an_item_the_reader_may_not_open(self, session_client, world, relation_type):
        target = world.issue(world.open, "Visible target", world.other)
        secret = world.issue(world.hidden, "Secret target", world.other)

        response = session_client.post(
            world.url(RELATION_URL),
            {"relation_type": relation_type, "issues": [str(secret.id), str(target.id)]},
            format="json",
        )

        assert response.status_code == status.HTTP_201_CREATED
        body = response.json()
        assert names(body) == ["Visible target"]
        assert str(secret.id) not in json.dumps(body)
        assert not IssueRelation.objects.filter(issue=secret).exists()
        assert not IssueRelation.objects.filter(related_issue=secret).exists()


@pytest.mark.django_db
class TestExpandedRelations:
    def assert_expansion(self, world, data):
        assert names(data["issue_relation"]) == ["Visible neighbour"]
        assert names(data["issue_related"]) == ["Visible own item"]
        world.assert_hides_secrets(data["issue_relation"] + data["issue_related"])

    def test_on_a_work_item(self, session_client, world):
        response = session_client.get(world.url(BASE + "/issues/{issue_id}/?" + EXPAND))

        assert response.status_code == status.HTTP_200_OK
        self.assert_expansion(world, response.json())

    def test_on_a_work_item_by_its_key(self, session_client, world):
        url = f"/api/workspaces/{world.workspace.slug}/work-items/OPEN-{world.anchor.sequence_id}/?{EXPAND}"

        response = session_client.get(url)

        assert response.status_code == status.HTTP_200_OK
        self.assert_expansion(world, response.json())

    def test_on_an_archived_work_item(self, session_client, world):
        Issue.objects.filter(pk=world.anchor.pk).update(archived_at=timezone.now())

        response = session_client.get(world.url(BASE + "/issues/{issue_id}/archive/?" + EXPAND))

        assert response.status_code == status.HTTP_200_OK
        self.assert_expansion(world, response.json())

    def test_on_named_work_items(self, session_client, world):
        response = session_client.get(world.url(BASE + "/issues/list/?issues={issue_id}&" + EXPAND))

        assert response.status_code == status.HTTP_200_OK
        self.assert_expansion(world, response.json()[0])

    def test_on_the_detail_list(self, session_client, world):
        response = session_client.get(world.url(BASE + "/issues-detail/?" + EXPAND))

        assert response.status_code == status.HTTP_200_OK
        rows = {row["id"]: row for row in response.json()["results"]}
        self.assert_expansion(world, rows[str(world.anchor.id)])


@pytest.mark.django_db
class TestExport:
    def test_names_only_the_items_the_exporter_may_open(self, world, monkeypatch):
        files = {}

        def keep(zip_file, workspace_id, token_id, slug):
            with zipfile.ZipFile(io.BytesIO(zip_file.read())) as archive:
                for name in archive.namelist():
                    files[name] = archive.read(name).decode()

        monkeypatch.setattr("plane.bgtasks.export_task.upload_to_s3", keep)
        export = ExporterHistory.objects.create(
            workspace=world.workspace, project=[world.open.id], initiated_by=world.reader, provider="json"
        )

        issue_export_task(
            provider="json",
            workspace_id=world.workspace.id,
            project_ids=[str(world.open.id)],
            token_id=export.token,
            multiple=False,
            slug=world.workspace.slug,
        )

        rows = {row["identifier"]: row for row in json.loads(next(iter(files.values())))}
        relations = rows[f"OPEN-{world.anchor.sequence_id}"]["relations"]
        assert sorted(row["issue"] for row in relations) == sorted(
            [f"OPEN-{world.neighbour.sequence_id}", f"GUEST-{world.own.sequence_id}"]
        )


@pytest.mark.django_db
class TestEpicNeeds:
    def test_a_guest_does_not_see_other_peoples_blockers(self, world):
        world.relate(world.neighbour, world.secret_foreign, "blocked_by")
        world.relate(world.neighbour, world.own, "blocked_by")

        assert [row["name"] for row in needs(world.neighbour, world.reader)] == ["Visible own item"]
