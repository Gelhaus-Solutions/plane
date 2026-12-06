# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""What hangs off a work item: comments, relations, links, activity and attachments."""

import re
import uuid

from plane.mcp.dispatch import call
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
    if "comment_html" in body:
        body["comment_html"] = _mentions_in(ctx, args, body["comment_html"])
    return body


def comment_update(ctx, args):
    body = _comment_body(ctx, args)
    if not body:
        raise ToolError("Nothing to change: pass comment_html, access, external_source or external_id")
    return _readable(api(ctx, "PATCH", _item(ctx, args, f"comments/{args['comment_id']}/"), body=body))


Tool(
    "workitem_comment",
    """Comments on a work item.

Actions:
  list (project_id, workitem_id; optional cursor, per_page);
  retrieve (project_id, workitem_id, comment_id);
  create (project_id, workitem_id, comment_html; optional access, external_source, external_id);
  update (project_id, workitem_id, comment_id; optional comment_html, access, external_source, external_id);
  delete (project_id, workitem_id, comment_id);
  batch_create (items: up to 100 objects with create's fields) -- the call's other arguments apply to every item.

The work item can be named by its key instead: workitem_id "ENG-42", and project_id is then not needed. A create
whose external_source and external_id already exist returns that comment, marked "existing": true.

comment_html is HTML, e.g. '<p>Looks good.</p>'. access is INTERNAL or EXTERNAL.
To mention someone, write @[<user uuid>] inline, as in '<p>@[<user uuid>] can you review?</p>': the chip and the
notification are generated for you. A bare @name is ordinary text that notifies nobody. The id must belong to a member
of the work item's project; `member list_project` resolves a name to one. Mentions read back in the same form.""",
    {
        "access": text(),
        "comment_html": text(),
        "comment_id": text(),
        "cursor": text(),
        "external_id": text(),
        "external_source": text(),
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
        "create": (
            ("project_id", "workitem_id", "comment_html"),
            lambda ctx, a: create_once(ctx, _item(ctx, a, "comments/"), _comment_body(ctx, a), _readable),
        ),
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
)


def _definitions(ctx, suffix=""):
    return f"workspaces/{ctx.slug}/relation-types/{suffix}"


def _definition_body(args):
    body = keep(args, ("name", "color"))
    if args.get("inward"):
        body["inverse_name"] = args["inward"]
    return body


def _named_relation(ctx, args):
    """The relation name for a definition id, or a definition named by its label (either direction)."""
    wanted = args.get("relation_definition_id")
    label = (args.get("relation_definition_label") or "").strip().lower()
    for row in api(ctx, "GET", _definitions(ctx)):
        if wanted and row["id"] == wanted:
            return row["key"]
        if label and label in (row["name"].lower(), row["key"]):
            return row["key"]
        if label and label in (row["inverse_name"].lower(), row["inverse_key"]):
            return row["inverse_key"]
    raise ToolError("No relation definition matches: `workitem_relation list_definitions` lists them")


def relation_create(ctx, args):
    relation = args.get("relation_type")
    if args.get("relation_definition_id") or args.get("relation_definition_label"):
        relation = _named_relation(ctx, args)
    if not relation:
        raise ToolError(
            f"relation_type must be one of: {', '.join(RELATION_TYPES)}, or the key of a custom relation definition"
        )
    body = {"relation_type": relation, "issues": resolve_work_items(ctx, args["workitem_ids"])}
    return api(ctx, "POST", _item(ctx, args, "relations/"), body=body)


Tool(
    "workitem_relation",
    """Relations between work items.

Actions:
  list (project_id, workitem_id) -- the related work items grouped by relation type, each with its project_id;
  create (project_id, workitem_id, workitem_ids, relation_type);
  delete -- not available on this Plane yet;
  list_definitions -- the relation types of the workspace: the built-in pairs and its own, with `key` and
      `inverse_key`, how many relations use each, and whether it is symmetric;
  create_definition (name; optional inward, color), update_definition (definition_id; optional name, inward,
      color), delete_definition (definition_id) -- a workspace admin only.

relation_type is blocking, blocked_by, duplicate, relates_to, start_before, start_after, finish_before or
finish_after, or a custom definition's key or inverse_key (relation_definition_id or relation_definition_label name
one by its id or its label instead), read from workitem_id: relation_type=blocked_by means workitem_id is blocked by
each of workitem_ids.
A custom definition `name` is what workitem_id is to the others ("fixes"), `inward` what they are to it ("fixed by"):
fixes then relates workitem_id as the fixer, and fixed_by (its inverse_key) the other way round. Leave inward out for
a symmetric type, which reads the same from both items. A definition's names never change; `list` shows its relations
under key and inverse_key. A definition in use cannot be deleted. Built-in pairs cannot be changed.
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
        "list_definitions": ((), lambda ctx, a: api(ctx, "GET", _definitions(ctx))),
        "create_definition": (
            ("name",),
            lambda ctx, a: api(ctx, "POST", _definitions(ctx), body=_definition_body(a)),
        ),
        "update_definition": (
            ("definition_id",),
            lambda ctx, a: api(ctx, "PATCH", _definitions(ctx, f"{a['definition_id']}/"), body=_definition_body(a)),
        ),
        "delete_definition": (
            ("definition_id",),
            lambda ctx, a: _delete(ctx, _definitions(ctx, f"{a['definition_id']}/"), a["definition_id"]),
        ),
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
  create (project_id, workitem_id, url; optional title);
  update (project_id, workitem_id, link_id; optional url, title) -- pass at least one of url or title; only the fields
      you pass are changed;
  delete (project_id, workitem_id, link_id).

url must be http:// or https://. title is the text Plane shows in place of the URL, e.g. title='Design spec' for a
long Figma link; without one the URL itself is shown.""",
    {
        "cursor": text(),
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
            lambda ctx, a: api(ctx, "POST", _item(ctx, a, "links/"), body=keep(a, ("url", "title"))),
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
