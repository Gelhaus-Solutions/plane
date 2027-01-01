# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Making a user an instance admin (E03), from God mode or the create_instance_admin command."""

from plane.license.models import InstanceAdmin
from plane.license.models.instance import ROLE_CHOICES

# The one instance admin role there is
ADMIN_ROLE = ROLE_CHOICES[0][0]


def promote(instance, user):
    """``(admin, created)``. A row an earlier demotion soft-deleted still holds the (instance, user) pair, so it is
    brought back instead of colliding with a new one."""
    admin = InstanceAdmin.all_objects.filter(instance=instance, user=user).first()
    if admin is None:
        return InstanceAdmin.objects.create(instance=instance, user=user, role=ADMIN_ROLE), True
    if admin.deleted_at is None:
        return admin, False
    # An admin added again is not the one the setup form made, whatever the row was before
    admin.deleted_at, admin.role, admin.is_setup_admin = None, ADMIN_ROLE, False
    admin.save(update_fields=["deleted_at", "role", "is_setup_admin", "updated_at"])
    return admin, True
