# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import html
import re

from plane.mcp.tools import (
    Tool,
    ToolError,
    api,
    api_fields,
    batch,
    create_once,
    integer,
    keep,
    number,
    optional,
    resolve_state,
    resolve_work_items,
    split_ids,
    string_list,
    text,
)

PQL_HELP = (
    'Optional PQL filter, for example `priority = "urgent" AND assignee = currentUser()` or '
    "`stateGroup IN openStates() AND isOverdue()`. Ids (project, assignee, state, label, cycle, module) are UUIDs; "
    'a work item can be named by its key, as in `id = "WEB-11"`. Call `get_pql_reference` for the full syntax.'
)

LIST_QUERY = ("pql", "order_by", "per_page", "cursor", "expand", "fields", "external_id", "external_source")
# work item fields the API gives only when `fields` names them
ON_REQUEST = ("description_stripped",)
WRITABLE = (
    "name",
    "type_id",
    "point",
    "description_html",
    "description_markdown",
    "priority",
    "sort_order",
    "is_draft",
    "parent",
    "state",
    "estimate_point",
    "external_source",
    "external_id",
)


def _items(ctx, args):
    return f"workspaces/{ctx.slug}/projects/{args['project_id']}/work-items/"


def _body(args):
    body = keep(args, WRITABLE)
    if "description_html" not in body and "description_markdown" not in body and args.get("description_stripped"):
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", args["description_stripped"]) if p.strip()]
        body["description_html"] = "".join(f"<p>{html.escape(p)}</p>" for p in paragraphs) or "<p></p>"
    for name in ("assignees", "labels"):
        if args.get(name) is not None:
            body[name] = args[name]
    for name in ("start_date", "target_date"):
        if name in args and args[name] != "":
            body[name] = args[name]  # None clears the date
    return body


def list_items(ctx, args):
    query = keep(args, LIST_QUERY)
    if args.get("project_id"):
        return api_fields(ctx, _items(ctx, args), query, ON_REQUEST)
    return api_fields(ctx, f"workspaces/{ctx.slug}/work-items/", query, ON_REQUEST)


def list_archived(ctx, args):
    path = f"workspaces/{ctx.slug}/projects/{args['project_id']}/archived-work-items/"
    return api_fields(ctx, path, keep(args, LIST_QUERY), ON_REQUEST)


def retrieve(ctx, args):
    path = _items(ctx, args) + f"{args['workitem_id']}/"
    return api_fields(ctx, path, keep(args, ("expand", "fields")), ON_REQUEST)


def retrieve_by_identifier(ctx, args):
    key = args["workitem_identifier"].strip().upper()
    match = re.fullmatch(r"([A-Z0-9]+)-(\d+)", key)
    if not match:
        raise ToolError("workitem_identifier is a project key and a number, such as ENG-42")
    path = f"workspaces/{ctx.slug}/work-items/{match.group(1)}-{match.group(2)}/"
    return api_fields(ctx, path, keep(args, ("expand", "fields")), ON_REQUEST)


def search(ctx, args):
    query = {"search": args["query"], "workspace_search": True, "limit": 25}
    return api(ctx, "GET", f"workspaces/{ctx.slug}/work-items/search/", query)


def count(ctx, args):
    query = keep(args, ("project_id", "pql", "group_by", "sub_group_by"))
    return api(ctx, "GET", f"workspaces/{ctx.slug}/work-items/count/", query)


def _named_state(ctx, args, body):
    if body.get("state"):
        body["state"] = resolve_state(ctx, args["project_id"], body["state"])
    return body


def create(ctx, args):
    body = _named_state(ctx, args, _body(args))
    if args.get("discovered_from"):
        body["discovered_from"] = resolve_work_items(ctx, [args["discovered_from"]])[0]
    return create_once(ctx, _items(ctx, args), body, idempotency_key=args.get("idempotency_key"))


def update(ctx, args):
    body = _named_state(ctx, args, _body(args))
    if not body:
        raise ToolError("Nothing to change: pass at least one field")
    return api(ctx, "PATCH", _items(ctx, args) + f"{args['workitem_id']}/", body=body)


def delete(ctx, args):
    api(ctx, "DELETE", _items(ctx, args) + f"{args['workitem_id']}/")
    return {"deleted": args["workitem_id"]}


def _merge(ctx, args, field, add, remove):
    path = _items(ctx, args) + f"{args['workitem_id']}/"
    current = api(ctx, "GET", path).get(field) or []
    current = [item["id"] if isinstance(item, dict) else str(item) for item in current]
    removed = set(split_ids(args.get(remove)))
    merged = [item for item in current if item not in removed]
    merged += [item for item in split_ids(args.get(add)) if item not in merged]
    if not args.get(add) and not args.get(remove):
        raise ToolError(f"Pass {add} or {remove}")
    return api(ctx, "PATCH", path, body={field: merged})


def manage_assignee(ctx, args):
    return _merge(ctx, args, "assignees", "add_user_id", "remove_user_id")


def manage_label(ctx, args):
    return _merge(ctx, args, "labels", "add_label_id", "remove_label_id")


