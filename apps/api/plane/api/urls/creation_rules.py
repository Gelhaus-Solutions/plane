# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.api.views import CreationRulesAPIEndpoint, CreationRulesListAPIEndpoint

urlpatterns = [
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/work-item-types/",
        CreationRulesListAPIEndpoint.as_view(http_method_names=["get"]),
        name="work-item-types",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/work-item-types/<uuid:type_id>/creation-rules/",
        CreationRulesAPIEndpoint.as_view(http_method_names=["get", "put"]),
        name="creation-rules",
    ),
]
