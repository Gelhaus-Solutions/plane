# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Invitations to a workspace or a project work for ``INVITE_LIFETIME`` after they were sent. Sending one again makes a
new invitation, with a new link."""

from datetime import timedelta

from django.utils import timezone

INVITE_LIFETIME = timedelta(days=7)
INVITE_EXPIRED = "This invitation has expired. Ask an admin to send it again."


def invite_expired(invite):
    return invite.created_at <= timezone.now() - INVITE_LIFETIME


def open_invites(invites):
    """The invitations of a queryset that have not expired."""
    return invites.filter(created_at__gt=timezone.now() - INVITE_LIFETIME)


def expired_invites(invites):
    return invites.filter(created_at__lte=timezone.now() - INVITE_LIFETIME)
