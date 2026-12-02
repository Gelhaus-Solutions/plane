# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.api.views.page import PageAPIViewSet

PAGES = "workspaces/<str:slug>/projects/<uuid:project_id>/pages/"

urlpatterns = [
    path(PAGES, PageAPIViewSet.as_view({"get": "list", "post": "create"}), name="api-pages"),
    path(
        PAGES + "<uuid:page_id>/",
        PageAPIViewSet.as_view({"get": "retrieve", "patch": "partial_update", "delete": "destroy"}),
        name="api-page",
    ),
    path(
        PAGES + "<uuid:page_id>/archive/",
        PageAPIViewSet.as_view({"post": "archive", "delete": "unarchive"}),
        name="api-page-archive",
    ),
    path(
        PAGES + "<uuid:page_id>/lock/",
        PageAPIViewSet.as_view({"post": "lock", "delete": "unlock"}),
        name="api-page-lock",
    ),
]