DESCRIPTION = """Work items.

Actions:
  list (optional project_id, pql, order_by, per_page, cursor, expand, fields, external_id, external_source) -- without
      project_id it lists every project you belong to;
  list_archived (project_id; optional as list);
  retrieve (project_id, workitem_id; optional expand, fields);
  retrieve_by_identifier (workitem_identifier, such as ENG-42; optional expand, fields);
  search (query) -- matches the key, title, description and comments across the workspace, best first;
  count (optional project_id, pql, group_by, sub_group_by);
  create (project_id, name; optional assignees, labels, type_id, point, description_html, description_stripped,
      priority, start_date, target_date, sort_order, is_draft, parent, state, estimate_point, external_source,
      external_id);
  update (project_id, workitem_id; the fields to change);
  delete (project_id, workitem_id);
  archive -- not available on this Plane yet;
  manage_assignee (project_id, workitem_id; add_user_id and/or remove_user_id, one id or several separated by commas);
  manage_label (project_id, workitem_id; add_label_id and/or remove_label_id, likewise);
  batch_create (items: up to 100 objects with create's fields) and batch_update (items: up to 100 objects with
      workitem_id and the fields to change) -- the call's other arguments, such as project_id, apply to every item;
      the answer has a result per item.

A work item can be named by its key (ENG-42) wherever workitem_id or parent is asked, and a project by its identifier
(ENG) wherever project_id is; project_id then comes from the key.

priority is a level (urgent, high, medium, low, none) or the name of one of the workspace's priorities
(`priority list`). state is a state's name (Done), its group (completed) or its id. assignees, add_user_id and
remove_user_id take members by id, display name, email or full name; labels, add_label_id and remove_label_id take
labels by id or name; type_id takes a UUID.
description_html is stored as given: send real HTML such as <p>text</p>, never escaped text such as &lt;p&gt;.
Close an item you finished once it is verified: move it to a completed state.
description_markdown is Markdown, turned into HTML for you; send it or description_html, not both.
description_stripped is plain text, wrapped into paragraphs; description_html wins if both are given.
fields names the keys to return, separated by commas; description_stripped there returns the description as plain
text.
On update an empty string leaves a field alone; assignees=[] or labels=[] clear the list; start_date=null or
target_date=null clear the date.
A create whose external_source and external_id already exist, or whose idempotency_key already made an item, returns
that item, marked "existing": true. Send a fresh idempotency_key per intended item and reuse it to retry. A follow-up
found while working on another item names it in discovered_from (key or id).
count groups by state_id, state__group, priority, project_id, type_id, labels__id, assignees__id,
    issue_module__module_id, cycle_id, created_by, target_date or start_date."""

Tool(
    "workitem",
    DESCRIPTION,
    {
        "add_label_id": text(),
        "add_user_id": text(),
        "archive": optional("boolean"),
        "assignees": string_list(),
        "items": {"anyOf": [{"items": {"type": "object"}, "type": "array"}, {"type": "null"}], "default": None},
        "cursor": text(),
        "description_html": text(),
        "description_markdown": text(),
        "description_stripped": text(),
        "discovered_from": text(),
        "estimate_point": text(),
        "expand": text(),
        "external_id": text(),
        "external_source": text(),
        "fields": text(),
        "group_by": text(),
        "idempotency_key": text(),
        "is_draft": optional("boolean"),
        "labels": string_list(),
        "name": text(),
        "order_by": text(),
        "parent": text(),
        "per_page": integer(),
        "point": integer(),
        "pql": {**text(), "description": PQL_HELP},
        "priority": text(),
        "project_id": text(),
        "query": text(),
        "remove_label_id": text(),
        "remove_user_id": text(),
        "sort_order": number(),
        "start_date": optional("string", ""),
        "state": text(),
        "sub_group_by": text(),
        "target_date": optional("string", ""),
        "type_id": text(),
        "workitem_id": text(),
        "workitem_identifier": text(),
    },
    {
        "list": ((), list_items),
        "list_archived": (("project_id",), list_archived),
        "retrieve": (("project_id", "workitem_id"), retrieve),
        "retrieve_by_identifier": (("workitem_identifier",), retrieve_by_identifier),
        "search": (("query",), search),
        "count": ((), count),
        "create": (("project_id", "name"), create),
        "update": (("project_id", "workitem_id"), update),
        "delete": (("project_id", "workitem_id"), delete),
        "archive": (("project_id", "workitem_id"), None),
        "manage_assignee": (("project_id", "workitem_id"), manage_assignee),
        "manage_label": (("project_id", "workitem_id"), manage_label),
        "batch_create": (("items",), batch("workitem", "create", "work item")),
        "batch_update": (("items",), batch("workitem", "update", "work item")),
    },
)


# ---------------------------------------------------------------------- bulk


def bulk(ctx, args):
    changes = args.get("set")
    if not isinstance(changes, dict) or not changes:
        raise ToolError('set is an object with the fields to change, such as {"state": "Done"}')
    changes = dict(changes)
    if changes.get("state"):
        changes["state"] = resolve_state(ctx, args["project_id"], changes["state"])
    for name in ("add_assignees", "remove_assignees", "add_labels", "remove_labels"):
        if isinstance(changes.get(name), str):
            changes[name] = split_ids(changes[name])
    body = {"pql": args["pql"], "set": changes, "dry_run": args.get("dry_run", True) is not False}
    if args.get("limit"):
        body["limit"] = args["limit"]
    return api(ctx, "POST", _items(ctx, args) + "bulk/", body=body, idempotency_key=args.get("idempotency_key"))


Tool(
    "workitem_bulk",
    """Change every work item of a project that a PQL query matches, in one call.

project_id and pql name the items; set holds the change: state (a name, group or id), priority, start_date,
target_date, parent, estimate_point, type_id, and add_assignees, remove_assignees, add_labels, remove_labels (ids).
dry_run is true unless you pass false: it answers with how many items match, a sample and any error the change would
meet, and changes nothing. limit (default 100, at most 200) refuses a query that matches more. A call sent again
with the same idempotency_key returns the first answer, marked "existing": true, and changes nothing twice.
pql: """
    + PQL_HELP,
    {
        "project_id": text(),
        "pql": text(),
        "set": optional("object"),
        "dry_run": {"default": True, "type": "boolean"},
        "idempotency_key": text(),
        "limit": integer(),
    },
    {"read": (("project_id", "pql", "set"), bulk)},
    action_param=False,
)
