# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The tool registry: names, argument schemas and per-action handlers."""

import difflib
import re

from plane.mcp.dispatch import call

REGISTRY = {}

NOT_HERE = "{tool} {action} is not available on this Plane yet"


class ToolError(Exception):
    """A tool call that cannot be done; the message goes back to the agent as is."""


def keep(args, names):
    """What the caller set; an empty string means "leave it"."""
    return {name: args[name] for name in names if name in args and args[name] is not None and args[name] != ""}


def paging(args):
    """cursor and per_page when given; per_page 0 is the schema default and means the API's own page size."""
    return {name: args[name] for name in ("cursor", "per_page") if args.get(name)}


def split_ids(value):
    """One id or several, separated by commas or spaces."""
    return [part for part in re.split(r"[\s,]+", value or "") if part]


UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
KEY = re.compile(r"([A-Za-z][A-Za-z0-9]*)-(\d+)")

# Argument names agents reach for, and the argument each means. One applies only where the tool has no argument
# of that name; workitem_identifier is understood by every tool that takes a workitem_id.
ALIASES = {
    "identifier": "workitem_identifier",
    "issue_identifier": "workitem_identifier",
    "work_item_identifier": "workitem_identifier",
    "workitem_key": "workitem_identifier",
    "key": "workitem_identifier",
    "issue_id": "workitem_id",
    "work_item_id": "workitem_id",
    "project_identifier": "project_id",
    "project_key": "project_id",
    "limit": "per_page",
    "page_size": "per_page",
}


# Arguments that take ids and also names or keys, and what each names
NAMED_IDS = {
    "assignees": "member",
    "add_user_id": "member",
    "remove_user_id": "member",
    "owned_by": "member",
    "lead": "member",
    "members": "member",
    "project_lead": "member",
    "default_assignee": "member",
    "labels": "label",
    "add_label_id": "label",
    "remove_label_id": "label",
    "cycle_id": "cycle",
    "new_cycle_id": "cycle",
    "module_id": "module",
    "add_ids": "work item",
    "remove_ids": "work item",
}
# Where a project's labels, cycles and modules are listed
NAMED_LISTS = {
    "label": ("labels/",),
    "cycle": ("cycles/", "archived-cycles/"),
    "module": ("modules/", "archived-modules/"),
}


def is_uuid(value):
    return bool(value) and UUID.fullmatch(str(value)) is not None


def work_item_key(value):
    """ENG-42 as (ENG, 42) in upper case, or None."""
    match = KEY.fullmatch(str(value or "").strip())
    return (match.group(1).upper(), int(match.group(2))) if match else None


def text(default=""):
    return {"default": default, "type": "string"}


def integer(default=0):
    return {"default": default, "type": "integer"}


def number(default=0):
    return {"default": default, "type": "number"}


def optional(kind, default=None):
    return {"anyOf": [{"type": kind}, {"type": "null"}], "default": default}


def string_list():
    return {"anyOf": [{"items": {"type": "string"}, "type": "array"}, {"type": "null"}], "default": None}


