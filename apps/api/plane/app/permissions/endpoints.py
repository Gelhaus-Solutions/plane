# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The permission each routed endpoint checks.

`{view: {handler: permission}}`, the view named without the leading "plane.". A
plain name means the route applies the permission's own rule. `at(name, rule)`
means the route applies another one: the handler narrows it further, filters by
membership, or the two APIs disagree. A view given only PUBLIC or ACCOUNT checks
no role in any handler.
"""

# Python imports
from dataclasses import dataclass

# Module imports
from .catalogue import ACCOUNT, PUBLIC


@dataclass(frozen=True)
class At:
    permission: str
    rule: str


def at(permission, rule):
    return At(permission, rule)


def _same(permission, *handlers):
    return {handler: permission for handler in handlers}


def _epics(module, suffix):
    def view(name):
        return f"{module}.{name}{suffix}"

    return {
        view("EpicUpdates"): {"get": "epic.view", "post": "epic.update"},
        view("EpicWaveDetail"): {"patch": "epic.update", "delete": "epic.delete_wave"},
        view("EpicWaves"): {"get": "epic.view", "post": "epic.update"},
        view("ProjectEpicConvert"): {"post": "epic.create"},
        view("ProjectEpicDetail"): {"get": "epic.view", "patch": "epic.update"},
        view("ProjectEpics"): {"get": "epic.view", "post": "epic.create"},
        view("WorkspaceEpics"): {"get": at("epic.view", "w:AMG")},
    }


# The web app's API, /api/
_APP = {
    # Agents
    "app.views.agent.base.ProjectAgentRowsEndpoint": {"get": "work_item.view"},
    "app.views.agent.base.WorkItemAgentsEndpoint": {
        "get": "work_item.view",
        **_same("work_item.assign_agent", "post", "delete"),
    },
    "app.views.agent.base.WorkItemClaimEndpoint": {"delete": "work_item.assign_agent"},
    "app.views.agent.base.WorkspaceAgentSessionEndpoint": {"get": at("agent_session.view", "w:AMG")},
    "app.views.agent.base.WorkspaceAgentSessionPanelEndpoint": {"get": "agent_session.view"},
    "app.views.agent.base.WorkspaceAgentSessionsEndpoint": {"get": "agent_session.view"},
    "app.views.agent.steering.WorkItemAgentActivityEndpoint": {"get": "work_item.view"},
    "app.views.agent.steering.WorkItemQuestionAnswerEndpoint": {"post": "work_item.assign_agent"},
    "app.views.agent.steering.WorkItemQuestionEndpoint": {"delete": "work_item.assign_agent"},
    "app.views.agent.steering.WorkspaceNeedsYouEndpoint": {"get": "agent_session.view"},
    # Analytics
    "app.views.analytic.advance.AdvanceAnalyticsChartEndpoint": {"get": "analytics.view"},
    "app.views.analytic.advance.AdvanceAnalyticsEndpoint": {"get": "analytics.view"},
    "app.views.analytic.advance.AdvanceAnalyticsStatsEndpoint": {"get": "analytics.view"},
    "app.views.analytic.base.AnalyticViewViewset": _same(
        "analytics.manage_views", "list", "retrieve", "create", "partial_update", "destroy"
    ),
    "app.views.analytic.base.AnalyticsEndpoint": {"get": "analytics.view"},
    "app.views.analytic.base.DefaultAnalyticsEndpoint": {"get": "analytics.view_overview"},
    "app.views.analytic.base.ExportAnalyticsEndpoint": {"post": "analytics.export"},
    "app.views.analytic.base.ProjectStatsEndpoint": {"get": "analytics.view_overview"},
    "app.views.analytic.base.SavedAnalyticEndpoint": {"get": "analytics.view"},
    "app.views.analytic.insights.AnalyticsInsightsEndpoint": {"get": "analytics.view"},
    "app.views.analytic.project_analytics.ProjectAdvanceAnalyticsChartEndpoint": {
        "get": at("project_analytics.view", "p:AMG")
    },
    "app.views.analytic.project_analytics.ProjectAdvanceAnalyticsEndpoint": {"get": "project_analytics.view"},
    "app.views.analytic.project_analytics.ProjectAdvanceAnalyticsStatsEndpoint": {"get": "project_analytics.view"},
    # Account
    "app.views.api.ApiTokenEndpoint": ACCOUNT,
    "app.views.external.base.UnsplashEndpoint": ACCOUNT,
    "app.views.notification.base.UserNotificationPreferenceEndpoint": ACCOUNT,
    "app.views.timezone.base.TimezoneEndpoint": PUBLIC,
    "app.views.user.base.AccountEndpoint": ACCOUNT,
    "app.views.user.base.ProfileEndpoint": ACCOUNT,
    "app.views.user.base.UpdateUserOnBoardedEndpoint": ACCOUNT,
    "app.views.user.base.UpdateUserTourCompletedEndpoint": ACCOUNT,
    "app.views.user.base.UserActivityEndpoint": ACCOUNT,
    "app.views.user.base.UserEndpoint": ACCOUNT,
    "app.views.user.base.UserSessionEndpoint": PUBLIC,
    # Files
    "app.views.asset.base.FileAssetEndpoint": {
        "get": "workspace_asset.view",
        **_same("workspace_asset.upload", "post", "delete"),
    },
    "app.views.asset.base.FileAssetViewSet": {"restore": "workspace_asset.upload"},
    "app.views.asset.base.UserAssetsEndpoint": ACCOUNT,
    "app.views.asset.v2.AssetCheckEndpoint": {"get": "workspace_asset.view"},
    "app.views.asset.v2.AssetRestoreEndpoint": {"post": "workspace_asset.upload"},
    "app.views.asset.v2.DuplicateAssetEndpoint": {"post": "workspace_asset.upload"},
    "app.views.asset.v2.ProjectAssetDownloadEndpoint": {"get": "project_asset.view"},
    "app.views.asset.v2.ProjectAssetEndpoint": {
        "get": "project_asset.view",
        **_same("project_asset.upload", "post", "patch", "delete"),
    },
    "app.views.asset.v2.ProjectBulkAssetEndpoint": {"post": "project_asset.upload"},
    "app.views.asset.v2.StaticFileAssetEndpoint": PUBLIC,
    "app.views.asset.v2.UserAssetsV2Endpoint": ACCOUNT,
    "app.views.asset.v2.WorkspaceAssetDownloadEndpoint": {"get": "workspace_asset.view"},
    "app.views.asset.v2.WorkspaceFileAssetEndpoint": {
        "get": "workspace_asset.view",
        **_same("workspace_asset.upload", "post", "patch", "delete"),
    },
    # Cycles
    "app.views.cycle.archive.CycleArchiveUnarchiveEndpoint": {
        "get": at("cycle.view", "p:AM"),
        **_same("cycle.update", "post", "delete"),
    },
    "app.views.cycle.base.CycleAnalyticsEndpoint": {"get": "cycle.view"},
    "app.views.cycle.base.CycleDateCheckEndpoint": {"post": "cycle.create"},
    "app.views.cycle.base.CycleFavoriteViewSet": _same("project.favorite", "create", "destroy"),
    "app.views.cycle.base.CycleProgressEndpoint": {"get": "cycle.view"},
    "app.views.cycle.base.CycleUserPropertiesEndpoint": _same("project.personalise", "get", "patch"),
    "app.views.cycle.base.CycleViewSet": {
        "list": "cycle.view",
        "retrieve": at("cycle.view", "p:AM"),
        "create": "cycle.create",
        "partial_update": "cycle.update",
        "destroy": "cycle.delete",
    },
    "app.views.cycle.base.TransferCycleIssueEndpoint": {"post": "cycle.manage_work_items"},
    "app.views.cycle.issue.CycleIssueViewSet": {
        "list": at("cycle.view", "p:AM"),
        **_same("cycle.manage_work_items", "create", "destroy"),
    },
    # Dashboards
    "app.views.dashboard.base.DashboardChartEndpoint": {"post": "dashboard.view"},
    "app.views.dashboard.base.DashboardDataEndpoint": {"get": "dashboard.view"},
    "app.views.dashboard.base.DashboardDetailEndpoint": {
        "get": "dashboard.view",
        **_same("dashboard.manage", "patch", "delete"),
    },
    "app.views.dashboard.base.DashboardDuplicateEndpoint": {"post": "dashboard.manage"},
    "app.views.dashboard.base.DashboardFavoriteEndpoint": _same("dashboard.view", "post", "delete"),
    "app.views.dashboard.base.DashboardLayoutEndpoint": {"post": "dashboard.manage"},
    "app.views.dashboard.base.DashboardListEndpoint": {"get": "dashboard.view", "post": "dashboard.manage"},
    "app.views.dashboard.base.DashboardPreviewEndpoint": {"post": "dashboard.view"},
    "app.views.dashboard.base.DashboardWidgetDetailEndpoint": _same("dashboard.manage", "patch", "delete"),
    "app.views.dashboard.base.DashboardWidgetsEndpoint": {"post": "dashboard.manage"},
    # Epics
    **_epics("app.views.epic.base", "Endpoint"),
    # Estimates
    "app.views.estimate.base.BulkEstimatePointEndpoint": {
        **_same("estimate.view", "list", "retrieve"),
        **_same("estimate.manage", "create", "partial_update", "destroy"),
    },
    "app.views.estimate.base.EstimatePointEndpoint": _same("estimate.manage", "create", "partial_update", "destroy"),
    "app.views.estimate.base.ProjectEstimatePointEndpoint": {"get": at("estimate.view", "p:AM")},
    # Export and AI
    "app.views.exporter.base.ExportIssuesEndpoint": _same("work_item.export", "get", "post"),
    "app.views.external.base.GPTIntegrationEndpoint": {"post": "project.use_ai"},
    "app.views.external.base.WorkspaceGPTIntegrationEndpoint": {"post": "workspace.use_ai"},
    # Intake
    "app.views.intake.base.IntakeIssueViewSet": {
        "list": "intake.view",
        "retrieve": at("intake.view", "p:AMG+creator"),
        "create": "intake.submit",
        "partial_update": "intake.update",
        "destroy": "intake.delete",
    },
    "app.views.intake.base.IntakeViewSet": {
        "list": "intake.manage",
        # The decorator sits on perform_create, so the route itself checks nothing
        "create": at("intake.manage", ACCOUNT),
        "destroy": "intake.manage",
    },
    "app.views.intake.base.IntakeWorkItemDescriptionVersionEndpoint": {"get": "intake.view"},
    # Work items
    "app.views.issue.activity.IssueActivityEndpoint": {"get": "work_item.view"},
    "app.views.issue.archive.BulkArchiveIssuesEndpoint": {"post": "work_item.archive"},
    "app.views.issue.archive.IssueArchiveViewSet": {
        **_same(at("work_item.view", "p:AM"), "list", "retrieve"),
        **_same("work_item.archive", "archive", "unarchive"),
    },
    "app.views.issue.attachment.IssueAttachmentEndpoint": {
        "get": "work_item.view",
        "post": "attachment.upload",
        "delete": "attachment.delete",
    },
    "app.views.issue.attachment.IssueAttachmentV2Endpoint": {
        "get": "work_item.view",
        **_same("attachment.upload", "post", "patch"),
        "delete": "attachment.delete",
    },
    "app.views.issue.base.BulkDeleteIssuesEndpoint": {"delete": "work_item.bulk_delete"},
    "app.views.issue.base.DeletedIssuesListViewSet": {"get": "work_item.view"},
    "app.views.issue.base.IssueBulkUpdateDateEndpoint": {"post": at("work_item.update", "p:AM")},
    "app.views.issue.base.IssueDetailEndpoint": {"get": "work_item.view"},
    "app.views.issue.base.IssueDetailIdentifierEndpoint": {"get": at("work_item.view", ACCOUNT)},
    "app.views.issue.base.IssueListEndpoint": {"get": "work_item.view"},
    "app.views.issue.base.IssueMetaEndpoint": {"get": "work_item.view"},
    "app.views.issue.base.IssuePaginatedViewSet": {"list": "work_item.view"},
    "app.views.issue.base.IssueViewSet": {
        "list": "work_item.view",
        "retrieve": at("work_item.view", "p:AMG+creator"),
        "create": "work_item.create",
        "partial_update": "work_item.update",
        "destroy": "work_item.delete",
    },
    "app.views.issue.base.ProjectUserDisplayPropertyEndpoint": _same("project.personalise", "get", "patch"),
    "app.views.issue.comment.CommentReactionViewSet": {
        "list": "work_item.view",
        **_same("work_item.react", "create", "destroy"),
    },
    "app.views.issue.comment.IssueCommentViewSet": {
        **_same("work_item.view", "list", "retrieve"),
        "create": "comment.create",
        "partial_update": "comment.update",
        "destroy": "comment.delete",
    },
    "app.views.issue.label.BulkCreateIssueLabelsEndpoint": {"post": "label.manage"},
    "app.views.issue.label.LabelViewSet": {
        **_same(at("label.view", "w:AMG"), "list", "retrieve"),
        **_same("label.manage", "create", "update", "partial_update", "destroy"),
    },
    "app.views.issue.link.IssueLinkViewSet": {
        **_same("work_item.view", "list", "retrieve"),
        **_same("work_item.link", "create", "update", "partial_update", "destroy"),
    },
    "app.views.issue.reaction.IssueReactionViewSet": {
        "list": "work_item.view",
        **_same("work_item.react", "create", "destroy"),
    },
    "app.views.issue.relation.IssueRelationViewSet": {
        "list": "work_item.view",
        **_same("work_item.link", "create", "remove_relation"),
    },
    "app.views.issue.sub_issue.SubIssuesEndpoint": {"get": "work_item.view", "post": "work_item.link"},
    "app.views.issue.subscriber.IssueSubscriberViewSet": {
        "list": "work_item.view",
        **_same("work_item.manage_subscribers", "create", "destroy"),
        **_same("work_item.subscribe", "subscribe", "unsubscribe", "subscription_status"),
    },
    "app.views.issue.version.IssueVersionEndpoint": {"get": "work_item.view"},
    "app.views.issue.version.WorkItemDescriptionVersionEndpoint": {"get": "work_item.view"},
    # Modules
    "app.views.module.archive.ModuleArchiveUnarchiveEndpoint": {
        "get": "module.view",
        **_same("module.update", "post", "delete"),
    },
    "app.views.module.base.ModuleFavoriteViewSet": _same(at("project.favorite", "p:AMG"), "list", "create", "destroy"),
    "app.views.module.base.ModuleLinkViewSet": {
        **_same("module.view", "list", "retrieve"),
        **_same("module.update", "create", "update", "partial_update", "destroy"),
    },
    "app.views.module.base.ModuleUserPropertiesEndpoint": _same("project.personalise", "get", "patch"),
    "app.views.module.base.ModuleViewSet": {
        "list": "module.view",
        "retrieve": at("module.view", "p:AM"),
        "create": "module.create",
        "partial_update": "module.update",
        "destroy": "module.delete",
    },
    "app.views.module.issue.ModuleIssueViewSet": {
        "list": at("module.view", "p:AM"),
        **_same("module.manage_work_items", "create_issue_modules", "create_module_issues", "destroy"),
    },
    # Notifications
    "app.views.notification.base.MarkAllReadNotificationViewSet": {"create": "workspace.personalise"},
    "app.views.notification.base.NotificationViewSet": _same(
        "workspace.personalise", "list", "partial_update", "mark_read", "mark_unread", "archive", "unarchive"
    ),
    "app.views.notification.base.UnreadNotificationEndpoint": {"get": "workspace.personalise"},
    # Pages
    "app.views.page.base.PageDuplicateEndpoint": {"post": "page.create"},
    "app.views.page.base.PageFavoriteViewSet": _same("project.favorite", "create", "destroy"),
    "app.views.page.base.PageViewSet": {
        **_same("page.view", "list", "retrieve", "summary"),
        "create": "page.create",
        "partial_update": "page.update",
        "access": "page.manage_access",
        "lock": "page.lock",
        "unlock": at("page.lock", "p:A"),
        "archive": "page.archive",
        "unarchive": at("page.archive", "p:A"),
        "destroy": "page.delete",
    },
    "app.views.page.base.PagesDescriptionViewSet": {"retrieve": "page.view", "partial_update": "page.update"},
    "app.views.page.live.PageLiveAccessEndpoint": {"get": at("page.view", ACCOUNT)},
    "app.views.page.version.PageVersionEndpoint": {"get": "page.view"},
    # Projects
    "app.views.project.base.DeployBoardViewSet": {
        **_same("project.view_publication", "list", "retrieve"),
        **_same("project.publish", "create", "partial_update", "destroy"),
    },
    "app.views.project.base.ProjectArchiveUnarchiveEndpoint": _same("project.archive", "post", "delete"),
    "app.views.project.base.ProjectFavoritesViewSet": _same(at("project.favorite", ACCOUNT), "create", "destroy"),
    "app.views.project.base.ProjectIdentifierEndpoint": _same("project.create", "get", "delete"),
    "app.views.project.base.ProjectUserViewsEndpoint": ACCOUNT,
    "app.views.project.base.ProjectViewSet": {
        **_same("project.view", "list", "list_detail", "retrieve"),
        "create": "project.create",
        "partial_update": at("project.update", ACCOUNT),
        "destroy": at("project.delete", ACCOUNT),
    },
    "app.views.project.invite.ProjectInvitationsViewset": {
        **_same(at("project_member.view", "p:A"), "list", "retrieve"),
        "create": "project_member.add",
        "destroy": "project_member.remove",
    },
    "app.views.project.invite.ProjectJoinEndpoint": PUBLIC,
    "app.views.project.invite.UserProjectInvitationsViewset": {"create": "project.join"},
    "app.views.project.member.ProjectMemberPreferenceEndpoint": _same("project.personalise", "get", "patch"),
    "app.views.project.member.ProjectMemberUserEndpoint": ACCOUNT,
    "app.views.project.member.ProjectMemberViewSet": {
        **_same("project_member.view", "list", "retrieve"),
        "create": "project_member.add",
        "partial_update": "project_member.update",
        "destroy": "project_member.remove",
        "leave": "project_member.leave",
    },
    "app.views.project.member.UserProjectRolesEndpoint": {"get": "workspace.view"},
    # Search
    "app.views.search.base.GlobalSearchEndpoint": {"get": at("workspace.search", ACCOUNT)},
    "app.views.search.base.SearchEndpoint": {"get": "workspace.search"},
    "app.views.search.issue.IssueSearchEndpoint": {"get": at("work_item.view", ACCOUNT)},
    # States
    "app.views.state.base.IntakeStateEndpoint": {"get": "state.view"},
    "app.views.state.base.StateViewSet": {
        **_same("state.view", "list", "retrieve"),
        **_same("state.manage", "create", "partial_update", "destroy", "mark_as_default"),
    },
    # Project views
    "app.views.view.base.IssueViewFavoriteViewSet": _same("project.favorite", "create", "destroy"),
    "app.views.view.base.IssueViewViewSet": {
        **_same("view.view", "list", "retrieve"),
        "create": "view.create",
        "partial_update": "view.update",
        "destroy": "view.delete",
    },
    # Workspace views
    "app.views.view.base.WorkspaceViewIssuesViewSet": {"list": at("work_item.view", "w:AMG")},
    "app.views.view.base.WorkspaceViewViewSet": {
        **_same("workspace_view.view", "list", "retrieve"),
        "create": "workspace_view.create",
        "partial_update": "workspace_view.update",
        "destroy": "workspace_view.delete",
    },
    # Webhooks
    "app.views.webhook.base.WebhookEndpoint": _same("webhook.manage", "get", "post", "patch", "delete"),
    "app.views.webhook.base.WebhookLogsEndpoint": {"get": "webhook.manage"},
    "app.views.webhook.base.WebhookSecretRegenerateEndpoint": {"post": "webhook.manage"},
    # Workspace
    "app.views.workspace.audit.WorkspaceAuditEventEndpoint": {"get": "workspace.view_audit_log"},
    "app.views.workspace.base.ExportWorkspaceUserActivityEndpoint": {"post": "workspace_member.export_activity"},
    "app.views.workspace.base.UserWorkSpacesEndpoint": ACCOUNT,
    "app.views.workspace.base.UserWorkspaceDashboardEndpoint": ACCOUNT,
    "app.views.workspace.base.WorkSpaceAvailabilityCheckEndpoint": ACCOUNT,
    "app.views.workspace.base.WorkSpaceViewSet": {
        "list": "workspace.view",
        "retrieve": at("workspace.view", ACCOUNT),
        "create": "workspace.create",
        **_same("workspace.update", "update", "partial_update"),
        "destroy": "workspace.delete",
    },
    "app.views.workspace.base.WorkspaceThemeViewSet": _same(
        "workspace.manage_themes", "list", "retrieve", "create", "partial_update", "destroy"
    ),
    "app.views.workspace.bot.WorkspaceBotEndpoint": {
        "get": "bot.view",
        **_same("bot.manage", "post", "patch", "delete"),
    },
    "app.views.workspace.bot.WorkspaceBotProjectEndpoint": _same("bot.manage", "post", "delete"),
    "app.views.workspace.bot.WorkspaceBotTokenDetailEndpoint": _same("bot.manage", "post", "delete"),
    "app.views.workspace.bot.WorkspaceBotTokenEndpoint": _same("bot.manage", "get", "post"),
    "app.views.workspace.cycle.WorkspaceCyclesEndpoint": {"get": at("cycle.view", "w:AMG")},
    "app.views.workspace.draft.WorkspaceDraftIssueViewSet": {
        "list": "draft.view",
        "retrieve": at("draft.view", "w:A+creator"),
        "create": "draft.create",
        "partial_update": "draft.update",
        "destroy": "draft.delete",
        "create_draft_to_issue": "draft.publish",
    },
    "app.views.workspace.estimate.WorkspaceEstimatesEndpoint": {"get": at("estimate.view", "w:AMG")},
    "app.views.workspace.favorite.WorkspaceFavoriteEndpoint": _same(
        "favorite.manage", "get", "post", "patch", "delete"
    ),
    "app.views.workspace.favorite.WorkspaceFavoriteGroupEndpoint": {"get": "favorite.manage"},
    "app.views.workspace.home.WorkspaceHomePreferenceViewSet": _same("workspace.personalise", "get", "patch"),
    "app.views.workspace.invite.UserWorkspaceInvitationsViewSet": ACCOUNT,
    "app.views.workspace.invite.WorkspaceInvitationsViewset": _same(
        "workspace_invitation.manage", "list", "retrieve", "create", "partial_update", "destroy"
    ),
    "app.views.workspace.invite.WorkspaceJoinEndpoint": PUBLIC,
    "app.views.workspace.label.WorkspaceLabelsEndpoint": {"get": at("label.view", "w:AMG")},
    "app.views.workspace.member.WorkSpaceMemberViewSet": {
        **_same("workspace_member.view", "list", "retrieve"),
        "partial_update": "workspace_member.update",
        "destroy": "workspace_member.remove",
        "leave": "workspace_member.leave",
    },
    "app.views.workspace.member.WorkspaceMemberUserEndpoint": ACCOUNT,
    "app.views.workspace.member.WorkspaceMemberUserViewsEndpoint": ACCOUNT,
    "app.views.workspace.member.WorkspaceProjectMemberEndpoint": {"get": at("project_member.view", "w:AMG")},
    "app.views.workspace.module.WorkspaceModulesEndpoint": {"get": at("module.view", "w:AMG")},
    "app.views.workspace.priority.WorkspacePrioritiesEndpoint": {"get": "priority.view", "post": "priority.manage"},
    "app.views.workspace.priority.WorkspacePriorityDetailEndpoint": _same("priority.manage", "patch", "delete"),
    "app.views.workspace.quick_link.QuickLinkViewSet": _same(
        "workspace.personalise", "list", "retrieve", "create", "partial_update", "destroy"
    ),
    "app.views.workspace.recent_visit.UserRecentVisitViewSet": {"list": "workspace.personalise"},
    "app.views.workspace.state.WorkspaceStatesEndpoint": {"get": at("state.view", "w:AMG")},
    "app.views.workspace.state_group.WorkspaceStateGroupDetailEndpoint": _same("state_group.manage", "patch", "delete"),
    "app.views.workspace.state_group.WorkspaceStateGroupStatesEndpoint": {"get": at("state_group.view", "w:A")},
    "app.views.workspace.state_group.WorkspaceStateGroupsEndpoint": {
        "get": "state_group.view",
        "post": "state_group.manage",
    },
    "app.views.workspace.sticky.WorkspaceStickyViewSet": {
        "list": "sticky.view",
        "create": "sticky.create",
        "partial_update": "sticky.update",
        "destroy": "sticky.delete",
    },
    "app.views.workspace.user.UserActivityGraphEndpoint": ACCOUNT,
    "app.views.workspace.user.UserIssueCompletedGraphEndpoint": ACCOUNT,
    "app.views.workspace.user.UserLastProjectWithWorkspaceEndpoint": ACCOUNT,
    "app.views.workspace.user.WorkspaceUserActivityEndpoint": {"get": "workspace_member.view_profile"},
    "app.views.workspace.user.WorkspaceUserProfileEndpoint": {"get": at("workspace_member.view_profile", ACCOUNT)},
    "app.views.workspace.user.WorkspaceUserProfileIssuesEndpoint": {"get": "workspace_member.view_profile"},
    "app.views.workspace.user.WorkspaceUserProfileStatsEndpoint": {"get": "workspace_member.view_profile"},
    "app.views.workspace.user.WorkspaceUserPropertiesEndpoint": _same("workspace.personalise", "get", "patch"),
    "app.views.workspace.user_preference.WorkspaceUserPreferenceViewSet": _same(
        "workspace.personalise", "get", "patch"
    ),
}

# The public API, /api/v1/
_API = {
    # Agents
    **{
        f"api.views.agent_session.AgentSession{name}APIEndpoint": _same("agent_session.use", *handlers)
        for name, handlers in {
            "Detail": ("get",),
            "End": ("post",),
            "Heartbeat": ("post",),
            "Inbox": ("get",),
            "InboxAck": ("post",),
            "ListCreate": ("get", "post"),
            "Work": ("get",),
        }.items()
    },
    "api.views.agent_session.WorkItemAgentsAPIEndpoint": {
        "get": "work_item.view",
        **_same("work_item.assign_agent", "post", "delete"),
    },
    "api.views.agent_session.WorkItemClaimAPIEndpoint": {
        "get": "work_item.view",
        **_same("work_item.agent_work", "post", "patch", "delete"),
    },
    "api.views.agent_steering.WorkItemAgentActivityAPIEndpoint": {
        "get": "work_item.view",
        "post": "work_item.agent_work",
    },
    "api.views.agent_steering.WorkItemQuestionAPIEndpoint": {
        "get": "work_item.view",
        "delete": "work_item.agent_work",
    },
    "api.views.agent_steering.WorkItemQuestionListAPIEndpoint": {
        "get": "work_item.view",
        "post": "work_item.agent_work",
    },
    "api.views.agent_steering.WorkItemReviewAPIEndpoint": {"post": "work_item.agent_work"},
    # Files
    "api.views.asset.GenericAssetEndpoint": {
        "get": "workspace_asset.view",
        **_same("workspace_asset.upload", "post", "patch"),
    },
    "api.views.asset.UserAssetEndpoint": ACCOUNT,
    "api.views.asset.UserServerAssetEndpoint": ACCOUNT,
    # Cycles
    "api.views.cycle.CycleArchiveUnarchiveAPIEndpoint": {
        "get": "cycle.view",
        **_same("cycle.update", "post", "delete"),
    },
    "api.views.cycle.CycleDetailAPIEndpoint": {
        "get": "cycle.view",
        "patch": "cycle.update",
        "delete": at("cycle.delete", "p:AM"),
    },
    "api.views.cycle.CycleIssueDetailAPIEndpoint": {"get": "cycle.view", "delete": "cycle.manage_work_items"},
    "api.views.cycle.CycleIssueListCreateAPIEndpoint": {"get": "cycle.view", "post": "cycle.manage_work_items"},
    "api.views.cycle.CycleListCreateAPIEndpoint": {"get": "cycle.view", "post": "cycle.create"},
    "api.views.cycle.CycleListLiteAPIEndpoint": {"get": "cycle.view"},
    "api.views.cycle.TransferCycleIssueAPIEndpoint": {"post": "cycle.manage_work_items"},
    # Dashboards
    "api.views.dashboard.DashboardChartAPIEndpoint": {"post": "dashboard.view"},
    "api.views.dashboard.DashboardDataAPIEndpoint": {"get": "dashboard.view"},
    "api.views.dashboard.DashboardDetailAPIEndpoint": {
        "get": "dashboard.view",
        **_same("dashboard.manage", "patch", "delete"),
    },
    "api.views.dashboard.DashboardDuplicateAPIEndpoint": {"post": "dashboard.manage"},
    "api.views.dashboard.DashboardListAPIEndpoint": {"get": "dashboard.view", "post": "dashboard.manage"},
    "api.views.dashboard.DashboardWidgetDetailAPIEndpoint": _same("dashboard.manage", "patch", "delete"),
    "api.views.dashboard.DashboardWidgetsAPIEndpoint": {"post": "dashboard.manage"},
    # Epics
    **_epics("api.views.epic", "APIEndpoint"),
    # Intake
    "api.views.intake.IntakeIssueDetailAPIEndpoint": {
        "get": "intake.view",
        "patch": at("intake.update", "p:AMG"),
        "delete": at("intake.delete", "p:AMG"),
    },
    "api.views.intake.IntakeIssueListCreateAPIEndpoint": {"get": "intake.view", "post": "intake.submit"},
    # Invitations
    "api.views.invite.WorkspaceInvitationsViewset": _same(
        at("workspace_invitation.manage", "w:A"),
        "list",
        "retrieve",
        "create",
        "update",
        "partial_update",
        "destroy",
    ),
    # Work items
    "api.views.issue.IssueActivityDetailAPIEndpoint": {"get": "work_item.view"},
    "api.views.issue.IssueActivityListAPIEndpoint": {"get": "work_item.view"},
    "api.views.issue.IssueAttachmentDetailAPIEndpoint": {
        "get": at("work_item.view", ACCOUNT),
        "patch": at("attachment.upload", ACCOUNT),
        "delete": at("attachment.delete", ACCOUNT),
    },
    "api.views.issue.IssueAttachmentListCreateAPIEndpoint": {
        "get": at("work_item.view", ACCOUNT),
        "post": at("attachment.upload", ACCOUNT),
    },
    "api.views.issue.IssueCommentDetailAPIEndpoint": {
        "get": "work_item.view",
        "patch": at("comment.update", "p:AMG"),
        "delete": at("comment.delete", "p:AMG"),
    },
    "api.views.issue.IssueCommentListCreateAPIEndpoint": {"get": "work_item.view", "post": "comment.create"},
    "api.views.issue.IssueDetailAPIEndpoint": {
        "get": "work_item.view",
        "patch": at("work_item.update", "p:AM"),
        "delete": at("work_item.delete", "p:AM"),
    },
    "api.views.issue.IssueLinkDetailAPIEndpoint": {
        "get": "work_item.view",
        **_same("work_item.link", "patch", "delete"),
    },
    "api.views.issue.IssueLinkListCreateAPIEndpoint": {"get": "work_item.view", "post": "work_item.link"},
    "api.views.issue.IssueListCreateAPIEndpoint": {"get": "work_item.view", "post": "work_item.create"},
    "api.views.issue.IssueRelationListCreateAPIEndpoint": {"get": "work_item.view", "post": "work_item.link"},
    "api.views.issue.IssueSearchEndpoint": {"get": at("work_item.view", ACCOUNT)},
    "api.views.issue.LabelDetailAPIEndpoint": {
        "get": "label.view",
        **_same("label.manage", "patch", "delete"),
    },
    "api.views.issue.LabelListCreateAPIEndpoint": {"get": "label.view", "post": "label.manage"},
    "api.views.issue.WorkspaceIssueAPIEndpoint": {"get": at("work_item.view", "w:AMG")},
    # Members
    "api.views.member.ProjectMemberDetailAPIEndpoint": {
        "get": "project_member.view",
        "patch": "project_member.update",
        "delete": "project_member.remove",
    },
    "api.views.member.ProjectMemberListCreateAPIEndpoint": {
        "get": "project_member.view",
        "post": "project_member.add",
    },
    "api.views.member.ProjectMemberLiteAPIEndpoint": {"get": "project_member.view"},
    "api.views.member.WorkspaceMemberAPIEndpoint": {"get": at("workspace_member.view", "w:AM")},
    "api.views.member.WorkspaceMemberLiteAPIEndpoint": {"get": at("workspace_member.view", "w:AM")},
    # Modules
    "api.views.module.ModuleArchiveUnarchiveAPIEndpoint": {
        "get": "module.view",
        **_same("module.update", "post", "delete"),
    },
    "api.views.module.ModuleDetailAPIEndpoint": {
        "get": "module.view",
        "patch": "module.update",
        "delete": at("module.delete", "p:AM"),
    },
    "api.views.module.ModuleIssueDetailAPIEndpoint": {"delete": "module.manage_work_items"},
    "api.views.module.ModuleIssueListCreateAPIEndpoint": {"get": "module.view", "post": "module.manage_work_items"},
    "api.views.module.ModuleListCreateAPIEndpoint": {"get": "module.view", "post": "module.create"},
    "api.views.module.ModuleListLiteAPIEndpoint": {"get": "module.view"},
    # Pages
    "api.views.page.PageAPIViewSet": {
        **_same("page.view", "list", "retrieve"),
        "create": "page.create",
        "partial_update": "page.update",
        "lock": "page.lock",
        "unlock": at("page.lock", "p:A"),
        "archive": "page.archive",
        "unarchive": at("page.archive", "p:A"),
        "destroy": "page.delete",
    },
    # Priorities, properties and state groups
    "api.views.priority.PriorityDetailAPIEndpoint": {
        "get": "priority.view",
        **_same("priority.manage", "patch", "delete"),
    },
    "api.views.priority.PriorityListCreateAPIEndpoint": {"get": "priority.view", "post": "priority.manage"},
    "api.views.property.PropertyDetailAPIEndpoint": {
        "get": "property.view",
        **_same("property.manage", "patch", "delete"),
    },
    "api.views.property.PropertyListCreateAPIEndpoint": {"get": "property.view", "post": "property.manage"},
    "api.views.property.PropertyOptionDetailAPIEndpoint": {
        "get": "property.view",
        **_same("property.manage", "patch", "delete"),
    },
    "api.views.property.PropertyOptionListCreateAPIEndpoint": {"get": "property.view", "post": "property.manage"},
    "api.views.property.WorkItemPropertyValueAPIEndpoint": {
        "get": "work_item.view",
        **_same(at("work_item.update", "p:AM"), "put", "delete"),
    },
    "api.views.property.WorkItemPropertyValuesAPIEndpoint": {"get": "work_item.view"},
    # Projects
    "api.views.project.ProjectArchiveUnarchiveAPIEndpoint": _same("project.archive", "post", "delete"),
    "api.views.project.ProjectDetailAPIEndpoint": {
        "get": "project.view",
        "patch": "project.update",
        "delete": "project.delete",
    },
    "api.views.project.ProjectListCreateAPIEndpoint": {"get": "project.view", "post": "project.create"},
    "api.views.project.ProjectListLiteAPIEndpoint": {"get": "project.view"},
    "api.views.project.ProjectSummaryAPIEndpoint": {"get": "project.view_summary"},
    # States
    "api.views.state.StateDetailAPIEndpoint": {"get": "state.view", **_same("state.manage", "patch", "delete")},
    "api.views.state.StateGroupDetailAPIEndpoint": {
        "get": "state_group.view",
        **_same("state_group.manage", "patch", "delete"),
    },
    "api.views.state.StateGroupListCreateAPIEndpoint": {"get": "state_group.view", "post": "state_group.manage"},
    "api.views.state.StateListCreateAPIEndpoint": {"get": "state.view", "post": "state.manage"},
    # Stickies
    "api.views.sticky.StickyViewSet": {
        **_same("sticky.view", "list", "retrieve"),
        "create": "sticky.create",
        **_same(at("sticky.update", "w:AMG"), "update", "partial_update"),
        "destroy": at("sticky.delete", "w:AMG"),
    },
    "api.views.user.UserEndpoint": ACCOUNT,
    # Work item reads and bulk writes
    "api.views.work_brief.WorkItemBriefAPIEndpoint": {"get": "work_item.view"},
    "api.views.work_item_bulk.WorkItemBulkAPIEndpoint": {"post": at("work_item.update", "p:AM")},
    "api.views.work_item_changes.ProjectWorkItemChangesAPIEndpoint": {"get": "work_item.view"},
    "api.views.work_item_changes.WorkspaceWorkItemChangesAPIEndpoint": {"get": at("work_item.view", "w:AMG")},
    "api.views.work_item_query.ArchivedWorkItemListAPIEndpoint": {"get": "work_item.view"},
    "api.views.work_item_query.WorkItemCountAPIEndpoint": {"get": at("work_item.view", "w:AMG")},
    "api.views.work_item_query.WorkspaceWorkItemListAPIEndpoint": {"get": at("work_item.view", "w:AMG")},
    "rest_framework.routers.APIRootView": ACCOUNT,
    "mcp.views.MCPEndpoint": ACCOUNT,
}

# God mode, /api/instances/
_INSTANCE = {
    "license.api.views.admin.InstanceAdminEndpoint": {
        "get": "instance.view",
        **_same("instance.manage_admins", "post", "delete"),
    },
    "license.api.views.admin.InstanceAdminSignInEndpoint": PUBLIC,
    # A plain Django view: its permission_classes are never run
    "license.api.views.admin.InstanceAdminSignOutEndpoint": PUBLIC,
    "license.api.views.admin.InstanceAdminSignUpEndpoint": PUBLIC,
    "license.api.views.admin.InstanceAdminUserMeEndpoint": {"get": "instance.view"},
    "license.api.views.admin.InstanceAdminUserSessionEndpoint": PUBLIC,
    "license.api.views.audit.InstanceAuditEventEndpoint": {"get": "instance.view_audit_log"},
    "license.api.views.bot.InstanceBotEndpoint": _same("instance.manage_bots", "get", "patch"),
    "license.api.views.configuration.DisableEmailFeatureEndpoint": {"delete": "instance.configure"},
    "license.api.views.configuration.EmailCredentialCheckEndpoint": {"post": "instance.configure"},
    "license.api.views.configuration.InstanceConfigurationEndpoint": _same("instance.configure", "get", "patch"),
    "license.api.views.instance.InstanceEndpoint": {"get": PUBLIC, "patch": "instance.configure"},
    "license.api.views.instance.SignUpScreenVisitedEndpoint": PUBLIC,
    "license.api.views.mail.InstanceEmailDeliveryEndpoint": {"get": "instance.view_audit_log"},
    "license.api.views.membership.InstanceUserProjectEndpoint": _same(
        "instance.manage_users", "post", "patch", "delete"
    ),
    "license.api.views.membership.InstanceUserWorkspaceEndpoint": _same(
        "instance.manage_users", "post", "patch", "delete"
    ),
    "license.api.views.user.InstanceUserDetailEndpoint": {"get": "instance.manage_users"},
    "license.api.views.user.InstanceUserEndpoint": _same("instance.manage_users", "get", "post"),
    "license.api.views.user_actions.InstanceUserDeactivateEndpoint": {"post": "instance.manage_users"},
    "license.api.views.user_actions.InstanceUserPasswordResetEndpoint": {"post": "instance.manage_users"},
    "license.api.views.user_actions.InstanceUserProfileEndpoint": {"patch": "instance.manage_users"},
    "license.api.views.user_actions.InstanceUserReactivateEndpoint": {"post": "instance.manage_users"},
    "license.api.views.user_actions.InstanceUserSignOutEndpoint": {"post": "instance.manage_users"},
    "license.api.views.workspace.InstanceWorkSpaceAvailabilityCheckEndpoint": {"get": "instance.manage_workspaces"},
    "license.api.views.workspace.InstanceWorkSpaceEndpoint": _same("instance.manage_workspaces", "get", "post"),
}

# Public boards, /api/public/: the board's own settings decide, no role does
_SPACE = {
    "space.views.asset.AssetRestoreEndpoint": ACCOUNT,
    "space.views.asset.EntityAssetEndpoint": {
        "get": PUBLIC,
        **_same(ACCOUNT, "post", "patch", "delete"),
    },
    "space.views.asset.EntityBulkAssetEndpoint": ACCOUNT,
    "space.views.cycle.ProjectCyclesEndpoint": PUBLIC,
    "space.views.intake.IntakeIssuePublicViewSet": ACCOUNT,
    "space.views.issue.CommentReactionPublicViewSet": ACCOUNT,
    "space.views.issue.IssueCommentPublicViewSet": {
        **_same(PUBLIC, "list", "retrieve"),
        **_same(ACCOUNT, "create", "partial_update", "destroy"),
    },
    "space.views.issue.IssueReactionPublicViewSet": ACCOUNT,
    "space.views.issue.IssueRetrievePublicEndpoint": PUBLIC,
    "space.views.issue.IssueVotePublicViewSet": ACCOUNT,
    "space.views.issue.ProjectIssuesPublicEndpoint": PUBLIC,
    "space.views.label.ProjectLabelsEndpoint": PUBLIC,
    "space.views.meta.ProjectMetaDataEndpoint": PUBLIC,
    "space.views.module.ProjectModulesEndpoint": PUBLIC,
    "space.views.project.ProjectDeployBoardPublicSettingsEndpoint": PUBLIC,
    "space.views.project.ProjectMembersEndpoint": PUBLIC,
    "space.views.project.WorkspaceProjectAnchorEndpoint": PUBLIC,
    "space.views.project.WorkspaceProjectDeployBoardEndpoint": PUBLIC,
    "space.views.state.ProjectStatesEndpoint": PUBLIC,
}


# Sign-in, sign-up and passwords, /auth/
def _auth(marker, *views):
    return {f"authentication.views.{view}": marker for view in views}


_AUTH = {
    **_auth(
        PUBLIC,
        *(
            f"{surface}.{view}{suffix}Endpoint"
            for surface, suffix in (("app", ""), ("space", "Space"))
            for view in (
                "check.EmailCheck",
                "email.SignInAuth",
                "email.SignUpAuth",
                "gitea.GiteaCallback",
                "gitea.GiteaOauthInitiate",
                "github.GitHubCallback",
                "github.GitHubOauthInitiate",
                "gitlab.GitLabCallback",
                "gitlab.GitLabOauthInitiate",
                "google.GoogleCallback",
                "google.GoogleOauthInitiate",
                "magic.MagicGenerate",
                "magic.MagicSignIn",
                "magic.MagicSignUp",
                "password_management.ForgotPassword",
                "password_management.ResetPassword",
                "signout.SignOutAuth",
            )
        ),
        "common.CSRFTokenEndpoint",
    ),
    **_auth(ACCOUNT, "common.ChangePasswordEndpoint", "common.SetUserPasswordEndpoint"),
}


ENDPOINTS = {**_APP, **_API, **_INSTANCE, **_SPACE, **_AUTH}
