# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Project pages: list, read, start, rename, archive, lock and delete."""

from plane.mcp.tools import Tool, ToolError, api, keep, optional, text

PAGE_FIELDS = ("name", "access", "color")


def _pages(ctx, args, suffix=""):
    return f"workspaces/{ctx.slug}/projects/{args['project_id']}/pages/{suffix}"


def _page(ctx, args, suffix=""):
    return _pages(ctx, args, f"{args['page_id']}/{suffix}")


def _body(args):
    return keep(args, PAGE_FIELDS)


def create(ctx, args):
    body = {**_body(args), "description_html": args.get("description_html") or "<p></p>"}
    return api(ctx, "POST", _pages(ctx, args), body=body)


def update(ctx, args):
    if args.get("description_html"):
        raise ToolError("A page's content is edited in its editor; update changes name, access and color")
    body, locked, archive = _body(args), args.get("is_locked"), args.get("archive")
    if not body and locked is None and archive is None:
        raise ToolError("Nothing to change: pass name, access, color, is_locked or archive")
    # unlock before the change and lock after it, so one call can do both
    if locked is False:
        api(ctx, "DELETE", _page(ctx, args, "lock/"))
    if body:
        api(ctx, "PATCH", _page(ctx, args), body=body)
    if locked:
        api(ctx, "POST", _page(ctx, args, "lock/"))
    if archive is not None:
        api(ctx, "POST" if archive else "DELETE", _page(ctx, args, "archive/"))
    return api(ctx, "GET", _page(ctx, args), {"track_visit": "false"})


def delete(ctx, args):
    api(ctx, "DELETE", _page(ctx, args))
    return {"deleted": args["page_id"]}


Tool(
    "page",
    """Pages (documents) of a project.

Actions:
  list (project_id) -- the project's top-level pages you may read;
  retrieve (project_id, page_id) -- with its content as description_html;
  create (project_id, name; optional description_html, access, color) -- the content can be set only here;
  update (project_id, page_id; optional name, access, color, is_locked, archive) -- archive false restores;
  delete (project_id, page_id) -- only an archived page, by its owner or a project admin.

access is 0 (public in the project) or 1 (private, its owner only); only the owner changes it. A locked page cannot be
changed.""",
    {
        "project_id": text(),
        "page_id": text(),
        "name": text(),
        "description_html": text(),
        "access": optional("integer"),
        "color": text(),
        "is_locked": optional("boolean"),
        "archive": optional("boolean"),
    },
    {
        "list": (("project_id",), lambda ctx, a: api(ctx, "GET", _pages(ctx, a))),
        "retrieve": (
            ("project_id", "page_id"),
            lambda ctx, a: api(ctx, "GET", _page(ctx, a), {"track_visit": "false"}),
        ),
        "create": (("project_id", "name"), create),
        "update": (("project_id", "page_id"), update),
        "delete": (("project_id", "page_id"), delete),
    },
)
