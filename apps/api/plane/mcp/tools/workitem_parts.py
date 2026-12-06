# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""What hangs off a work item: comments, relations, links, activity and attachments."""

import re
import uuid

from plane.mcp.dispatch import call
from plane.utils.markdown_input import to_html
from plane.mcp.tools import (
    Tool,
    ToolError,
    api,
    batch,
    create_once,
    integer,
    keep,
    optional,
    paging,
    resolve_work_items,
    string_list,
    text,
)


def _item(ctx, args, suffix=""):
    return f"workspaces/{ctx.slug}/projects/{args['project_id']}/work-items/{args['workitem_id']}/{suffix}"


def _delete(ctx, path, ident):
    api(ctx, "DELETE", path)
    return {"deleted": ident}


# ------------------------------------------------------------------ comments

# Agents write @[<user id>]; Plane stores the editor's mention chip, which is what notifies the user
MENTION = re.compile(r"@\[([0-9a-fA-F-]{36})\]")
MENTION_TAG = re.compile(r"<mention-component\b([^>]*?)/?>(?:\s*</mention-component>)?", re.IGNORECASE)
ATTRIBUTE = re.compile(r'([\w-]+)\s*=\s*"([^"]*)"')
COMMENT_FIELDS = ("comment_html", "access", "external_source", "external_id")


def _mentions_in(ctx, args, value):
    mentioned = list(dict.fromkeys(found.lower() for found in MENTION.findall(value)))
    if mentioned:
        members = api(ctx, "GET", f"workspaces/{ctx.slug}/projects/{args['project_id']}/members/")
        known = {str(member["id"]).lower() for member in members}
        strangers = [ident for ident in mentioned if ident not in known]
        if strangers:
            raise ToolError(
                f"Not a member of this project: {', '.join(strangers)}. `member list_project` resolves a name to an id"
            )
    return MENTION.sub(
        lambda found: (
            f'<mention-component id="{uuid.uuid4()}" entity_identifier="{found.group(1).lower()}" '
            'entity_name="user_mention"></mention-component>'
        ),
        value,
    )


def _mentions_out(value):
    def swap(found):
        attributes = dict(ATTRIBUTE.findall(found.group(1)))
        if attributes.get("entity_name") == "user_mention" and attributes.get("entity_identifier"):
            return f"@[{attributes['entity_identifier']}]"
        return found.group(0)

    return MENTION_TAG.sub(swap, value)


def _readable(data):
    rows = data.get("results") if isinstance(data, dict) and "results" in data else [data]
    for row in rows or []:
        if isinstance(row, dict) and isinstance(row.get("comment_html"), str):
            row["comment_html"] = _mentions_out(row["comment_html"])
    return data


def _comment_body(ctx, args):
    body = keep(args, COMMENT_FIELDS)
    if "comment_markdown" in args and args["comment_markdown"] is not None:
        if body.get("comment_html"):
            raise ToolError("Send comment_markdown or comment_html, not both")
        body["comment_html"] = to_html(args["comment_markdown"])
    if "comment_html" in body:
        body["comment_html"] = _mentions_in(ctx, args, body["comment_html"])
    return body


def comment_create(ctx, args):
    if not args.get("comment_html") and not args.get("comment_markdown"):
        raise ToolError("comment_html or comment_markdown is required")
    body = _comment_body(ctx, args)
    return create_once(ctx, _item(ctx, args, "comments/"), body, _readable, args.get("idempotency_key"))


def comment_update(ctx, args):
    body = _comment_body(ctx, args)
    if not body:
        raise ToolError(
            "Nothing to change: pass comment_html, comment_markdown, access, external_source or external_id"
        )
    return _readable(api(ctx, "PATCH", _item(ctx, args, f"comments/{args['comment_id']}/"), body=body))


