# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""God mode actions on one user (E03): edit their names, deactivate and reactivate them, sign them out everywhere,
and mail them a password reset link. Bots are left to the bot settings."""

import os

from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from plane.authentication.utils.host import base_host
from plane.authentication.views.app.password_management import generate_password_token
from plane.bgtasks.forgot_password_task import forgot_password
from plane.db.models import ProjectMember, Session, User, WorkspaceMember, WorkspaceMemberInvite
from plane.license.models import InstanceAdmin
from plane.license.utils.instance_value import get_configuration_value
from plane.utils.audit import record, record_changes
from plane.utils.url import contains_url

from .base import BaseAPIView

NAMES = ("first_name", "last_name", "display_name")
NAME_LIMIT = 255
ADMIN = 20


def _person(pk):
    return User.objects.filter(pk=pk, is_bot=False).first()


def _row(user):
    return {
        "id": str(user.id),
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "display_name": user.display_name,
        "is_active": user.is_active,
    }


def _missing():
    return Response({"error": "User not found"}, status=status.HTTP_404_NOT_FOUND)


def _left_without_admin(model, scope, user):
    """The user's active memberships that are the only admin among other active members."""
    others = model.objects.filter(**{scope: OuterRef(scope)}, is_active=True).exclude(member=user)
    return model.objects.filter(member=user, is_active=True, role=ADMIN).filter(
        ~Exists(others.filter(role=ADMIN)), Exists(others)
    )


class InstanceUserProfileEndpoint(BaseAPIView):
    """PATCH ``{first_name, last_name, display_name}``, any of them."""

    def patch(self, request, pk):
        user = _person(pk)
        if user is None:
            return _missing()
        body = request.data if isinstance(request.data, dict) else {}
        if not body or set(body) - set(NAMES):
            return Response({"error": "Send first_name, last_name or display_name"}, status=status.HTTP_400_BAD_REQUEST)
        changes = {}
        for field, value in body.items():
            if not isinstance(value, str) or len(value.strip()) > NAME_LIMIT or contains_url(value):
                return Response(
                    {"error": f"{field} must be text of at most {NAME_LIMIT} characters, without a URL"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            changes[field] = value.strip()
        if "display_name" in changes and not changes["display_name"]:
            return Response({"error": "display_name cannot be empty"}, status=status.HTTP_400_BAD_REQUEST)
        before = {field: getattr(user, field) for field in changes}
        for field, value in changes.items():
            setattr(user, field, value)
        user.save(update_fields=[*changes])
        record_changes("user.updated", before=before, after=changes, target=user, target_label=user.email)
        return Response(_row(user), status=status.HTTP_200_OK)


class InstanceUserDeactivateEndpoint(BaseAPIView):
    """POST: the user can no longer sign in or use their API tokens; their memberships, open invites and sign-in
    sessions end. Refused for an instance admin, and while they are the only admin of a project or workspace that has
    other members."""

    def post(self, request, pk):
        user = _person(pk)
        if user is None:
            return _missing()
        if InstanceAdmin.objects.filter(user=user).exists():
            return Response({"error": "Demote the instance admin first"}, status=status.HTTP_409_CONFLICT)
        projects = [
            row.project.identifier
            for row in _left_without_admin(ProjectMember, "project_id", user).select_related("project")
        ]
        workspaces = [
            row.workspace.slug
            for row in _left_without_admin(WorkspaceMember, "workspace_id", user).select_related("workspace")
        ]
        if projects or workspaces:
            return Response(
                {"error": "The only admin of these", "projects": projects, "workspaces": workspaces},
                status=status.HTTP_409_CONFLICT,
            )
        now = timezone.now()
        with transaction.atomic():
            ProjectMember.objects.filter(member=user, is_active=True).update(is_active=False, updated_at=now)
            WorkspaceMember.objects.filter(member=user, is_active=True).update(is_active=False, updated_at=now)
            WorkspaceMemberInvite.objects.filter(email=user.email).delete()
            Session.objects.filter(user_id=str(user.id)).delete()
            user.is_active = False
            # Marks the account as deactivated, so sign-in refuses it instead of activating it again
            user.last_logout_time = now
            user.save(update_fields=["is_active", "last_logout_time"])
            record("user.deactivated", target=user, target_label=user.email)
        return Response(_row(user), status=status.HTTP_200_OK)


class InstanceUserReactivateEndpoint(BaseAPIView):
    """POST: the user can sign in again. Memberships stay ended; add them back through the memberships endpoints."""

    def post(self, request, pk):
        user = _person(pk)
        if user is None:
            return _missing()
        if not user.is_active:
            user.is_active = True
            user.save(update_fields=["is_active"])
            record("user.reactivated", target=user, target_label=user.email)
        return Response(_row(user), status=status.HTTP_200_OK)


class InstanceUserSignOutEndpoint(BaseAPIView):
    """POST: ends every sign-in session of the user, in the app, the space and God mode."""

    def post(self, request, pk):
        user = _person(pk)
        if user is None:
            return _missing()
        ended, _ = Session.objects.filter(user_id=str(user.id)).delete()
        record("user.signed_out", target=user, target_label=user.email, after={"sessions": ended})
        return Response({"signed_out": ended}, status=status.HTTP_200_OK)


class InstanceUserPasswordResetEndpoint(BaseAPIView):
    """POST: mails the user the same reset link as "Forgot password"."""

    def post(self, request, pk):
        user = _person(pk)
        if user is None:
            return _missing()
        if not user.is_active:
            return Response({"error": "Reactivate the user first"}, status=status.HTTP_409_CONFLICT)
        (host,) = get_configuration_value([{"key": "EMAIL_HOST", "default": os.environ.get("EMAIL_HOST")}])
        if not host:
            return Response({"error": "Mail is not set up"}, status=status.HTTP_400_BAD_REQUEST)
        uidb64, token = generate_password_token(user=user)
        forgot_password.delay(user.first_name, user.email, uidb64, token, base_host(request=request, is_app=True))
        record("user.password_reset_sent", target=user, target_label=user.email)
        return Response({"sent_to": user.email}, status=status.HTTP_202_ACCEPTED)
