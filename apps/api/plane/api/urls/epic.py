# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.api.views.epic import (
    EpicUpdatesAPIEndpoint,
    EpicWaveDetailAPIEndpoint,
    EpicWavesAPIEndpoint,
    ProjectEpicConvertAPIEndpoint,
    ProjectEpicDetailAPIEndpoint,
    ProjectEpicsAPIEndpoint,
    WorkspaceEpicsAPIEndpoint,
)

# Epics (E11), their waves and status updates, as the app has them
urlpatterns = [
    path(
        "workspaces/<str:slug>/epics/",
        WorkspaceEpicsAPIEndpoint.as_view(http_method_names=["get"]),
        name="api-workspace-epics",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/epics/",
        ProjectEpicsAPIEndpoint.as_view(http_method_names=["get", "post"]),
        name="api-project-epics",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/epics/convert/",
        ProjectEpicConvertAPIEndpoint.as_view(http_method_names=["post"]),
        name="api-project-epic-convert",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/epics/<uuid:epic_id>/",
        ProjectEpicDetailAPIEndpoint.as_view(http_method_names=["get", "patch"]),
        name="api-project-epic-detail",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/epics/<uuid:epic_id>/updates/",
        EpicUpdatesAPIEndpoint.as_view(http_method_names=["get", "post"]),
        name="api-project-epic-updates",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/epic-waves/",
        EpicWavesAPIEndpoint.as_view(http_method_names=["get", "post"]),
        name="api-project-epic-waves",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/epic-waves/<uuid:wave_id>/",
        EpicWaveDetailAPIEndpoint.as_view(http_method_names=["patch", "delete"]),
        name="api-project-epic-wave-detail",
    ),
]
