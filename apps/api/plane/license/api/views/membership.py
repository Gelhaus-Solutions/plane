# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""God mode memberships (E03): put a user into a workspace and its projects with a role, change the role, or take
the membership away, without an invitation. The app's rules hold: a workspace admin is an admin in its projects, a
workspace guest a guest, and nobody leaves a workspace or project without an admin."""

import uuid

from django.db import transaction
from django.db.models import Min
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from plane.app.views.workspace.member import is_sole_admin_of_any_project
from plane.db.models import Project, ProjectMember, ProjectUserProperty, User, Workspace, WorkspaceMember
from plane.license.api.permissions import InstanceAdminPermission
from plane.utils.audit import record
from plane.utils.cache import invalidate_cache_directly

from .base import BaseAPIView

GUEST, MEMBER, ADMIN = 5, 15, 20
ROLES = (GUEST, MEMBER, ADMIN)
MAX_PROJECTS = 100


def _uuid(value):
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return None


def _role(body):
    role = body.get("role")
    return role if isinstance(role, int) and not isinstance(role, bool) and role in ROLES else None


def _body(request):
    return request.data if isinstance(request.data, dict) else {}


def _person(pk):
    return User.objects.filter(pk=pk, is_bot=False).first()


def _fits(workspace_role, project_role):
    """The app's rule for a project role against the workspace role."""
    if workspace_role == ADMIN:
        return project_role == ADMIN
    if workspace_role == GUEST:
        return project_role == GUEST
    return True


def _last_workspace_admin(member):
    others = WorkspaceMember.objects.filter(workspace_id=member.workspace_id, role=ADMIN, is_active=True).exclude(
        pk=member.pk
    )
    return member.role == ADMIN and not others.exists()


def _last_project_admin(member):
    others = ProjectMember.objects.filter(project_id=member.project_id, role=ADMIN, is_active=True).exclude(
        pk=member.pk
    )
    return member.role == ADMIN and not others.exists()


def _forget_members(workspace):
    invalidate_cache_directly(
        path=f"/api/workspaces/{workspace.slug}/members/", url_params=False, user=False, multiple=True
    )


def _workspace_row(member):
    return {
        "workspace_id": str(member.workspace_id),
        "slug": member.workspace.slug,
        "role": member.role,
        "is_active": member.is_active,
    }


def _project_row(member):
    return {
        "project_id": str(member.project_id),
        "workspace_id": str(member.workspace_id),
        "role": member.role,
        "is_active": member.is_active,
    }


def _missing(what):
    return Response({"error": f"{what} not found"}, status=status.HTTP_404_NOT_FOUND)


