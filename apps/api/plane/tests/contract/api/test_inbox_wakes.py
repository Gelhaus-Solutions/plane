# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Only trusted text wakes a session (E34, PLANE-262): what an agent, Plane or a member above guest wrote is marked
to be pushed; a guest's or an outsider's words wait in the inbox, marked, until the session reads it."""

import uuid

import pytest
from rest_framework.test import APIClient

from plane.db.models import AgentInboxMessage, Issue, IssueComment, Project, ProjectMember, User, WorkspaceMember
from plane.utils import agent_inbox, agent_sessions, bots

pytestmark = pytest.mark.contract


@pytest.fixture
def setup(db, workspace, create_user):
    bot = bots.create_bot(workspace, "Claude", created_by=create_user)
    project = Project.objects.create(name="Wake", identifier="WAK", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    bots.add_to_project(bot, project, 15)
    item = Issue.objects.create(name="Item", project=project, workspace=workspace, created_by=create_user)
    session, token, _ = agent_sessions.register(
        bots.issue_token(bot), workspace, {"harness": "claude-code", "external_id": "claude-wake"}
    )
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=token.token)
    return {"bot": bot, "project": project, "item": item, "session": session, "client": client}


def person(workspace, project, name, workspace_role, project_role=None):
    user = User.objects.create(email=f"{name}@plane.so", username=name, display_name=name)
    WorkspaceMember.objects.create(workspace=workspace, member=user, role=workspace_role, is_active=True)
    if project_role is not None:
        ProjectMember.objects.create(project=project, member=user, role=project_role, is_active=True)
    return user


def mention(setup, user, words):
    chip = (
        f'<mention-component id="{uuid.uuid4()}" entity_identifier="{setup["session"].id}" '
        f'entity_name="agent_session_mention"></mention-component>'
    )
    item = setup["item"]
    return IssueComment.objects.create(
        issue=item, project=item.project, workspace=item.workspace, actor=user, comment_html=f"<p>{chip} {words}</p>"
    )


def inbox(workspace, setup, query=""):
    url = f"/api/v1/workspaces/{workspace.slug}/agent-sessions/{setup['session'].id}/inbox/{query}"
    response = setup["client"].get(url)
    assert response.status_code == 200, response.data
    return response.data["results"]


def word(row):
    """The last word of a mention, which names its writer in these specs, or the whole body of anything else."""
    return row["body"].split()[-1] if row["kind"] == "mention" else row["body"] or "plane"


@pytest.mark.django_db
def test_members_above_guest_and_agents_wake_the_session_guests_and_outsiders_do_not(workspace, create_user, setup):
    project = setup["project"]
    writers = {
        "admin": create_user,
        "member": person(workspace, project, "member", 15, 15),
        "guest": person(workspace, project, "guest", 5, 5),
        "member-as-project-guest": person(workspace, project, "demoted", 15, 5),
        "admin-as-project-guest": person(workspace, project, "boss", 20, 5),
        "left": person(workspace, project, "left", 15, 15),
        "outsider": User.objects.create(email="outsider@plane.so", username="outsider", display_name="outsider"),
    }
    WorkspaceMember.objects.filter(member=writers["left"]).update(is_active=False)
    for name, user in writers.items():
        mention(setup, user, name)
    other, _, _ = agent_sessions.register(
        bots.issue_token(setup["bot"]), workspace, {"harness": "claude-code", "external_id": "claude-other"}
    )
    agent_inbox.deliver(
        workspace_id=workspace.id,
        bot=setup["bot"],
        session=setup["session"],
        kind=AgentInboxMessage.Kind.COMMENT,
        dedupe_key="from-another-session",
        issue=setup["item"],
        actor=setup["bot"].user,
        from_session=other,
        body="agent",
    )
    agent_inbox.deliver(
        workspace_id=workspace.id, bot=setup["bot"], session=setup["session"], kind="handover", dedupe_key="plane"
    )

    rows = inbox(workspace, setup)
    marks = {word(row): row for row in rows}
    assert {name: row["wakes"] for name, row in marks.items()} == {
        "admin": True,
        "member": True,
        "guest": False,
        "member-as-project-guest": False,
        "admin-as-project-guest": True,
        "left": False,
        "outsider": False,
        "agent": True,
        "plane": True,
    }
    assert (marks["guest"]["provenance"], marks["outsider"]["provenance"]) == ("human", "external")


@pytest.mark.django_db
def test_a_transport_reads_only_what_may_wake_and_the_rest_stays_for_the_session(workspace, create_user, setup):
    project = setup["project"]
    mention(setup, create_user, "trusted")
    mention(setup, person(workspace, project, "guest", 5, 5), "held")
    AgentInboxMessage.objects.create(
        workspace=workspace,
        bot=setup["bot"],
        session=setup["session"],
        kind=AgentInboxMessage.Kind.HANDOVER,
        seq=10_000,
        body="before the rule",
        data={},
        dedupe_key="old",
    )

    def bodies(rows):
        return [word(row) for row in rows]

    assert bodies(inbox(workspace, setup, "?wakes=true")) == ["trusted"]
    assert bodies(inbox(workspace, setup, "?wakes=false")) == ["held", "before the rule"]
    everything = inbox(workspace, setup)
    assert bodies(everything) == ["trusted", "held", "before the rule"]
    assert [row["wakes"] for row in everything] == [True, False, None]


@pytest.mark.django_db
def test_the_session_panel_marks_what_did_not_wake_it(session_client, workspace, create_user, setup):
    mention(setup, create_user, "trusted")
    mention(setup, person(workspace, setup["project"], "guest", 5, 5), "held")

    url = f"/api/workspaces/{workspace.slug}/agent-sessions/{setup['session'].id}/panel/"
    response = session_client.get(url)
    assert response.status_code == 200, response.content
    marks = {entry["body"].split()[-1]: entry["wakes"] for entry in response.json()["inbox"]}
    assert marks == {"trusted": True, "held": False}
