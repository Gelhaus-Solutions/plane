# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Markdown input (E31): ``description_markdown`` and ``comment_markdown`` on the public API.

The Markdown becomes HTML in ``request.data`` before anything else reads it, so the HTML rules (sanitizing, escaped
markup refused) and the activity, webhook and MCP paths see the field they always have. Raw HTML inside the Markdown
is kept as text, and a link to javascript: is dropped by the parser.
"""

from functools import wraps

from markdown_it import MarkdownIt
from rest_framework import status
from rest_framework.response import Response

FIELDS = (
    ("description_markdown", "description_html"),
    ("comment_markdown", "comment_html"),
)

_parser = MarkdownIt("commonmark", {"html": False, "linkify": False}).enable(["table", "strikethrough"])


def to_html(text):
    return _parser.render(text).strip()


def _blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def normalize(request):
    """Turn the Markdown fields of the request into their HTML fields; the 400 Response when one is wrong."""
    data = request.data
    if not hasattr(data, "get"):
        return None
    for source, target in FIELDS:
        if source not in data:
            continue
        value = data.get(source)
        if not isinstance(value, str):
            return _refusal(source, f"{source} is text in Markdown")
        if not _blank(data.get(target)):
            return _refusal(source, f"Send {source} or {target}, not both")
        converted = to_html(value)
        mutable = getattr(data, "_mutable", None)
        if mutable is False:
            data._mutable = True
        try:
            data[target] = converted
            del data[source]
        finally:
            if mutable is False:
                data._mutable = False
    return None


def _refusal(field, message):
    return Response({field: message}, status=status.HTTP_400_BAD_REQUEST)


def markdown_input(view):
    """Wrap a write method of a view (``self, request, ...``) so Markdown fields arrive as HTML."""

    @wraps(view)
    def wrapper(self, request, *args, **kwargs):
        refused = normalize(request)
        return refused if refused is not None else view(self, request, *args, **kwargs)

    return wrapper
