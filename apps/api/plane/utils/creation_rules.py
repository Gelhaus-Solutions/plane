# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Creation rules (E31): the fields a work item of a type must carry in a project, and the values it gets when the
caller leaves them out. They are kept on ``ProjectIssueType.creation_rules`` and bind work items made by agents (a bot
user or an agent session); people creating items are not held to them.

    {"required": ["description_html", "priority"], "defaults": {"priority": "medium", "labels": ["<label id>"]}}

Defaults are applied to what the caller sent, then the required fields are checked against the result, so a default
satisfies its own requirement.
"""

import re
from uuid import UUID

from crum import get_current_request

from plane.db.models import Label, ProjectIssueType, ProjectMember, State
from plane.utils.content_validator import validate_html_content
from plane.utils.priorities import LEVELS, find_priority

REQUIRED_FIELDS = (
    "description_html",
    "priority",
    "assignees",
    "labels",
    "parent",
    "estimate_point",
    "start_date",
    "target_date",
)
DEFAULT_FIELDS = ("description_html", "priority", "state", "assignees", "labels", "estimate_point")
LIST_FIELDS = ("assignees", "labels")
TAGS = re.compile(r"<[^>]*>")


def agent_made(request=None):
    """Whether the request is an agent's: a bot's token, or a token of an agent session."""
    request = request or get_current_request()
    if request is None:
        return False
    user = getattr(request, "user", None)
    return bool(getattr(user, "is_bot", False) or getattr(request, "agent_session", None) is not None)


def rules_for(project_id, issue_type_id=None):
    """The rules and the type's name for a work item of this type (the project's default type when none is given)."""
    rows = ProjectIssueType.objects.filter(project_id=project_id).select_related("issue_type")
    if issue_type_id:
        row = rows.filter(issue_type_id=issue_type_id).first()
    else:
        row = rows.filter(issue_type__is_default=True).first() or rows.filter(is_default=True).first()
    if row is None or not row.creation_rules:
        return {}, None
    return row.creation_rules, row.issue_type.name


def blank(value):
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple, dict)):
        return not value
    return False


def apply_defaults(rules, data):
    """The data with each default the caller left out filled in; ``data`` itself is not changed."""
    defaults = (rules or {}).get("defaults") or {}
    out = data.copy() if hasattr(data, "copy") else dict(data)
    for field, value in defaults.items():
        if field in DEFAULT_FIELDS and blank(out.get(field)):
            out[field] = list(value) if field in LIST_FIELDS else value
    return out


def has_value(field, data):
    """Whether validated data carries the field: HTML with text in it, a priority above none, a non-empty list."""
    value = data.get(field)
    if field == "description_html":
        return isinstance(value, str) and bool(TAGS.sub("", value).strip())
    if field == "priority":
        return value not in (None, "", "none") or data.get("priority_option") is not None
    return not blank(value)


def missing(rules, data):
    """The required fields the validated data lacks, in the rules' order."""
    return [field for field in (rules or {}).get("required") or [] if not has_value(field, data)]


def refusal(type_name, fields):
    """The error of a create that misses required fields, one message per field."""
    label = f"{type_name} work items" if type_name else "work items"
    return {field: f"{field} is required for {label} in this project" for field in fields}


def is_uuid(value):
    try:
        UUID(str(value))
        return True
    except ValueError:
        return False


def clean(rules, project):
    """The rules as they will be kept, and what is wrong with them as ``{field: message}``."""
    errors = {}
    if not isinstance(rules, dict):
        return {}, {"creation_rules": "creation_rules is an object with required and defaults"}
    unknown = set(rules) - {"required", "defaults"}
    if unknown:
        errors["creation_rules"] = f"Unknown keys: {', '.join(sorted(unknown))}. Use required and defaults"
    required = rules.get("required") or []
    if not isinstance(required, list) or any(field not in REQUIRED_FIELDS for field in required):
        errors["required"] = f"required is a list of: {', '.join(REQUIRED_FIELDS)}"
        required = []
    defaults = rules.get("defaults") or {}
    if not isinstance(defaults, dict):
        errors["defaults"] = "defaults is an object"
        defaults = {}
    kept = {}
    for field, value in defaults.items():
        if field not in DEFAULT_FIELDS:
            errors[f"defaults.{field}"] = f"{field} has no default; defaults are: {', '.join(DEFAULT_FIELDS)}"
            continue
        problem = _default_problem(field, value, project)
        if problem:
            errors[f"defaults.{field}"] = problem
        else:
            kept[field] = value
    if errors:
        return {}, errors
    return {"required": list(dict.fromkeys(required)), "defaults": kept}, {}


def _default_problem(field, value, project):
    if field == "priority":
        if not isinstance(value, str) or (
            value.lower() not in LEVELS and find_priority(project.workspace_id, value) is None
        ):
            return "priority is a level or the name of a priority of the workspace"
    elif field == "description_html":
        if not isinstance(value, str):
            return "description_html is text"
        if not validate_html_content(value)[0]:
            return "description_html is not valid HTML"
    elif field == "state":
        if not is_uuid(value) or not State.objects.filter(pk=value, project_id=project.id).exists():
            return "state is the id of a state of this project"
    elif field == "estimate_point":
        return None if is_uuid(value) else "estimate_point is the id of an estimate point"
    else:
        if not isinstance(value, list) or not all(is_uuid(item) for item in value):
            return f"{field} is a list of ids"
        model_ids = (
            Label.objects.filter(project_id=project.id, pk__in=value).values_list("pk", flat=True)
            if field == "labels"
            else ProjectMember.objects.filter(project_id=project.id, is_active=True, member_id__in=value).values_list(
                "member_id", flat=True
            )
        )
        if len({str(pk) for pk in model_ids}) != len({str(item) for item in value}):
            return f"{field} holds an id that is not in this project"
    return None
