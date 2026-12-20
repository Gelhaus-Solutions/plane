# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Every permission the API checks, named.

`rule` is who passes today: "p:" a role in the project, "w:" a role in the
workspace, then A (admin), M (member), G (guest), and "+creator" where whoever
created the object passes too. "instance" is an instance admin, "signed-in" any
account. A workspace admin who belongs to a project counts as its admin, and a
page's owner passes every check on that page.

Nothing enforces from this table yet. endpoints.py says which endpoint checks
which permission, and test_permission_catalogue_app.py holds both to the code.
"""

# Python imports
from dataclasses import dataclass

# Markers for endpoints that check no role
PUBLIC = "public"
ACCOUNT = "signed-in"


@dataclass(frozen=True)
class Permission:
    name: str
    rule: str
    description: str
    # Set where only code inside a handler checks it, naming the file
    checked_in: str = ""


def _permissions(*rows):
    return {row[0]: Permission(*row) for row in rows}


PERMISSIONS = _permissions(
    # Instance
    ("instance.view", "instance", "Open God mode"),
    ("instance.configure", "instance", "Change instance settings and email"),
    ("instance.manage_admins", "instance", "Add and remove instance admins"),
    ("instance.manage_users", "instance", "Create, change and deactivate users and their memberships"),
    ("instance.manage_workspaces", "instance", "List and create workspaces"),
    ("instance.manage_bots", "instance", "Manage bots across workspaces"),
    ("instance.view_audit_log", "instance", "Read the instance audit log and email deliveries"),
    # Workspace
    ("workspace.create", "signed-in", "Create a workspace"),
    ("workspace.view", "w:AMG", "See the workspace and what its projects share"),
    ("workspace.update", "w:A", "Change workspace settings"),
    ("workspace.delete", "w:A", "Delete the workspace"),
    ("workspace.set_logo", "w:A", "Change the workspace logo", "app/views/asset/v2.py"),
    ("workspace.manage_themes", "w:AM", "Manage workspace themes"),
    ("workspace.search", "w:AMG", "Search the workspace"),
    ("workspace.personalise", "w:AMG", "Keep own preferences, quick links and notifications"),
    ("workspace.use_ai", "w:AM", "Use the AI assistant outside a project"),
    ("workspace.view_audit_log", "w:A", "Read the workspace audit log"),
    ("workspace_asset.view", "w:AMG", "Read workspace files"),
    ("workspace_asset.upload", "w:AMG", "Upload and replace workspace files"),
    ("workspace_member.view", "w:AMG", "List workspace members"),
    ("workspace_member.view_profile", "w:AMG", "See a member's work and activity"),
    ("workspace_member.export_activity", "w:AM", "Export a member's activity"),
    ("workspace_member.update", "w:A", "Change a member's role"),
    ("workspace_member.remove", "w:A", "Remove a member"),
    ("workspace_member.leave", "w:AMG", "Leave the workspace"),
    ("workspace_invitation.manage", "w:AM", "Invite people to the workspace"),
    ("workspace_view.view", "w:AMG", "Open workspace views"),
    ("workspace_view.view_all", "w:AM", "See other people's views", "app/views/view/base.py"),
    ("workspace_view.create", "w:AMG", "Create workspace views"),
    ("workspace_view.update", "w:+creator", "Change a workspace view"),
    ("workspace_view.delete", "w:A+creator", "Delete a workspace view"),
    ("favorite.manage", "w:AM", "Keep favorites"),
    ("sticky.view", "w:AMG", "Read own stickies"),
    ("sticky.create", "w:AMG", "Write stickies"),
    ("sticky.update", "w:+creator", "Change a sticky"),
    ("sticky.delete", "w:+creator", "Delete a sticky"),
    ("draft.view", "w:AMG", "Read drafts"),
    ("draft.create", "w:AMG", "Write drafts"),
    ("draft.update", "w:AM+creator", "Change a draft"),
    ("draft.delete", "w:A+creator", "Delete a draft"),
    ("draft.publish", "w:AM", "Turn a draft into a work item"),
    ("dashboard.view", "w:AM", "Open dashboards"),
    ("dashboard.manage", "w:AM", "Create, change and delete dashboards"),
    ("analytics.view", "w:AM", "Open workspace analytics"),
    ("analytics.view_overview", "w:AMG", "See project counts"),
    ("analytics.manage_views", "w:AM", "Save analytics views"),
    ("analytics.export", "w:AM", "Export analytics"),
    ("work_item.export", "w:AM", "Export work items"),
    ("priority.view", "w:AMG", "List priorities"),
    ("priority.manage", "w:A", "Create, change and delete priorities"),
    ("state_group.view", "w:AMG", "List state groups"),
    ("state_group.manage", "w:A", "Create, change and delete state groups"),
    ("property.view", "w:AMG", "List work item properties"),
    ("property.manage", "w:A", "Create, change and delete work item properties"),
    ("webhook.manage", "w:A", "Manage webhooks"),
    ("bot.view", "w:AM", "List bots"),
    ("bot.manage", "w:A", "Manage bots and their tokens"),
    ("agent_session.use", "w:AMG", "Run an agent session"),
    ("agent_session.view", "w:AM", "Watch agent sessions"),
    # Project
    ("project.view", "w:AMG", "List and open projects"),
    ("project.view_summary", "w:AM", "Read a project's summary"),
    ("project.create", "w:AM", "Create projects"),
    ("project.join", "w:AM", "Join a project"),
    ("project.update", "p:A", "Change project settings"),
    ("project.set_cover", "p:A", "Change the project cover", "app/views/asset/v2.py"),
    ("project.delete", "p:A", "Delete the project"),
    ("project.archive", "p:AM", "Archive and restore the project"),
    ("project.publish", "p:AM", "Publish the project as a public board"),
    ("project.view_publication", "p:AMG", "See where the project is published"),
    ("project.personalise", "p:AMG", "Keep own display settings"),
    ("project.favorite", "p:AM", "Keep favorites in a project"),
    ("project.use_ai", "p:AM", "Use the AI assistant"),
    ("project_asset.view", "p:AMG", "Read project files"),
    ("project_asset.upload", "p:AMG", "Upload files"),
    ("project_asset.manage_others", "p:AM", "Change other people's files", "app/views/asset/v2.py"),
    ("project_member.view", "p:AMG", "List project members"),
    ("project_member.add", "p:A", "Add and invite members"),
    ("project_member.update", "p:A", "Change a member's role"),
    ("project_member.remove", "p:A", "Remove a member"),
    ("project_member.leave", "p:AMG", "Leave the project"),
    ("project_analytics.view", "p:AM", "Open project analytics"),
    ("state.view", "p:AMG", "List states"),
    ("state.manage", "p:A", "Create, change and delete states"),
    ("label.view", "p:AMG", "List labels"),
    ("label.manage", "p:A", "Create, change and delete labels"),
    ("estimate.view", "p:AMG", "List estimates"),
    ("estimate.manage", "p:AM", "Create, change and delete estimates"),
    # Work items
    ("work_item.view", "p:AMG", "Read work items and their history"),
    ("work_item.view_all", "p:AM", "Read other people's work items", "app/permissions/base.py"),
    ("work_item.create", "p:AM", "Create work items"),
    ("work_item.update", "p:AM+creator", "Change work items"),
    ("work_item.delete", "p:A+creator", "Delete a work item"),
    ("work_item.bulk_delete", "p:A", "Delete work items in bulk"),
    ("work_item.archive", "p:AM", "Archive and restore work items"),
    ("work_item.link", "p:AM", "Manage links, relations and sub-items"),
    ("work_item.be_assigned", "p:AM", "Be assigned work items", "app/serializers/issue.py"),
    ("work_item.subscribe", "p:AMG", "Subscribe to a work item"),
    ("work_item.manage_subscribers", "p:AM", "Subscribe other people"),
    ("work_item.react", "p:AMG", "React to work items and comments"),
    ("work_item.assign_agent", "p:AM", "Put agents on work items and answer them"),
    ("work_item.agent_work", "p:AM", "Claim a work item and report as an agent"),
    ("comment.create", "p:AMG", "Comment"),
    ("comment.update", "p:A+creator", "Change a comment"),
    ("comment.delete", "p:A+creator", "Delete a comment"),
    ("attachment.upload", "p:AMG", "Attach files"),
    ("attachment.delete", "p:A+creator", "Delete an attachment"),
    # Intake
    ("intake.manage", "p:AM", "Set up intake"),
    ("intake.view", "p:AMG", "Read intake"),
    ("intake.submit", "p:AMG", "Submit to intake"),
    ("intake.update", "p:A+creator", "Change an intake item"),
    ("intake.delete", "p:A+creator", "Delete an intake item"),
    ("intake.triage", "p:A", "Accept, decline and snooze intake items", "app/views/intake/base.py"),
    # Cycles and modules
    ("cycle.view", "p:AMG", "Open cycles"),
    ("cycle.create", "p:AM", "Create cycles"),
    ("cycle.update", "p:AM", "Change and archive cycles"),
    ("cycle.delete", "p:A+creator", "Delete a cycle"),
    ("cycle.manage_work_items", "p:AM", "Add and remove a cycle's work items"),
    ("module.view", "p:AMG", "Open modules"),
    ("module.create", "p:AM", "Create modules"),
    ("module.update", "p:AM", "Change and archive modules"),
    ("module.delete", "p:A+creator", "Delete a module"),
    ("module.manage_work_items", "p:AM", "Add and remove a module's work items"),
    # Epics, views and pages
    ("epic.view", "p:AMG", "Open epics"),
    ("epic.create", "p:AM", "Create and convert epics"),
    ("epic.update", "p:AM", "Change epics, their waves and updates"),
    ("epic.delete_wave", "p:A", "Delete an epic wave"),
    ("view.view", "p:AMG", "Open project views"),
    ("view.create", "p:AMG", "Create project views"),
    ("view.update", "p:+creator", "Change a view"),
    ("view.delete", "p:A+creator", "Delete a view"),
    ("page.view", "p:AMG", "Read pages"),
    ("page.create", "p:AM", "Create and duplicate pages"),
    ("page.update", "p:AM", "Edit pages"),
    ("page.manage_access", "p:AM", "Make a page public or private"),
    ("page.lock", "p:AM", "Lock and unlock pages"),
    ("page.archive", "p:AM", "Archive and restore pages"),
    ("page.delete", "p:A", "Delete a page"),
)
