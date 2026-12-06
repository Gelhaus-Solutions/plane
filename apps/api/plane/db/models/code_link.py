# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The code link (E33): the GitHub App's installations and repositories, and the branches, commits and pull requests
that name a work item."""

import uuid

from django.db import models
from django.db.models import Q

from .base import BaseModel


class GithubAppInstallation(BaseModel):
    """The GitHub App installed on an account (D31), linked to the workspace it serves. ``workspace`` stays empty until
    a workspace admin links the installation, and events of an unlinked installation change nothing."""

    workspace = models.ForeignKey(
        "db.Workspace", on_delete=models.CASCADE, null=True, blank=True, related_name="github_app_installations"
    )
    installation_id = models.BigIntegerField()
    account_login = models.CharField(max_length=255)
    account_type = models.CharField(max_length=32, blank=True)
    # "all" or "selected": whether the installation sees every repository of the account
    repository_selection = models.CharField(max_length=16, blank=True)
    suspended_at = models.DateTimeField(null=True, blank=True)
    removed_at = models.DateTimeField(null=True, blank=True)
    synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "GitHub App Installation"
        verbose_name_plural = "GitHub App Installations"
        db_table = "github_app_installations"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["installation_id"],
                condition=Q(deleted_at__isnull=True),
                name="github_app_installation_unique_id",
            )
        ]

    def __str__(self):
        return f"{self.account_login} ({self.installation_id})"


class GithubAppRepository(BaseModel):
    """A repository the installation can see. ``removed_at`` is set when it leaves the installation."""

    installation = models.ForeignKey(GithubAppInstallation, on_delete=models.CASCADE, related_name="repositories")
    github_id = models.BigIntegerField()
    full_name = models.CharField(max_length=500)
    default_branch = models.CharField(max_length=255, default="main")
    is_private = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "GitHub App Repository"
        verbose_name_plural = "GitHub App Repositories"
        db_table = "github_app_repositories"
        ordering = ("full_name",)
        constraints = [
            models.UniqueConstraint(
                fields=["installation", "github_id"],
                condition=Q(deleted_at__isnull=True),
                name="github_app_repository_unique_id",
            )
        ]

    def __str__(self):
        return self.full_name


class CodeLink(BaseModel):
    """A branch, commit or pull request of a repository that names a work item. One row per thing and item, so a
    repeated delivery changes the row instead of adding one."""

    class Kind(models.TextChoices):
        BRANCH = "branch", "Branch"
        COMMIT = "commit", "Commit"
        PULL_REQUEST = "pull_request", "Pull request"

    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="code_links")
    project = models.ForeignKey("db.Project", on_delete=models.CASCADE, related_name="code_links")
    issue = models.ForeignKey("db.Issue", on_delete=models.CASCADE, related_name="code_links")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    repository = models.CharField(max_length=500)
    # The branch name, the commit's sha, or the pull request's number
    ref = models.CharField(max_length=255)
    title = models.CharField(max_length=500, blank=True)
    url = models.TextField(blank=True)
    # A pull request: open, draft, closed or merged. A branch: open or deleted. A commit: pushed or merged
    state = models.CharField(max_length=16, blank=True)
    author = models.CharField(max_length=255, blank=True)
    # Whether the commit or merge landed on the repository's default branch: what the move to Review and the drift
    # digest read
    on_default_branch = models.BooleanField(default=False)
    occurred_at = models.DateTimeField()

    class Meta:
        verbose_name = "Code Link"
        verbose_name_plural = "Code Links"
        db_table = "code_links"
        ordering = ("-occurred_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["issue", "kind", "repository", "ref"],
                condition=Q(deleted_at__isnull=True),
                name="code_link_unique_per_item",
            )
        ]
        indexes = [models.Index(fields=["issue", "occurred_at"], name="code_link_issue_idx")]

    def __str__(self):
        return f"{self.kind} {self.repository}@{self.ref}"


class GithubWebhookDelivery(models.Model):
    """A delivery GitHub made, by its id, so a redelivery is answered and not done twice."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    delivery_id = models.CharField(max_length=64, unique=True)
    event = models.CharField(max_length=64)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "GitHub Webhook Delivery"
        verbose_name_plural = "GitHub Webhook Deliveries"
        db_table = "github_webhook_deliveries"
        ordering = ("-received_at",)


class CodeLinkDigest(BaseModel):
    """The day's drift of one workspace (E33): started items gone quiet, and items merged in code but still open."""

    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="code_link_digests")
    day = models.DateField()
    stale = models.JSONField(default=list)
    merged_open = models.JSONField(default=list)

    class Meta:
        verbose_name = "Code Link Digest"
        verbose_name_plural = "Code Link Digests"
        db_table = "code_link_digests"
        ordering = ("-day",)
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "day"], condition=Q(deleted_at__isnull=True), name="code_link_digest_per_day"
            )
        ]

    def __str__(self):
        return f"{self.workspace_id} {self.day}"
