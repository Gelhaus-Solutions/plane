# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The code link's endpoints (E33): GitHub's signed deliveries, the workspace's installations and repositories,
the code on an item, and the drift digest."""

import json

from django.core.exceptions import PermissionDenied, RequestDataTooBig
from django.db import IntegrityError
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.app.permissions import ROLE, ProjectEntityPermission, allow_permission
from plane.app.permissions.base import issue_hidden_from_guest
from plane.bgtasks.code_link_task import process_github_event
from plane.db.models import (
    CodeLink,
    CodeLinkDigest,
    GithubAppInstallation,
    GithubAppRepository,
    GithubWebhookDelivery,
    Issue,
    Workspace,
)
from plane.utils import audit, code_link, github_app
from plane.utils.agent_board import visible_project_ids
from plane.utils.github_app import GithubAppError

from .base import BaseAPIView


class GithubWebhookEndpoint(APIView):
    """GitHub's deliveries. Nobody signs in here: the signature of the body, made with the App's webhook secret,
    is the only credential."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        secret = github_app.settings()["webhook_secret"]
        if not secret:
            return Response({"error": "The GitHub App is not set up"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        try:
            body = request.body
        except RequestDataTooBig:
            return Response({"error": "Too large"}, status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
        if not github_app.valid_signature(secret, body, request.headers.get("X-Hub-Signature-256", "")):
            return Response({"error": "Invalid signature"}, status=status.HTTP_401_UNAUTHORIZED)
        event = request.headers.get("X-GitHub-Event", "")
        delivery_id = request.headers.get("X-GitHub-Delivery", "")
        try:
            payload = json.loads(body)
        except ValueError:
            payload = None
        if not event or not delivery_id or not isinstance(payload, dict):
            return Response({"error": "Not a GitHub delivery"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            GithubWebhookDelivery.objects.create(delivery_id=delivery_id[:64], event=event[:64])
        except IntegrityError:
            return Response({"status": "duplicate"}, status=status.HTTP_200_OK)
        process_github_event.delay(event, payload)
        return Response({"status": "accepted"}, status=status.HTTP_202_ACCEPTED)


def installation_data(installation):
    return {
        "id": str(installation.id),
        "installation_id": installation.installation_id,
        "account_login": installation.account_login,
        "account_type": installation.account_type,
        "repository_selection": installation.repository_selection,
        "suspended": installation.suspended_at is not None,
        "repositories": installation.repositories.filter(removed_at__isnull=True).count(),
        "synced_at": installation.synced_at,
    }


def repository_data(repository):
    return {
        "id": str(repository.id),
        "full_name": repository.full_name,
        "default_branch": repository.default_branch,
        "is_private": repository.is_private,
        "is_archived": repository.is_archived,
        "installation": str(repository.installation_id),
    }


def _linked(slug):
    return GithubAppInstallation.objects.filter(workspace__slug=slug, removed_at__isnull=True)


class GithubAppEndpoint(BaseAPIView):
    """Whether the App is set up, where to install it, and the installations this workspace has linked."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST], level="WORKSPACE")
    def get(self, request, slug):
        config = github_app.settings()
        return Response(
            {
                "configured": bool(config["app_id"] and config["private_key"] and config["webhook_secret"]),
                "install_url": github_app.install_url(),
                "installations": [installation_data(row) for row in _linked(slug)],
            }
        )

    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def post(self, request, slug):
        """Link the installation GitHub sent the browser back with (``installation_id`` of the setup URL)."""
        try:
            installation_id = int(request.data.get("installation_id"))
        except (TypeError, ValueError):
            return Response({"error": "installation_id is required"}, status=status.HTTP_400_BAD_REQUEST)
        workspace = Workspace.objects.get(slug=slug)
        existing = GithubAppInstallation.objects.filter(installation_id=installation_id).first()
        if existing is not None and existing.workspace_id not in (None, workspace.id) and existing.removed_at is None:
            return Response({"error": "This installation serves another workspace"}, status=status.HTTP_409_CONFLICT)
        try:
            data = github_app.installation(installation_id)
            repositories = github_app.installation_repositories(installation_id)
        except GithubAppError as error:
            return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        row = code_link.upsert_installation(data, workspace=workspace)
        code_link.upsert_repositories(row, repositories, replace=True)
        audit.record(
            "github_app.installation_linked",
            workspace_id=workspace.id,
            target=row,
            target_label=row.account_login,
            after={"installation_id": installation_id},
        )
        return Response(installation_data(row), status=status.HTTP_201_CREATED)


class GithubAppInstallationEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def post(self, request, slug, pk):
        """Read the installation's repositories from GitHub again."""
        row = _linked(slug).filter(pk=pk).first()
        if row is None:
            return Response({"error": "Installation not found"}, status=status.HTTP_404_NOT_FOUND)
        try:
            repositories = github_app.installation_repositories(row.installation_id)
        except GithubAppError as error:
            return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        code_link.upsert_repositories(row, repositories, replace=True)
        return Response(installation_data(row))

    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def delete(self, request, slug, pk):
        """Let this workspace go of the installation; GitHub's side stays until the App is uninstalled there."""
        row = _linked(slug).filter(pk=pk).first()
        if row is None:
            return Response({"error": "Installation not found"}, status=status.HTTP_404_NOT_FOUND)
        workspace_id = row.workspace_id
        row.workspace = None
        row.save(update_fields=["workspace", "updated_at"])
        audit.record(
            "github_app.installation_unlinked",
            workspace_id=workspace_id,
            target=row,
            target_label=row.account_login,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class GithubAppRepositoryEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST], level="WORKSPACE")
    def get(self, request, slug):
        rows = GithubAppRepository.objects.filter(
            installation__in=_linked(slug), removed_at__isnull=True
        ).select_related("installation")
        return Response([repository_data(row) for row in rows])


class CodeLinkDriftEndpoint(BaseAPIView):
    """The latest drift digest of the workspace (E33)."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def get(self, request, slug):
        digest = CodeLinkDigest.objects.filter(workspace__slug=slug).order_by("-day").first()
        if digest is None:
            return Response({"day": None, "stale": [], "merged_open": []})
        # Stored once per workspace; each reader gets the projects they see in full
        seen = {
            str(pk)
            for pk in Issue.issue_objects.filter(
                pk__in=[entry["id"] for entry in digest.stale + digest.merged_open],
                project_id__in=visible_project_ids(request.user, slug),
            ).values_list("pk", flat=True)
        }
        stale, merged_open = (
            [entry for entry in entries if entry["id"] in seen] for entries in (digest.stale, digest.merged_open)
        )
        return Response({"day": digest.day, "stale": stale, "merged_open": merged_open})


class IssueCodeLinkEndpoint(BaseAPIView):
    """The branches, commits and pull requests that name a work item."""

    permission_classes = [ProjectEntityPermission]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        # A restricted guest may only reach sub-resources of issues they created.
        if issue_hidden_from_guest(request, kwargs["slug"], kwargs["project_id"], kwargs["issue_id"]):
            raise PermissionDenied("You are not allowed to view this issue")

    def get(self, request, slug, project_id, issue_id):
        issue = Issue.issue_objects.filter(pk=issue_id, workspace__slug=slug, project_id=project_id).first()
        if issue is None:
            return Response({"error": "Work item not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response([code_link.link_data(row) for row in CodeLink.objects.filter(issue=issue)])