class Tool:
    def __init__(self, name, description, properties, actions, action_param=True):
        """``actions`` maps an action to ``(required parameters, handler)``; a handler of None is not available."""
        self.name = name
        self.description = description
        self.actions = actions
        self.action_param = action_param
        props = dict(properties)
        if action_param:
            props = {"action": {"enum": list(actions), "type": "string"}, **props}
        self.input_schema = {
            "additionalProperties": False,
            "properties": props,
            "required": ["action"] if action_param else [],
            "type": "object",
        }
        REGISTRY[name] = self

    def definition(self):
        return {"name": self.name, "description": self.description, "inputSchema": self.input_schema}

    def run(self, ctx, arguments):
        props = self.input_schema["properties"]
        arguments = self._aliased(dict(arguments or {}))
        action = arguments.get("action") if self.action_param else "read"
        if action not in self.actions:
            raise ToolError(f"action must be one of: {', '.join(self.actions)}")
        required, handler = self.actions[action]
        if handler is None:
            raise ToolError(NOT_HERE.format(tool=self.name, action=action))
        if "workitem_id" in props and "workitem_id" in required:
            resolve_work_item(ctx, arguments, keep_key="workitem_identifier" in props)
        elif "workitem_identifier" not in props:
            arguments.pop("workitem_identifier", None)
        for name in ("project_id", "template_project_id"):
            if name in props and arguments.get(name) and not is_uuid(arguments[name]):
                arguments[name] = resolve_project(ctx, arguments[name])
        if "parent" in props and work_item_key(arguments.get("parent")):
            arguments["parent"] = api(ctx, "GET", f"workspaces/{ctx.slug}/work-items/{arguments['parent']}/")["id"]
        for name, kind in NAMED_IDS.items():
            if name in props and arguments.get(name) not in (None, "", []):
                arguments[name] = resolve_named(ctx, kind, arguments.get("project_id"), arguments[name])
        unknown = set(arguments) - set(props)
        if unknown:
            raise ToolError(f"Unknown argument(s) for {self.name}: {', '.join(sorted(unknown))}")
        arguments.pop("action", None)
        missing = [name for name in required if arguments.get(name) in (None, "", [])]
        if missing:
            raise ToolError(f"{self.name} {action} needs: {', '.join(missing)}")
        return handler(ctx, arguments)

    def _aliased(self, arguments):
        props = self.input_schema["properties"]
        for name in list(arguments):
            target = ALIASES.get(name)
            if name in props or target is None:
                continue
            value = arguments.pop(name)
            if target in props or target == "workitem_identifier":
                arguments.setdefault(target, value)
                if arguments[target] in (None, ""):
                    arguments[target] = value
            else:
                arguments[name] = value  # still unknown, and reported as such
        return arguments


BATCH_LIMIT = 100


def batch(tool, action, noun):
    """A handler that runs one action of a tool once per entry of ``items``, each with its own result: the
    call's other arguments apply to every entry, and an entry's own win."""

    def run(ctx, args):
        items = args.get("items")
        if not isinstance(items, list) or not items:
            raise ToolError(f"items is a list of objects, one per {noun}")
        if len(items) > BATCH_LIMIT:
            raise ToolError(f"At most {BATCH_LIMIT} {noun}s per call; split the list")
        shared = {k: v for k, v in args.items() if k != "items" and v not in (None, "", [])}
        results = []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                results.append({"index": index, "ok": False, "error": f"entry {index} is not an object"})
                continue
            try:
                data = REGISTRY[tool].run(ctx, {**shared, **item, "action": action})
            except ToolError as error:
                results.append({"index": index, "ok": False, "error": str(error)})
                continue
            data = data if isinstance(data, dict) else {}
            brief = {k: data[k] for k in ("id", "sequence_id", "name", "existing") if k in data}
            results.append({"index": index, "ok": True, **brief})
        done = sum(1 for row in results if row["ok"])
        return {"done": done, "failed": len(results) - done, "results": results}

    return run


def create_once(ctx, path, body, readable=lambda data: data, idempotency_key=None):
    """POST that returns what already exists, marked existing, when its external_source and external_id do, or when
    its idempotency_key already made it."""
    result = call(ctx, "POST", path, body=body, headers=idempotency_headers(idempotency_key))
    if result.status == 409 and isinstance(result.data, dict) and result.data.get("id"):
        return {**readable(api(ctx, "GET", f"{path}{result.data['id']}/")), "existing": True}
    if not result.ok:
        raise ToolError(failure(result))
    if result.replayed and isinstance(result.data, dict):
        return {**readable(result.data), "existing": True}
    return readable(result.data)


def resolve_work_item(ctx, arguments, keep_key):
    """A work item named by its key (ENG-42) in workitem_id or workitem_identifier becomes its id, and fills in
    project_id when that is missing."""
    key = arguments.get("workitem_id") if work_item_key(arguments.get("workitem_id")) else None
    if not arguments.get("workitem_id"):
        key = arguments.get("workitem_identifier")
    if not keep_key:
        arguments.pop("workitem_identifier", None)
    if not key:
        return
    if not work_item_key(key):
        raise ToolError(f"{key} is not a work item key such as ENG-42")
    item = api(ctx, "GET", f"workspaces/{ctx.slug}/work-items/{str(key).strip().upper()}/")
    arguments["workitem_id"] = item["id"]
    if not arguments.get("project_id"):
        arguments["project_id"] = item.get("project_id") or item.get("project")


