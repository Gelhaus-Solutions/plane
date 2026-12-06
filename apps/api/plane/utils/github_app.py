# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The GitHub App (E33, D31): the signature of a webhook delivery, and the few calls Plane makes as the App.

Settings are the instance configuration keys GITHUB_APP_ID, GITHUB_APP_SLUG, GITHUB_APP_PRIVATE_KEY and
GITHUB_APP_WEBHOOK_SECRET. The calls always go to api.github.com, with a timeout.
"""

import hashlib
import hmac
import time

import jwt
import requests

from plane.license.utils.instance_value import get_configuration_value

API = "https://api.github.com"
TIMEOUT = 15
PAGE = 100
MAX_PAGES = 50
JWT_LIFETIME = 540  # GitHub allows ten minutes
HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}


class GithubAppError(Exception):
    """The App is not set up, or GitHub refused; the message is safe to show."""


def settings():
    app_id, slug, private_key, webhook_secret = get_configuration_value(
        [
            {"key": "GITHUB_APP_ID"},
            {"key": "GITHUB_APP_SLUG"},
            {"key": "GITHUB_APP_PRIVATE_KEY"},
            {"key": "GITHUB_APP_WEBHOOK_SECRET"},
        ]
    )
    return {
        "app_id": (app_id or "").strip(),
        "slug": (slug or "").strip(),
        # A PEM kept on one line in an environment variable has \n for its line breaks
        "private_key": (private_key or "").replace("\\n", "\n").strip(),
        "webhook_secret": webhook_secret or "",
    }


def install_url():
    slug = settings()["slug"]
    return f"https://github.com/apps/{slug}/installations/new" if slug else ""


def sign(secret, body):
    """The ``X-Hub-Signature-256`` value GitHub sends for ``body``."""
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def valid_signature(secret, body, header):
    """Whether ``header`` is the signature of ``body`` under ``secret``. No secret never validates."""
    if not secret or not header:
        return False
    return hmac.compare_digest(sign(secret, body), header.strip())


def _app_token():
    config = settings()
    if not config["app_id"] or not config["private_key"]:
        raise GithubAppError("The GitHub App is not set up on this instance")
    now = int(time.time())
    try:
        return jwt.encode(
            {"iat": now - 60, "exp": now + JWT_LIFETIME, "iss": config["app_id"]},
            config["private_key"],
            algorithm="RS256",
        )
    except Exception:
        raise GithubAppError("The GitHub App's private key cannot be read")


def _call(method, path, token, **kwargs):
    try:
        response = requests.request(
            method, f"{API}{path}", headers={**HEADERS, "Authorization": f"Bearer {token}"}, timeout=TIMEOUT, **kwargs
        )
    except requests.RequestException:
        raise GithubAppError("GitHub did not answer")
    if response.status_code == 404:
        raise GithubAppError("GitHub does not know this installation")
    if response.status_code >= 400:
        raise GithubAppError(f"GitHub refused the request ({response.status_code})")
    return response.json()


def installation(installation_id):
    """The installation as GitHub has it, read as the App."""
    return _call("GET", f"/app/installations/{int(installation_id)}", _app_token())


def installation_repositories(installation_id):
    """Every repository the installation can see, across pages."""
    token = _call("POST", f"/app/installations/{int(installation_id)}/access_tokens", _app_token())["token"]
    repositories = []
    for page in range(1, MAX_PAGES + 1):
        data = _call("GET", "/installation/repositories", token, params={"per_page": PAGE, "page": page})
        batch = data.get("repositories", [])
        repositories.extend(batch)
        if len(batch) < PAGE:
            break
    return repositories
