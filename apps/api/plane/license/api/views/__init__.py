# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from .audit import InstanceAuditEventEndpoint
from .instance import InstanceEndpoint, SignUpScreenVisitedEndpoint


from .configuration import (
    EmailCredentialCheckEndpoint,
    InstanceConfigurationEndpoint,
    DisableEmailFeatureEndpoint,
)

from .user_actions import (
    InstanceUserDeactivateEndpoint,
    InstanceUserPasswordResetEndpoint,
    InstanceUserProfileEndpoint,
    InstanceUserReactivateEndpoint,
    InstanceUserSignOutEndpoint,
)


from .admin import (
    InstanceAdminEndpoint,
    InstanceAdminSignInEndpoint,
    InstanceAdminSignUpEndpoint,
    InstanceAdminUserMeEndpoint,
    InstanceAdminSignOutEndpoint,
    InstanceAdminUserSessionEndpoint,
)


from .workspace import (
    InstanceWorkSpaceAvailabilityCheckEndpoint,
    InstanceWorkSpaceEndpoint,
)

from .membership import InstanceUserProjectEndpoint, InstanceUserWorkspaceEndpoint


from .bot import InstanceBotEndpoint
from .mail import InstanceEmailDeliveryEndpoint
from .user import InstanceUserDetailEndpoint, InstanceUserEndpoint
