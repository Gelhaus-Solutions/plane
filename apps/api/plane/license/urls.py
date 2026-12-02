# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.license.api.views import (
    EmailCredentialCheckEndpoint,
    InstanceUserDeactivateEndpoint,
    InstanceUserPasswordResetEndpoint,
    InstanceUserProfileEndpoint,
    InstanceUserReactivateEndpoint,
    InstanceUserSignOutEndpoint,
    InstanceAdminEndpoint,
    InstanceAdminSignInEndpoint,
    InstanceAdminSignUpEndpoint,
    InstanceConfigurationEndpoint,
    DisableEmailFeatureEndpoint,
    InstanceEndpoint,
    SignUpScreenVisitedEndpoint,
    InstanceAdminUserMeEndpoint,
    InstanceAdminSignOutEndpoint,
    InstanceAdminUserSessionEndpoint,
    InstanceWorkSpaceAvailabilityCheckEndpoint,
    InstanceWorkSpaceEndpoint,
    InstanceBotEndpoint,
    InstanceEmailDeliveryEndpoint,
)

urlpatterns = [
    path("", InstanceEndpoint.as_view(), name="instance"),
    path("admins/", InstanceAdminEndpoint.as_view(), name="instance-admins"),
    path("admins/me/", InstanceAdminUserMeEndpoint.as_view(), name="instance-admins"),
    path(
        "admins/session/",
        InstanceAdminUserSessionEndpoint.as_view(),
        name="instance-admin-session",
    ),
    path(
        "admins/sign-out/",
        InstanceAdminSignOutEndpoint.as_view(),
        name="instance-admins",
    ),
    path("admins/<uuid:pk>/", InstanceAdminEndpoint.as_view(), name="instance-admins"),
    path(
        "configurations/",
        InstanceConfigurationEndpoint.as_view(),
        name="instance-configuration",
    ),
    path(
        "configurations/disable-email-feature/",
        DisableEmailFeatureEndpoint.as_view(),
        name="disable-email-configuration",
    ),
    path(
        "admins/sign-in/",
        InstanceAdminSignInEndpoint.as_view(),
        name="instance-admin-sign-in",
    ),
    path(
        "admins/sign-up/",
        InstanceAdminSignUpEndpoint.as_view(),
        name="instance-admin-sign-in",
    ),
    path(
        "admins/sign-up-screen-visited/",
        SignUpScreenVisitedEndpoint.as_view(),
        name="instance-sign-up",
    ),
    path(
        "email-credentials-check/",
        EmailCredentialCheckEndpoint.as_view(),
        name="email-credential-check",
    ),
    path(
        "workspace-slug-check/",
        InstanceWorkSpaceAvailabilityCheckEndpoint.as_view(),
        name="instance-workspace-availability",
    ),
    path("workspaces/", InstanceWorkSpaceEndpoint.as_view(), name="instance-workspace"),
    path(
        "email-deliveries/",
        InstanceEmailDeliveryEndpoint.as_view(http_method_names=["get"]),
        name="instance-email-deliveries",
    ),
    path("bots/", InstanceBotEndpoint.as_view(http_method_names=["get"]), name="instance-bots"),
    path("bots/<uuid:pk>/", InstanceBotEndpoint.as_view(http_method_names=["patch"]), name="instance-bot"),
    path(
        "users/<uuid:pk>/profile/",
        InstanceUserProfileEndpoint.as_view(http_method_names=["patch"]),
        name="instance-user-profile",
    ),
    path(
        "users/<uuid:pk>/deactivate/",
        InstanceUserDeactivateEndpoint.as_view(http_method_names=["post"]),
        name="instance-user-deactivate",
    ),
    path(
        "users/<uuid:pk>/reactivate/",
        InstanceUserReactivateEndpoint.as_view(http_method_names=["post"]),
        name="instance-user-reactivate",
    ),
    path(
        "users/<uuid:pk>/sign-out/",
        InstanceUserSignOutEndpoint.as_view(http_method_names=["post"]),
        name="instance-user-sign-out",
    ),
    path(
        "users/<uuid:pk>/password-reset/",
        InstanceUserPasswordResetEndpoint.as_view(http_method_names=["post"]),
        name="instance-user-password-reset",
    ),
]