def resolve_state(ctx, project_id, name):
    """A state named by its name (Done) or its group (completed: the group's default, else its first), as its id;
    an id is kept as it is."""
    if is_uuid(name):
        return name
    wanted = str(name).strip().casefold()
    states = api(ctx, "GET", f"workspaces/{ctx.slug}/projects/{project_id}/states/", {"per_page": 100})
    states = states.get("results", states) if isinstance(states, dict) else states
    rows = [row for row in states or [] if isinstance(row, dict)]
    for row in rows:
        if str(row.get("name", "")).casefold() == wanted:
            return row["id"]
    group = [row for row in rows if str(row.get("group", "")).casefold() == wanted]
    if group:
        return next((row for row in group if row.get("default")), group[0])["id"]
    names = ", ".join(str(row.get("name")) for row in rows)
    raise ToolError(f"No state named {name!r} in this project; its states: {names}")


def resolve_work_items(ctx, values):
    """Work items named by key (ENG-42) or id, as ids."""
    ids = []
    for value in values or []:
        if work_item_key(value):
            ids.append(api(ctx, "GET", f"workspaces/{ctx.slug}/work-items/{str(value).strip().upper()}/")["id"])
        else:
            ids.append(value)
    return ids


def resolve_project(ctx, name):
    """A project named by its identifier (INFRA) or its name, as its id."""
    wanted = str(name).strip()
    projects = api(ctx, "GET", f"workspaces/{ctx.slug}/projects/", {"per_page": 100})
    projects = projects.get("results", projects) if isinstance(projects, dict) else projects
    for row in projects or []:
        if (
            wanted.upper() == str(row.get("identifier", "")).upper()
            or wanted.casefold() == str(row.get("name", "")).casefold()
        ):
            return row["id"]
    raise ToolError(f"No project with the identifier or name {wanted!r}: `project list` shows them")


def _listed(ctx, path):
    """Every row a list answers with, read once per MCP request."""
    seen = ctx.__dict__.setdefault("_listed", {})
    if path not in seen:
        data = api(ctx, "GET", path)
        rows = data.get("results", []) if isinstance(data, dict) else data or []
        seen[path] = [row for row in rows if isinstance(row, dict)]
    return seen[path]


def _member_names(row):
    full = f"{row.get('first_name') or ''} {row.get('last_name') or ''}".strip()
    return [str(name).casefold() for name in (row.get("display_name"), row.get("email"), full) if name]


def _named_one(ctx, kind, project_id, name):
    wanted = name.strip().casefold()
    if kind == "work item":
        if not work_item_key(name):
            raise ToolError(f"{name!r} is neither a work item id nor a key such as ENG-42")
        return resolve_work_items(ctx, [name.strip()])[0]
    if kind == "member":
        rows = _listed(ctx, f"workspaces/{ctx.slug}/members/")
        found = [row for row in rows if wanted in _member_names(row)]
        found = found or [row for row in rows if str(row.get("first_name") or "").casefold() == wanted]
        if len(found) > 1:
            who = ", ".join(f"{row.get('display_name')} ({row.get('id')})" for row in found)
            raise ToolError(f"{name!r} names several members: {who}; pass the id")
        if not found:
            raise ToolError(f"No member named {name!r}: `member list_workspace` shows them")
        return str(found[0]["id"])
    if not project_id:
        raise ToolError(f"Pass project_id to name a {kind}")
    base = f"workspaces/{ctx.slug}/projects/{project_id}/"
    rows = [row for suffix in NAMED_LISTS[kind] for row in _listed(ctx, base + suffix)]
    found = [row for row in rows if str(row.get("name", "")).strip().casefold() == wanted]
    if len(found) > 1:
        raise ToolError(f"{name!r} names several {kind}s in this project; pass the id")
    if not found:
        names = ", ".join(sorted({str(row.get("name")) for row in rows}))
        raise ToolError(f"No {kind} named {name!r} in this project; its {kind}s: {names or 'none'}")
    return str(found[0]["id"])


def resolve_named(ctx, kind, project_id, value):
    """Ids kept as they are; a name (or for work items a key) becomes the id. A list stays a list, and text with
    several entries, separated by commas, stays text."""

    def one(entry):
        tokens = str(entry).split()
        if tokens and all(is_uuid(token) or (kind == "work item" and work_item_key(token)) for token in tokens):
            return [token if is_uuid(token) else _named_one(ctx, kind, project_id, token) for token in tokens]
        return [_named_one(ctx, kind, project_id, str(entry))]

    if isinstance(value, list):
        return [found for entry in value if str(entry).strip() for found in one(entry)]
    entries = [entry for entry in str(value).split(",") if entry.strip()]
    return ",".join(found for entry in entries for found in one(entry))


