# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Python imports
import os

# The GitHub App of the code link (E33, D31)
github_app_config_variables = [
    {
        "key": "GITHUB_APP_ID",
        "value": os.environ.get("GITHUB_APP_ID", ""),
        "category": "GITHUB_APP",
        "is_encrypted": False,
    },
    {
        "key": "GITHUB_APP_SLUG",
        "value": os.environ.get("GITHUB_APP_SLUG", ""),
        "category": "GITHUB_APP",
        "is_encrypted": False,
    },
    {
        "key": "GITHUB_APP_PRIVATE_KEY",
        "value": os.environ.get("GITHUB_APP_PRIVATE_KEY", ""),
        "category": "GITHUB_APP",
        "is_encrypted": True,
    },
    {
        "key": "GITHUB_APP_WEBHOOK_SECRET",
        "value": os.environ.get("GITHUB_APP_WEBHOOK_SECRET", ""),
        "category": "GITHUB_APP",
        "is_encrypted": True,
    },
]

extended_config_variables = [*github_app_config_variables]
