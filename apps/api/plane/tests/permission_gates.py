# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Read the rule every routed endpoint really applies.

The rule is the endpoint's permission classes, run against an admin, a member
and a guest, narrowed by its `allow_permission` decorator. Checks written inside
a handler are not seen.
"""

# Python imports
import re
import uuid

# Django imports
from django.urls import URLResolver, get_resolver

# Third party imports
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.test import APIRequestFactory

# Module imports
from plane.db.models import Page, Project, ProjectMember, ProjectPage, User, Workspace, WorkspaceMember
from plane.license.api.permissions import InstanceAdminPermission

ROLES = {"A": 20, "M": 15, "G": 5}
_GROUP = re.compile(r"\(\?P<(\w+)>[^)]*\)|<(?:\w+:)?(\w+)>")


def _walk(patterns, prefix=""):
    for pattern in patterns:
        route = prefix + str(pattern.pattern).lstrip("^")
        if isinstance(pattern, URLResolver):
            yield from _walk(pattern.url_patterns, route)
        else:
            yield route.rstrip("$"), pattern.callback


def routed_endpoints():
    """{(view path, handler): [(method, route, view class, actions)]} for every routed view class"""
    endpoints = {}
    for route, callback in _walk(get_resolver().url_patterns):
        view = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
        # Function views serve robots.txt and the health check; format suffixes repeat a route
        if view is None or "format" in route or not view.__module__.startswith(("plane.", "rest_framework.")):
            continue
        actions = getattr(callback, "actions", None)
        if actions:
            pairs = [(method, action) for method, action in actions.items() if method != "head"]
        else:
            initkwargs = getattr(callback, "view_initkwargs", None) or getattr(callback, "initkwargs", {})
            methods = initkwargs.get("http_method_names", view.http_method_names)
            pairs = [(m, m) for m in methods if m not in ("options", "head") and hasattr(view, m)]
        name = f"{view.__module__.removeprefix('plane.')}.{view.__name__}"
        for method, handler in pairs:
            endpoints.setdefault((name, handler), []).append((method, route, view, actions))
    return endpoints


class World:
    """One workspace with a project, a page and a user of every role"""

    def __init__(self):
        self.users = {key: self._user(key) for key in (*ROLES, "outsider", "stranger", "owner")}
        self.workspace = Workspace.objects.create(name="Gates", slug="gates", owner=self.users["owner"])
        self.project = Project.objects.create(name="Gates", identifier="GATE", workspace=self.workspace)
        for key, role in {**ROLES, "outsider": 15, "owner": 20}.items():
            WorkspaceMember.objects.create(workspace=self.workspace, member=self.users[key], role=role)
        for key, role in {**ROLES, "owner": 20}.items():
            ProjectMember.objects.create(project=self.project, member=self.users[key], role=role)
        # A public page of someone else's; guests read it once the project shows them everything
        self.project.guest_view_all_features = True
        self.project.save()
        self.page = Page.objects.create(name="Page", workspace=self.workspace, owned_by=self.users["owner"])
        ProjectPage.objects.create(project=self.project, page=self.page, workspace=self.workspace)

    def _user(self, key):
        return User.objects.create(email=f"{key.lower()}-gate@plane.so", username=f"{key.lower()}-gate")

    def kwargs(self, route):
        values = {
            "slug": self.workspace.slug,
            "workspace_id": self.workspace.id,
            "project_id": self.project.id,
            "page_id": self.page.id,
            "project_identifier": self.project.identifier,
        }
        kwargs = {}

        def fill(match):
            name = match.group(1) or match.group(2)
            value = values.get(name, uuid.uuid4())
            # /workspaces/<slug>/projects/<pk>/ names the project by pk
            if name == "pk" and route[: match.start()].endswith("projects/"):
                value = self.project.id
            kwargs[name] = value
            return str(value)

        return "/" + _GROUP.sub(fill, route), kwargs


def endpoint_gate(world, method, route, view_class, actions, handler):
    """The rule of one route: "public", "signed-in", "instance", "w:<roles>" or "p:<roles>",
    with "+creator" where the creator passes too. None where the viewset refuses the action."""
    if not hasattr(view_class, "get_permissions"):
        return "public"

    path, kwargs = world.kwargs(route)
    view = view_class()
    view.args, view.kwargs, view.format_kwarg = (), kwargs, None
    if actions:
        view.action_map, view.action = actions, handler
    request = view.initialize_request(getattr(APIRequestFactory(), method)(path))
    view.request = request
    if actions:
        view.action = handler

    request.user = world.users["A"]
    if hasattr(view, "_resolved_action_is_authorized") and not view._resolved_action_is_authorized():
        return None

    permissions = view.get_permissions()
    rule = getattr(getattr(view_class, handler, None), "permission_rule", None)
    classes = {type(p) for p in permissions}

    if InstanceAdminPermission in classes:
        return "instance"

    allowed, level = None, None
    if not classes <= {AllowAny, IsAuthenticated}:

        def passes(key):
            request.user = world.users[key]
            return all(p.has_permission(request, view) for p in permissions)

        if not passes("stranger"):
            allowed = [key for key in ROLES if passes(key)]
            level = "w" if "project_id" not in kwargs and "/projects/" not in route else "p"
            if level == "p" and passes("outsider"):
                level = "w"

    if rule:
        roles, rule_level, creator = rule
        keys = [key for key, value in ROLES.items() if value in roles and (allowed is None or key in allowed)]
        return f"{'w' if rule_level == 'WORKSPACE' else 'p'}:{''.join(keys)}{'+creator' if creator else ''}"
    if allowed is not None:
        return f"{level}:{''.join(allowed)}"
    return "public" if not classes - {AllowAny} else "signed-in"