def idempotency_headers(key):
    return {"Idempotency-Key": str(key)} if key else None


def api(ctx, method, path, query=None, body=None, idempotency_key=None):
    """A public API call whose failure becomes a tool error carrying the API's own message. With an
    idempotency_key, a retry that gets the first answer back is marked "existing": true."""
    result = call(ctx, method, path, query=query, body=body, headers=idempotency_headers(idempotency_key))
    if not result.ok:
        raise ToolError(failure(result, query))
    if result.replayed and isinstance(result.data, dict):
        return {**result.data, "existing": True}
    return result.data if result.data is not None else {"ok": True}


def _first_row(data):
    rows = data["results"] if isinstance(data, dict) and isinstance(data.get("results"), list) else [data]
    return next((row for row in rows if isinstance(row, dict)), None)


def api_fields(ctx, path, query, also=()):
    """A GET whose ``fields`` the API drops silently where it does not know one: here an unknown name is an error
    that lists the names it knows (``also``: those it gives only when asked)."""
    names = [name.strip() for name in str(query.get("fields") or "").split(",") if name.strip()]
    if not names:
        return api(ctx, "GET", path, {key: value for key, value in query.items() if key != "fields"})
    data = api(ctx, "GET", path, {**query, "fields": ",".join(names)})
    row = _first_row(data)
    unknown = [name for name in names if row is not None and name not in row]
    if not unknown:
        return data
    plain = {key: value for key, value in query.items() if key not in ("fields", "cursor")}
    if isinstance(data, dict) and "results" in data:
        plain["per_page"] = 1
    known = sorted({*(_first_row(api(ctx, "GET", path, plain)) or {}), *also})
    raise ToolError(f"Unknown fields: {', '.join(unknown)}. Fields: {', '.join(known)}")


def failure(result, query=None):
    error = result.data.get("pql") if isinstance(result.data, dict) else None
    if result.status == 400 and isinstance(error, dict) and (query or {}).get("pql"):
        # several queries (a scope, then the caller's): only the caller's is the agent's to fix
        fixed = corrected_pql(query["pql"][-1] if isinstance(query["pql"], list) else query["pql"], error)
        hint = f"\nCorrected query: {fixed}" if fixed else ""
        return f"PQL error: {error.get('message')}{hint}\nThe syntax is in `get_pql_reference`."
    detail = result.data if result.data is not None else ""
    return f"Plane answered {result.status}: {detail}"


# Field names agents write that PQL calls otherwise
PQL_FIELDS = {
    "name": "title",
    "status": "state",
    "assignees": "assignee",
    "labels": "label",
    "due": "dueDate",
    "key": "id",
    "identifier": "id",
    "created": "createdAt",
    "updated": "updatedAt",
}


def corrected_pql(text, error):
    """The query with the reported mistake fixed (a bare text value quoted, an unknown field renamed), then every
    further bare value; None when the mistake is not one of those."""
    from plane.utils.pql import PQLError, parse
    from plane.utils.pql.compiler import FIELD_NAMES

    fixed = text
    for _ in range(10):
        code, position = error.get("code"), error.get("position")
        word = re.match(r"[A-Za-z_][\w.-]*", fixed[position:]) if isinstance(position, int) else None
        if word is None:
            return None
        bare = word.group(0)
        if code == "unquoted_value":
            replacement = f'"{bare}"'
        elif code == "unknown_field":
            lowered = {name.lower(): name for name in FIELD_NAMES}
            close = difflib.get_close_matches(bare.lower(), list(lowered), n=1, cutoff=0.6)
            replacement = PQL_FIELDS.get(bare.lower()) or (lowered[close[0]] if close else None)
            if not replacement:
                return None
        else:
            return None if fixed == text else fixed
        fixed = fixed[:position] + replacement + fixed[position + len(bare) :]
        try:
            parse(fixed)
            return fixed
        except PQLError as again:
            error = again.as_dict()
    return None


# The tool modules register themselves on import
from plane.mcp.tools import (  # noqa: E402,F401
    agents,
    catalog,
    claim,
    custom_properties,
    cycle,
    dashboard,
    epic,
    inbox,
    intake,
    page,
    project,
    steering,
    workitem,
    workitem_parts,
)
