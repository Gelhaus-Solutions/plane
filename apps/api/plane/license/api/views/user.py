# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""God mode: every user on the instance, filtered and searched, and one user with their workspaces, projects, sign-in
sessions and API tokens. Secrets stay out: no password, session key or token value."""

import uuid
from datetime import datetime

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import status
from rest_framework.response import Response

from plane.authentication.adapter.error import AuthenticationException
from plane.authentication.provider.credentials.magic_code import MagicCodeProvider
from plane.authentication.utils.host import base_host
from plane.authentication.utils.password import is_password_strong
from plane.authentication.views.app.password_management import generate_password_token
from plane.bgtasks.forgot_password_task import forgot_password
from plane.bgtasks.magic_link_code_task import magic_link
from plane.db.models import APIToken, Profile, ProjectMember, Session, User, WorkspaceMember
from plane.db.models.user import get_default_onboarding
from plane.license.models import Instance, InstanceAdmin
from plane.utils.audit import record
from plane.utils.url import contains_url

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

    def post(self, request):
        return _create(request)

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


def _create(request):
    """POST: a new person by email, with names; ``password`` sets theirs, ``send`` mails them ``reset_link`` (to set
    their own) or ``magic_code`` (to sign in); ``skip_onboarding`` marks the onboarding done (E03, PLANE-55)."""
    body = request.data if isinstance(request.data, dict) else {}
    unknown = set(body) - {"email", "first_name", "last_name", "display_name", "password", "send", "skip_onboarding"}
    if unknown:
        return Response({"error": f"Unknown fields: {', '.join(sorted(unknown))}"}, status=status.HTTP_400_BAD_REQUEST)
    email = str(body.get("email") or "").strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        return Response({"error": "A valid email is required"}, status=status.HTTP_400_BAD_REQUEST)
    names = {field: body.get(field, "") for field in ("first_name", "last_name", "display_name")}
    if any(not isinstance(value, str) or len(value) > 255 or contains_url(value) for value in names.values()):
        return Response(
            {"error": "Names are text of at most 255 characters, without a URL"}, status=status.HTTP_400_BAD_REQUEST
        )
    password, send = body.get("password"), body.get("send")
    if send not in (None, "reset_link", "magic_code"):
        return Response({"error": "send must be reset_link or magic_code"}, status=status.HTTP_400_BAD_REQUEST)
    if password is not None and (not isinstance(password, str) or not is_password_strong(password)):
        return Response({"error": "The password is too weak"}, status=status.HTTP_400_BAD_REQUEST)
    if User.objects.filter(email=email).exists():
        return Response({"error": "A user with this email exists"}, status=status.HTTP_409_CONFLICT)

    with transaction.atomic():
        user = User(
            email=email,
            username=uuid.uuid4().hex,
            first_name=names["first_name"].strip(),
            last_name=names["last_name"].strip(),
            display_name=names["display_name"].strip() or User.get_display_name(email),
            is_password_autoset=password is None,
        )
        user.set_password(password if password is not None else uuid.uuid4().hex)
        user.save()
        profile = Profile(user=user)
        if body.get("skip_onboarding") is True:
            profile.is_onboarded = True
            profile.onboarding_step = dict.fromkeys(get_default_onboarding(), True)
        profile.save()
        record(
            "user.created",
            target=user,
            target_label=user.email,
            after={"password_set": password is not None, "skip_onboarding": profile.is_onboarded},
        )

    sent = None
    if send == "reset_link":
        uidb64, token = generate_password_token(user=user)
        forgot_password.delay(user.first_name, user.email, uidb64, token, base_host(request=request, is_app=True))
        sent = send
    elif send == "magic_code":
        try:
            key, token = MagicCodeProvider(request=request, key=email).initiate()
            magic_link.delay(email, key, token)
            sent = send
        except AuthenticationException as error:
            return Response(
                {**_user_row(user), "sent": None, "send_error": error.get_error_dict()},
                status=status.HTTP_201_CREATED,
            )
    return Response({**_user_row(user), "sent": sent}, status=status.HTTP_201_CREATED)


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
