# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Instance rules for new accounts (E03): which email domains may sign up, and the workspace a new user joins."""

import logging
import os

from plane.db.models import Workspace, WorkspaceMember
from plane.license.utils.instance_value import get_configuration_value
from plane.utils.cache import invalidate_cache_directly

logger = logging.getLogger("plane.authentication")

MEMBER = 15


def allowed_domains():
    """The email domains that may sign up, lowercased; empty when any may."""
    (raw,) = get_configuration_value(
        [{"key": "SIGNUP_ALLOWED_DOMAINS", "default": os.environ.get("SIGNUP_ALLOWED_DOMAINS", "")}]
    )
    domains = (part.strip().lstrip("@").rstrip(".").lower() for part in (raw or "").replace("\n", ",").split(","))
    return sorted({domain for domain in domains if domain})


def domain_allowed(email):
    """Whether ``email`` (already sanitized) may sign up by its domain alone."""
    domains = allowed_domains()
    return not domains or email.rsplit("@", 1)[-1] in domains


def join_default_workspace(user):
    """Make a new user a member of the instance's default workspace, when one is set and exists."""
    (slug,) = get_configuration_value(
        [{"key": "DEFAULT_WORKSPACE_SLUG", "default": os.environ.get("DEFAULT_WORKSPACE_SLUG", "")}]
    )
    slug = (slug or "").strip()
    if not slug:
        return None
    workspace = Workspace.objects.filter(slug=slug).first()
    if workspace is None:
        logger.warning("The default workspace %s does not exist", slug)
        return None
    member, created = WorkspaceMember.objects.get_or_create(workspace=workspace, member=user, defaults={"role": MEMBER})
    if created:
        invalidate_cache_directly(
            path=f"/api/workspaces/{workspace.slug}/members/", url_params=False, user=False, multiple=True
        )
    return member
