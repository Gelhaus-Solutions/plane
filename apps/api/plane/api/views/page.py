# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Project pages on the public API: the app's endpoints behind an API key, so agents and scripts read and start
pages with the same rules.

A page's content is its editor's document. The API takes content only when a page is made, as description_html,
which the live server turns into the document when the page is first opened; a change to the content of an existing
page would be lost under the document, so it is refused.
"""

from rest_framework import status
from rest_framework.response import Response

from plane.app.views.page.base import PageViewSet

from .dashboard import PublicAPI

DOCUMENT_FIELDS = ("description_binary", "description_json")
CONTENT_FIELDS = ("description_html", *DOCUMENT_FIELDS)


class PageAPIViewSet(PublicAPI, PageViewSet):
    def create(self, request, slug, project_id):
        if any(field in request.data for field in DOCUMENT_FIELDS):
            return Response({"error": "Send a page's content as description_html"}, status=status.HTTP_400_BAD_REQUEST)
        return super().create(request, slug, project_id)

    def partial_update(self, request, slug, project_id, page_id):
        if any(field in request.data for field in CONTENT_FIELDS):
            return Response(
                {"error": "A page's content is edited in its editor; the API sets it only when the page is made"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().partial_update(request, slug, project_id, page_id)