def _refused(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({"error": message}, status=code)


class InstanceUserWorkspaceEndpoint(BaseAPIView):
    """POST ``{workspace_id, role}`` adds the user to a workspace (or brings a former membership back); PATCH
    ``{role}`` changes the role; DELETE takes the user out of the workspace and its projects."""

    permission_classes = [InstanceAdminPermission]

    def _active(self, pk, workspace_id):
        return (
            WorkspaceMember.objects.select_related("workspace", "member")
            .filter(member_id=pk, member__is_bot=False, workspace_id=workspace_id, is_active=True)
            .first()
        )

    def post(self, request, pk):
        user = _person(pk)
        if user is None:
            return _missing("User")
        body = _body(request)
        role = _role(body)
        if role is None:
            return _refused("role must be 5 (guest), 15 (member) or 20 (admin)")
        workspace = Workspace.objects.filter(pk=_uuid(body.get("workspace_id"))).first()
        if workspace is None:
            return _missing("Workspace")
        member = WorkspaceMember.objects.filter(workspace=workspace, member=user).first()
        if member is not None and member.is_active:
            return _refused("Already a member of this workspace: change the role instead", status.HTTP_409_CONFLICT)
        if member is None:
            member = WorkspaceMember.objects.create(workspace=workspace, member=user, role=role)
        else:
            member.role, member.is_active = role, True
            member.save(update_fields=["role", "is_active", "updated_at"])
        record(
            "workspace_member.added",
            workspace_id=workspace.id,
            target=member,
            target_label=user.email,
            after={"role": role},
        )
        _forget_members(workspace)
        return Response(_workspace_row(member), status=status.HTTP_201_CREATED)

    def patch(self, request, pk, workspace_id):
        member = self._active(pk, workspace_id)
        if member is None:
            return _missing("Workspace membership")
        role = _role(_body(request))
        if role is None:
            return _refused("role must be 5 (guest), 15 (member) or 20 (admin)")
        if role != member.role and role != ADMIN and _last_workspace_admin(member):
            return _refused("The workspace would have no admin", status.HTTP_409_CONFLICT)
        if role == GUEST and is_sole_admin_of_any_project(member.workspace.slug, member.member_id):
            return _refused("The user is the only admin of a project in this workspace", status.HTTP_409_CONFLICT)
        with transaction.atomic():
            if role == GUEST:
                # A guest holds no other project role
                ProjectMember.objects.filter(workspace_id=member.workspace_id, member_id=member.member_id).update(
                    role=GUEST, updated_at=timezone.now()
                )
            previous_role, member.role = member.role, role
            member.save(update_fields=["role", "updated_at"])
            if role != previous_role:
                record(
                    "workspace_member.role_changed",
                    workspace_id=member.workspace_id,
                    target=member,
                    target_label=member.member.email,
                    before={"role": previous_role},
                    after={"role": role},
                )
        _forget_members(member.workspace)
        return Response(_workspace_row(member), status=status.HTTP_200_OK)

    def delete(self, request, pk, workspace_id):
        member = self._active(pk, workspace_id)
        if member is None:
            return _missing("Workspace membership")
        if _last_workspace_admin(member):
            return _refused("The workspace would have no admin", status.HTTP_409_CONFLICT)
        if is_sole_admin_of_any_project(member.workspace.slug, member.member_id):
            return _refused("The user is the only admin of a project in this workspace", status.HTTP_409_CONFLICT)
        with transaction.atomic():
            ProjectMember.objects.filter(
                workspace_id=member.workspace_id, member_id=member.member_id, is_active=True
            ).update(is_active=False, updated_at=timezone.now())
            member.is_active = False
            member.save(update_fields=["is_active", "updated_at"])
            record(
                "workspace_member.removed",
                workspace_id=member.workspace_id,
                target=member,
                target_label=member.member.email,
                before={"role": member.role},
            )
        _forget_members(member.workspace)
        return Response(status=status.HTTP_204_NO_CONTENT)


class InstanceUserProjectEndpoint(BaseAPIView):
    """POST ``{project_ids, role}`` adds the user to many projects at once, all or none; PATCH ``{role}`` changes one
    project role; DELETE takes the user out of one project. The user must be in the project's workspace first."""

    permission_classes = [InstanceAdminPermission]

    def _active(self, pk, project_id):
        return (
            ProjectMember.objects.select_related("member")
            .filter(member_id=pk, member__is_bot=False, project_id=project_id, is_active=True)
            .first()
        )

    def _workspace_role(self, user_id, workspace_id):
        return (
            WorkspaceMember.objects.filter(workspace_id=workspace_id, member_id=user_id, is_active=True)
            .values_list("role", flat=True)
            .first()
        )

    def post(self, request, pk):
        user = _person(pk)
        if user is None:
            return _missing("User")
        body = _body(request)
        role = _role(body)
        if role is None:
            return _refused("role must be 5 (guest), 15 (member) or 20 (admin)")
        raw = body.get("project_ids")
        ids = [_uuid(one) for one in raw] if isinstance(raw, list) else []
        if not ids or None in ids or len(ids) > MAX_PROJECTS:
            return _refused(f"project_ids must list 1 to {MAX_PROJECTS} project ids")
        ids = list(dict.fromkeys(ids))
        projects = {project.id: project for project in Project.objects.filter(pk__in=ids)}
        absent = [str(one) for one in ids if one not in projects]
        if absent:
            return Response({"error": "Projects not found", "project_ids": absent}, status=status.HTTP_404_NOT_FOUND)
        for project in projects.values():
            workspace_role = self._workspace_role(user.id, project.workspace_id)
            if workspace_role is None:
                return _refused(f"Not a member of the workspace of {project.identifier}: add them to it first")
            if not _fits(workspace_role, role):
                return _refused(
                    f"role {role} does not fit their workspace role {workspace_role} ({project.identifier})"
                )

        existing = {row.project_id: row for row in ProjectMember.objects.filter(project_id__in=ids, member=user)}
        demoted = [row for row in existing.values() if row.is_active and role != ADMIN and _last_project_admin(row)]
        if demoted:
            names = ", ".join(projects[row.project_id].identifier for row in demoted)
            return _refused(f"These projects would have no admin: {names}", status.HTTP_409_CONFLICT)

        with transaction.atomic():
            lowest = (
                ProjectUserProperty.objects.filter(
                    user=user, workspace_id__in={p.workspace_id for p in projects.values()}
                )
                .values("workspace_id")
                .annotate(low=Min("sort_order"))
            )
            low_by_workspace = {row["workspace_id"]: row["low"] for row in lowest}
            rows = []
            for project_id in ids:
                project = projects[project_id]
                row = existing.get(project_id)
                previous = {"role": row.role} if row is not None and row.is_active else None
                if row is None:
                    row = ProjectMember.objects.create(
                        project=project, workspace_id=project.workspace_id, member=user, role=role
                    )
                else:
                    row.role, row.is_active = role, True
                    row.save(update_fields=["role", "is_active", "updated_at"])
                low = low_by_workspace.get(project.workspace_id)
                ProjectUserProperty.objects.get_or_create(
                    user=user,
                    project=project,
                    defaults={
                        "workspace_id": project.workspace_id,
                        "sort_order": low - 10000 if low is not None else 65535,
                    },
                )
                if previous is None or previous["role"] != role:
                    record(
                        "project_member.added" if previous is None else "project_member.role_changed",
                        workspace_id=project.workspace_id,
                        target=row,
                        target_label=user.email,
                        before=previous,
                        after={"role": role},
                    )
                rows.append(_project_row(row))
        return Response({"projects": rows}, status=status.HTTP_200_OK)

    def patch(self, request, pk, project_id):
        member = self._active(pk, project_id)
        if member is None:
            return _missing("Project membership")
        role = _role(_body(request))
        if role is None:
            return _refused("role must be 5 (guest), 15 (member) or 20 (admin)")
        if not _fits(self._workspace_role(member.member_id, member.workspace_id), role):
            return _refused(f"role {role} does not fit their workspace role")
        if role != ADMIN and _last_project_admin(member):
            return _refused("The project would have no admin", status.HTTP_409_CONFLICT)
        previous_role, member.role = member.role, role
        member.save(update_fields=["role", "updated_at"])
        if role != previous_role:
            record(
                "project_member.role_changed",
                workspace_id=member.workspace_id,
                target=member,
                target_label=member.member.email,
                before={"role": previous_role},
                after={"role": role},
            )
        return Response(_project_row(member), status=status.HTTP_200_OK)

    def delete(self, request, pk, project_id):
        member = self._active(pk, project_id)
        if member is None:
            return _missing("Project membership")
        if _last_project_admin(member):
            return _refused("The project would have no admin", status.HTTP_409_CONFLICT)
        member.is_active = False
        member.save(update_fields=["is_active", "updated_at"])
        record(
            "project_member.removed",
            workspace_id=member.workspace_id,
            target=member,
            target_label=member.member.email,
            before={"role": member.role},
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
