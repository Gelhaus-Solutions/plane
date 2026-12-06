# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.api.views import RelationTypeDetailAPIEndpoint, RelationTypeListCreateAPIEndpoint

urlpatterns = [
    path(
        "workspaces/<str:slug>/relation-types/",
        RelationTypeListCreateAPIEndpoint.as_view(http_method_names=["get", "post"]),
        name="relation-types",
    ),
    path(
        "workspaces/<str:slug>/relation-types/<uuid:pk>/",
        RelationTypeDetailAPIEndpoint.as_view(http_method_names=["get", "patch", "delete"]),
        name="relation-type",
    ),
]
