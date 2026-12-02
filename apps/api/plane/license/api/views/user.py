# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""God mode: every user on the instance, filtered and searched, and one user with their workspaces, projects, sign-in
sessions and API tokens. Secrets stay out: no password, session key or token value."""

from datetime import datetime

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import status
from rest_framework.response import Response

from plane.db.models import APIToken, ProjectMember, Session, User, WorkspaceMember
from plane.license.models import Instance, InstanceAdmin

from .base import BaseAPIView

ORDERS = {
    "display_name": ("display_name", "email"),
    "email": ("email",),
    "joined": ("date_joined",),
    "-joined": ("-date_joined",),
    "last_sign_in": ("last_login_time",),
    "-last_sign_in": ("-last_login_time",),
}


def _moment(value):
    """An ISO date or date-time from a query parameter; a date means its start."""
    if not value:
        return None
    moment = parse_datetime(value)
    if moment is None:
        day = parse_date(value)
        if day is None:
            raise ValueError(value)
        moment = datetime(day.year, day.month, day.day)
    return timezone.make_aware(moment) if timezone.is_naive(moment) else moment


def _admins():
    return InstanceAdmin.objects.filter(instance=Instance.objects.first(), role__gte=15)


def _user_row(user):
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "avatar_url": user.avatar_url,
        "is_active": user.is_active,
        "is_bot": user.is_bot,
        "bot_type": user.bot_type,
        "is_instance_admin": bool(getattr(user, "is_instance_admin", False)),
        "date_joined": user.date_joined,
        "last_sign_in": user.last_login_time,
        "last_sign_in_medium": user.last_login_medium if user.last_login_time else None,
        "last_active": user.last_active,
    }


class InstanceUserEndpoint(BaseAPIView):
    """GET ?search= &status=active|inactive &kind=person|bot &instance_admin=true|false &signed_in_after=
    &signed_in_before= &never_signed_in=true &order_by=display_name|email|joined|-joined|last_sign_in|-last_sign_in,
    paged."""

    def get(self, request):
        users = User.objects.annotate(is_instance_admin=Exists(_admins().filter(user=OuterRef("pk"))))
        search = request.GET.get("search", "").strip()
        if search:
            users = users.filter(
                Q(email__icontains=search)
                | Q(display_name__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
            )
        filters = {
            "status": {"active": Q(is_active=True), "inactive": Q(is_active=False)},
            "kind": {"person": Q(is_bot=False), "bot": Q(is_bot=True)},
            "instance_admin": {"true": Q(is_instance_admin=True), "false": Q(is_instance_admin=False)},
        }
        for name, choices in filters.items():
            value = request.GET.get(name)
            if value is None or value == "":
                continue
            if value not in choices:
                return Response({name: f"Use one of: {', '.join(choices)}"}, status=status.HTTP_400_BAD_REQUEST)
            users = users.filter(choices[value])
        try:
            after, before = _moment(request.GET.get("signed_in_after")), _moment(request.GET.get("signed_in_before"))
        except ValueError as error:
            return Response({"error": f"Not a date: {error}"}, status=status.HTTP_400_BAD_REQUEST)
        if after:
            users = users.filter(last_login_time__gte=after)
        if before:
            users = users.filter(last_login_time__lt=before)
        if request.GET.get("never_signed_in") == "true":
            users = users.filter(last_login_time__isnull=True)
        order = ORDERS.get(request.GET.get("order_by", "display_name"), ORDERS["display_name"])
        return self.paginate(
            request=request,
            queryset=users.order_by(*order, "id"),
            on_results=lambda rows: [_user_row(user) for user in rows],
            default_per_page=50,
            max_per_page=100,
        )


class InstanceUserDetailEndpoint(BaseAPIView):
    def get(self, request, pk):
        user = (
            User.objects.annotate(is_instance_admin=Exists(_admins().filter(user=OuterRef("pk")))).filter(pk=pk).first()
        )
        if user is None:
            return Response({"error": "User not found"}, status=status.HTTP_404_NOT_FOUND)
        workspaces = WorkspaceMember.objects.filter(member=user).select_related("workspace").order_by("workspace__name")
        projects = (
            ProjectMember.objects.filter(member=user)
            .select_related("project", "workspace")
            .order_by("workspace__slug", "project__name")
        )
        sessions = Session.objects.filter(user_id=str(user.id), expire_date__gt=timezone.now()).order_by("-expire_date")
        tokens = APIToken.objects.filter(user=user, is_active=True).select_related("workspace", "agent_session")
        return Response(
            {
                **_user_row(user),
                "workspaces": [
                    {
                        "id": str(row.workspace_id),
                        "slug": row.workspace.slug,
                        "name": row.workspace.name,
                        "role": row.role,
                        "is_active": row.is_active,
                    }
                    for row in workspaces
                ],
                "projects": [
                    {
                        "id": str(row.project_id),
                        "identifier": row.project.identifier,
                        "name": row.project.name,
                        "workspace_slug": row.workspace.slug,
                        "role": row.role,
                        "is_active": row.is_active,
                    }
                    for row in projects
                ],
                "sessions": [{"device_info": row.device_info, "expires_at": row.expire_date} for row in sessions],
                "tokens": [
                    {
                        "id": str(token.id),
                        "label": token.label,
                        "workspace_slug": token.workspace.slug if token.workspace_id else None,
                        "access": token.access,
                        "agent_session": token.agent_session.name if token.agent_session_id else None,
                        "last_used": token.last_used,
                        "expires_at": token.expired_at,
                        "created_at": token.created_at,
                    }
                    for token in tokens
                ],
            },
            status=status.HTTP_200_OK,
        )