Tool(
    "workitem_comment",
    """Comments on a work item.

Actions:
  list (project_id, workitem_id; optional cursor, per_page);
  retrieve (project_id, workitem_id, comment_id);
  create (project_id, workitem_id, comment_html or comment_markdown; optional access, external_source, external_id,
      idempotency_key);
  update (project_id, workitem_id, comment_id; optional comment_html, access, external_source, external_id);
  delete (project_id, workitem_id, comment_id);
  batch_create (items: up to 100 objects with create's fields) -- the call's other arguments apply to every item.

The work item can be named by its key instead: workitem_id "ENG-42", and project_id is then not needed. A create
whose external_source and external_id already exist, or whose idempotency_key already made a comment, returns that
comment, marked "existing": true.

comment_html is HTML, e.g. '<p>Looks good.</p>'; comment_markdown is Markdown instead, turned into HTML for you.
access is INTERNAL or EXTERNAL.
To mention someone, write @[<user uuid>] inline, as in '<p>@[<user uuid>] can you review?</p>': the chip and the
notification are generated for you. A bare @name is ordinary text that notifies nobody. The id must belong to a member
of the work item's project; `member list_project` resolves a name to one. Mentions read back in the same form.""",
    {
        "access": text(),
        "comment_html": text(),
        "comment_id": text(),
        "comment_markdown": text(),
        "cursor": text(),
        "external_id": text(),
        "external_source": text(),
        "idempotency_key": text(),
        "items": {"anyOf": [{"items": {"type": "object"}, "type": "array"}, {"type": "null"}], "default": None},
        "per_page": integer(),
        "project_id": text(),
        "workitem_id": text(),
    },
    {
        "list": (
            ("project_id", "workitem_id"),
            lambda ctx, a: _readable(api(ctx, "GET", _item(ctx, a, "comments/"), paging(a))),
        ),
        "retrieve": (
            ("project_id", "workitem_id", "comment_id"),
            lambda ctx, a: _readable(api(ctx, "GET", _item(ctx, a, f"comments/{a['comment_id']}/"))),
        ),
        "create": (("project_id", "workitem_id"), comment_create),
        "update": (("project_id", "workitem_id", "comment_id"), comment_update),
        "delete": (
            ("project_id", "workitem_id", "comment_id"),
            lambda ctx, a: _delete(ctx, _item(ctx, a, f"comments/{a['comment_id']}/"), a["comment_id"]),
        ),
        "batch_create": (("items",), batch("workitem_comment", "create", "comment")),
    },
)


# ----------------------------------------------------------------- relations

RELATION_TYPES = (
    "blocking",
    "blocked_by",
    "duplicate",
    "relates_to",
    "start_before",
    "start_after",
    "finish_before",
    "finish_after",
    "discovered_from",
    "discovered",
)


def relation_create(ctx, args):
    if args.get("relation_definition_id") or args.get("relation_definition_label"):
        raise ToolError("Custom relation definitions are not available on this Plane yet: pass relation_type")
    if args.get("relation_type") not in RELATION_TYPES:
        raise ToolError(f"relation_type must be one of: {', '.join(RELATION_TYPES)}")
    body = {"relation_type": args["relation_type"], "issues": resolve_work_items(ctx, args["workitem_ids"])}
    return api(ctx, "POST", _item(ctx, args, "relations/"), body=body)


Tool(
    "workitem_relation",
    """Relations between work items.

Actions:
  list (project_id, workitem_id) -- the related work items grouped by relation type, each with its project_id;
  create (project_id, workitem_id, workitem_ids, relation_type);
  delete -- not available on this Plane yet;
  list_definitions, create_definition, update_definition, delete_definition -- not available on this Plane yet
      (custom relation definitions do not exist here).

relation_type is blocking, blocked_by, duplicate, relates_to, start_before, start_after, finish_before,
finish_after, discovered_from or discovered, read from workitem_id: relation_type=blocked_by means workitem_id is
blocked by each of workitem_ids; discovered_from means workitem_id was found while working on each of workitem_ids.
workitem_ids takes keys (ENG-42) or ids.
Related work items may be in other projects of the workspace.""",
    {
        "color": text(),
        "definition_id": text(),
        "inward": text(),
        "is_active": optional("boolean"),
        "is_default": optional("boolean"),
        "is_dependency": {"default": False, "type": "boolean"},
        "name": text(),
        "outward": text(),
        "project_id": text(),
        "related_workitem_id": text(),
        "relation_definition_id": text(),
        "relation_definition_label": text(),
        "relation_type": text(),
        "workitem_id": text(),
        "workitem_ids": string_list(),
    },
    {
        "list": (("project_id", "workitem_id"), lambda ctx, a: api(ctx, "GET", _item(ctx, a, "relations/"))),
        "create": (("project_id", "workitem_id", "workitem_ids"), relation_create),
        "delete": (("project_id", "workitem_id", "related_workitem_id"), None),
        "list_definitions": ((), None),
        "create_definition": (("name",), None),
        "update_definition": (("definition_id",), None),
        "delete_definition": (("definition_id",), None),
    },
)


# --------------------------------------------------------------------- links


def link_update(ctx, args):
    body = keep(args, ("url", "title"))
    if not body:
        raise ToolError("Nothing to change: pass url or title")
    return api(ctx, "PATCH", _item(ctx, args, f"links/{args['link_id']}/"), body=body)


