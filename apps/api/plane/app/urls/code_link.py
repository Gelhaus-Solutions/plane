# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.app.views.code_link import (
    CodeLinkDriftEndpoint,
    GithubAppEndpoint,
    GithubAppInstallationEndpoint,
    GithubAppRepositoryEndpoint,
    GithubWebhookEndpoint,
    IssueCodeLinkEndpoint,
)

# The code link (E33)
urlpatterns = [
    path("github/webhook/", GithubWebhookEndpoint.as_view(), name="github-webhook"),
    path("workspaces/<str:slug>/github-app/", GithubAppEndpoint.as_view(), name="github-app"),
    path(
        "workspaces/<str:slug>/github-app/installations/<uuid:pk>/",
        GithubAppInstallationEndpoint.as_view(),
        name="github-app-installation",
    ),
    path(
        "workspaces/<str:slug>/github-app/repositories/",
        GithubAppRepositoryEndpoint.as_view(),
        name="github-app-repositories",
    ),
    path("workspaces/<str:slug>/github-app/drift/", CodeLinkDriftEndpoint.as_view(), name="code-link-drift"),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/issues/<uuid:issue_id>/code-links/",
        IssueCodeLinkEndpoint.as_view(),
        name="issue-code-links",
    ),
]
