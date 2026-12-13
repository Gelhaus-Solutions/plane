# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Epics (E11): the epic lists with progress and health, the epic page, status updates and waves."""

from plane.mcp.tools import Tool, ToolError, api, keep, number, optional, resolve_state, text

CREATE_FIELDS = ("name", "description_html", "priority", "start_date", "target_date", "state", "lead_id", "wave_id")
DETAIL_FIELDS = ("lead_id", "wave_id", "size")
WAVE_FIELDS = ("code", "name", "sort_order")


def _project(ctx, args, suffix=""):
    return f"workspaces/{ctx.slug}/projects/{args['project_id']}/{suffix}"


def _epic(ctx, args, suffix=""):
    return _project(ctx, args, f"epics/{args['workitem_id']}/{suffix}")


def list_epics(ctx, args):
    if args.get("project_id"):
        return api(ctx, "GET", _project(ctx, args, "epics/"))
    return api(ctx, "GET", f"workspaces/{ctx.slug}/epics/", keep(args, ("status",)))


def create(ctx, args):
    body = keep(args, CREATE_FIELDS + ("size",))
    if body.get("state"):
        body["state"] = resolve_state(ctx, args["project_id"], body["state"])
    return api(ctx, "POST", _project(ctx, args, "epics/"), body=body)


def update(ctx, args):
    body = {name: args[name] for name in DETAIL_FIELDS if name in args and args[name] != ""}
    if not body:
        raise ToolError("Nothing to change: pass lead_id, wave_id or size (null clears one)")
    return api(ctx, "PATCH", _epic(ctx, args), body=body)


def convert(is_epic):
    def run(ctx, args):
        body = {"issue_id": args["workitem_id"], "is_epic": is_epic}
        result = api(ctx, "POST", _project(ctx, args, "epics/convert/"), body=body)
        return result if is_epic else {"converted": args["workitem_id"], "is_epic": False}

    return run


def update_wave(ctx, args):
    body = keep(args, WAVE_FIELDS)
    if not body:
        raise ToolError("Nothing to change: pass code, name or sort_order")
    return api(ctx, "PATCH", _project(ctx, args, f"epic-waves/{args['wave_id']}/"), body=body)


def delete_wave(ctx, args):
    api(ctx, "DELETE", _project(ctx, args, f"epic-waves/{args['wave_id']}/"))
    return {"deleted": args["wave_id"]}


Tool(
    "epic",
    """Epics: work items of the Epic type whose sub-items are their work, with progress, health and waves.

Actions:
  list (optional project_id, status) -- a project's epics, or without project_id the epics of every project you are
      in with counts above them; status (workspace list only) is open (the default), done or all;
  retrieve (workitem_id) -- the epic page: progress, estimate roll-up, health, burn-up and what needs you;
  create (project_id, name; optional description_html, priority, start_date, target_date, state, lead_id, wave_id,
      size);
  update (workitem_id; lead_id, wave_id and/or size) -- null clears one; other fields through `workitem update`;
  convert (workitem_id) -- the work item becomes an epic, its first assignee the lead; unconvert (workitem_id) turns
      it back;
  list_updates (workitem_id) and post_update (workitem_id, health; optional body) -- status updates, newest first;
      the latest sets the epic's health: on_track, at_risk or off_track;
  list_waves (project_id), create_wave (project_id, code, name), update_wave (project_id, wave_id; code, name,
      sort_order), delete_wave (project_id, wave_id).

workitem_id names the epic by its key (ENG-7) or id. size is XS, S, M, L or XL; lead_id is a project member's id.
An epic's work items are its sub-items: `workitem list` with pql `childOf("ENG-7")`.""",
    {
        "project_id": text(),
        "workitem_id": text(),
        "status": text(),
        "name": text(),
        "description_html": text(),
        "priority": text(),
        "start_date": text(),
        "target_date": text(),
        "state": text(),
        "lead_id": optional("string", ""),
        "wave_id": optional("string", ""),
        "size": optional("string", ""),
        "health": text(),
        "body": text(),
        "code": text(),
        "sort_order": number(),
    },
    {
        "list": ((), list_epics),
        "retrieve": (("project_id", "workitem_id"), lambda ctx, a: api(ctx, "GET", _epic(ctx, a))),
        "create": (("project_id", "name"), create),
        "update": (("project_id", "workitem_id"), update),
        "convert": (("project_id", "workitem_id"), convert(True)),
        "unconvert": (("project_id", "workitem_id"), convert(False)),
        "list_updates": (("project_id", "workitem_id"), lambda ctx, a: api(ctx, "GET", _epic(ctx, a, "updates/"))),
        "post_update": (
            ("project_id", "workitem_id", "health"),
            lambda ctx, a: api(ctx, "POST", _epic(ctx, a, "updates/"), body=keep(a, ("health", "body"))),
        ),
        "list_waves": (("project_id",), lambda ctx, a: api(ctx, "GET", _project(ctx, a, "epic-waves/"))),
        "create_wave": (
            ("project_id", "code", "name"),
            lambda ctx, a: api(ctx, "POST", _project(ctx, a, "epic-waves/"), body=keep(a, WAVE_FIELDS)),
        ),
        "update_wave": (("project_id", "wave_id"), update_wave),
        "delete_wave": (("project_id", "wave_id"), delete_wave),
    },
)