Tool(
    "workitem_link",
    """External links attached to a work item.

Actions:
  list (project_id, workitem_id; optional cursor, per_page);
  retrieve (project_id, workitem_id, link_id);
  create (project_id, workitem_id, url; optional title, idempotency_key);
  update (project_id, workitem_id, link_id; optional url, title) -- pass at least one of url or title; only the fields
      you pass are changed;
  delete (project_id, workitem_id, link_id).

url must be http:// or https://. title is the text Plane shows in place of the URL, e.g. title='Design spec' for a
long Figma link; without one the URL itself is shown. A create sent again with the same idempotency_key returns the
first link, marked "existing": true.""",
    {
        "cursor": text(),
        "idempotency_key": text(),
        "link_id": text(),
        "per_page": integer(),
        "project_id": text(),
        "title": text(),
        "url": text(),
        "workitem_id": text(),
    },
    {
        "list": (("project_id", "workitem_id"), lambda ctx, a: api(ctx, "GET", _item(ctx, a, "links/"), paging(a))),
        "retrieve": (
            ("project_id", "workitem_id", "link_id"),
            lambda ctx, a: api(ctx, "GET", _item(ctx, a, f"links/{a['link_id']}/")),
        ),
        "create": (
            ("project_id", "workitem_id", "url"),
            lambda ctx, a: api(
                ctx,
                "POST",
                _item(ctx, a, "links/"),
                body=keep(a, ("url", "title")),
                idempotency_key=a.get("idempotency_key"),
            ),
        ),
        "update": (("project_id", "workitem_id", "link_id"), link_update),
        "delete": (
            ("project_id", "workitem_id", "link_id"),
            lambda ctx, a: _delete(ctx, _item(ctx, a, f"links/{a['link_id']}/"), a["link_id"]),
        ),
    },
)


# ------------------------------------------------------------------ activity

Tool(
    "workitem_activity",
    """Change history for a work item.

Actions:
  list (project_id, workitem_id; optional cursor, per_page);
  retrieve (project_id, workitem_id, activity_id).""",
    {
        "activity_id": text(),
        "cursor": text(),
        "per_page": integer(),
        "project_id": text(),
        "workitem_id": text(),
    },
    {
        "list": (
            ("project_id", "workitem_id"),
            lambda ctx, a: api(ctx, "GET", _item(ctx, a, "activities/"), paging(a)),
        ),
        "retrieve": (
            ("project_id", "workitem_id", "activity_id"),
            lambda ctx, a: api(ctx, "GET", _item(ctx, a, f"activities/{a['activity_id']}/")),
        ),
    },
)


# --------------------------------------------------------------- attachments


def download_url(ctx, args):
    """The detail endpoint answers with a redirect to a short-lived presigned URL; hand that URL over."""
    result = call(ctx, "GET", _item(ctx, args, f"attachments/{args['attachment_id']}/"))
    if 300 <= result.status < 400 and result.location:
        return {"attachment_id": args["attachment_id"], "url": result.location}
    raise ToolError(f"Plane answered {result.status}: {result.data if result.data is not None else ''}")


Tool(
    "workitem_attachment",
    """Files attached to a work item.

Actions:
  list (project_id, workitem_id);
  download_url (project_id, workitem_id, attachment_id) -- a short-lived link that downloads the file;
  delete (project_id, workitem_id, attachment_id);
  read, upload_from_url -- not available on this Plane yet.

Get attachment_id from the list action.""",
    {
        "attachment_id": text(),
        "name": text(),
        "project_id": text(),
        "url": text(),
        "workitem_id": text(),
    },
    {
        "list": (("project_id", "workitem_id"), lambda ctx, a: api(ctx, "GET", _item(ctx, a, "attachments/"))),
        "read": (("project_id", "workitem_id", "attachment_id"), None),
        "download_url": (("project_id", "workitem_id", "attachment_id"), download_url),
        "upload_from_url": (("project_id", "workitem_id", "url"), None),
        "delete": (
            ("project_id", "workitem_id", "attachment_id"),
            lambda ctx, a: _delete(ctx, _item(ctx, a, f"attachments/{a['attachment_id']}/"), a["attachment_id"]),
        ),
    },
)


# --------------------------------------------------------------------- brief


def brief(ctx, args):
    return api(ctx, "GET", _item(ctx, args, "brief/"), keep(args, ("detail",)))


Tool(
    "workitem_brief",
    """One work item with what you need to start on it, in one call: state, people, labels, description, parent,
relations, sub-items, the latest comments, links, and where agents stand (claim and plan, agents on it, open questions,
recent agent activity).

detail is concise (the default: five comments, long texts cut, sub-items counted) or detailed.
workitem_id takes a key such as ENG-42.""",
    {
        "project_id": text(),
        "workitem_id": text(),
        "detail": {"default": "concise", "enum": ["concise", "detailed"], "type": "string"},
    },
    {"read": (("project_id", "workitem_id"), brief)},
    action_param=False,
)
