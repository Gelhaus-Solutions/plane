# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The code link (E33): what a GitHub delivery does to Plane.

A branch, commit or pull request that names a work item by its identifier (``PLANE-12``; in a branch name, any
case, as the ``branch-name`` skill writes it) is linked to that item. A commit on the default branch, or a pull
request merged into it, also moves the item to Review (D28, amended by D50: the session closes it once verified).
Events of an installation no workspace has linked change nothing.
"""

import re
from datetime import timezone as dt_timezone

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from plane.db.models import (
    CodeLink,
    GithubAppInstallation,
    GithubAppRepository,
    Issue,
    Project,
)
from plane.utils import audit, bots
from plane.utils.state_groups import review_state

# An identifier is the project's letters and digits, a hyphen and the item's number, not part of a longer word
IDENTIFIER = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z][A-Za-z0-9]{0,11})-([0-9]{1,9})(?![A-Za-z0-9_])")
UPPER_IDENTIFIER = re.compile(r"(?<![A-Za-z0-9_])([A-Z][A-Z0-9]{0,11})-([0-9]{1,9})(?![A-Za-z0-9_])")
# Items in these groups never move to Review: closed work stays closed, and a triage item is not accepted yet
NO_MOVE_GROUPS = ("completed", "cancelled", "triage")
TITLE_LIMIT = 500
REF_LIMIT = 255


def extract_identifiers(text, any_case=False):
    """The ``(PROJECT, number)`` pairs a text names, upper-cased, once each, in the order they appear.

    Commit messages and pull request titles are matched in capitals only (``utf-8`` is not an item); a branch name is
    lower case by the ``branch-name`` skill, so ``any_case`` matches it too."""
    seen = []
    for match in (IDENTIFIER if any_case else UPPER_IDENTIFIER).finditer(text or ""):
        pair = (match.group(1).upper(), int(match.group(2)))
        if pair not in seen:
            seen.append(pair)
    return seen


def resolve_issues(workspace_id, pairs):
    """The work items of the workspace that ``pairs`` name; a pair no project and item answer to is dropped."""
    if not pairs:
        return []
    projects = {
        project.identifier: project.id
        for project in Project.objects.filter(
            workspace_id=workspace_id, identifier__in={identifier for identifier, _ in pairs}
        )
    }
    issues = []
    for identifier, number in pairs:
        project_id = projects.get(identifier)
        if project_id is None:
            continue
        issue = (
            Issue.issue_objects.filter(project_id=project_id, sequence_id=number)
            .select_related("state", "state__state_group", "project")
            .first()
        )
        if issue is not None:
            issues.append(issue)
    return issues


def _moment(value):
    moment = parse_datetime(value) if isinstance(value, str) else None
    if moment is None:
        return timezone.now()
    return moment if moment.tzinfo else moment.replace(tzinfo=dt_timezone.utc)


def link(issue, kind, repository, ref, *, title="", url="", state="", author="", on_default_branch=False, when=None):
    """Make or update the link of ``issue`` to one branch, commit or pull request."""
    values = {
        "workspace_id": issue.workspace_id,
        "project_id": issue.project_id,
        "title": (title or "")[:TITLE_LIMIT],
        "url": url or "",
        "state": state,
        "author": (author or "")[:REF_LIMIT],
        "occurred_at": when or timezone.now(),
    }
    row = CodeLink.objects.filter(issue=issue, kind=kind, repository=repository, ref=str(ref)[:REF_LIMIT]).first()
    if row is None:
        return CodeLink.objects.create(
            issue=issue, kind=kind, repository=repository, ref=str(ref)[:REF_LIMIT],
            on_default_branch=on_default_branch, **values,
        )  # fmt: skip
    for name, value in values.items():
        setattr(row, name, value)
    # Once it landed on the default branch it stays so; a later edit of the title does not undo that
    row.on_default_branch = row.on_default_branch or on_default_branch
    row.save()
    return row


def move_to_review(issue, reason):
    """Move the item to the project's Review state, as the workspace's own bot. Returns whether it moved."""
    state = issue.state
    if state is None or state.group in NO_MOVE_GROUPS:
        return False
    if getattr(state.state_group, "key", None) == "review":
        return False
    review = review_state(issue.project_id)
    previous = str(issue.state_id) if issue.state_id else None
    bot = bots.system_bot(issue.workspace)
    issue.state = review
    issue.save()
    # The feed, notifications and webhooks hear of it as of any state edit; the helper is the agent board's
    from plane.utils.agent_steering import _announce_state_change

    _announce_state_change(issue, previous, review, bot.user, None)
    audit.record(
        "work_item.moved_to_review",
        actor=bot.user,
        workspace_id=issue.workspace_id,
        target=issue,
        after={"state_id": str(review.id), "reason": reason},
    )
    return True


# ------------------------------------------------------------------ installations


def upsert_installation(data, workspace=None):
    """Make or update the row of an installation as GitHub describes it (``data`` is its JSON)."""
    login = (data.get("account") or {}).get("login", "")
    account_type = (data.get("account") or {}).get("type", "")
    row = GithubAppInstallation.objects.filter(installation_id=data["id"]).first()
    if row is None:
        row = GithubAppInstallation(installation_id=data["id"], workspace=workspace)
    elif workspace is not None:
        row.workspace = workspace
    row.account_login = login or row.account_login
    row.account_type = account_type or row.account_type
    row.repository_selection = data.get("repository_selection") or row.repository_selection
    suspended = data.get("suspended_at")
    row.suspended_at = _moment(suspended) if suspended else None
    row.removed_at = None
    row.save()
    return row


def upsert_repositories(installation, repositories, replace=False):
    """Record the repositories GitHub lists for the installation; with ``replace`` the ones it no longer lists leave."""
    now = timezone.now()
    seen = set()
    for item in repositories:
        seen.add(item["id"])
        row = GithubAppRepository.objects.filter(installation=installation, github_id=item["id"]).first()
        if row is None:
            row = GithubAppRepository(installation=installation, github_id=item["id"])
        row.full_name = item.get("full_name") or item.get("name", "")
        row.default_branch = item.get("default_branch") or row.default_branch or "main"
        row.is_private = bool(item.get("private", row.is_private))
        row.is_archived = bool(item.get("archived", row.is_archived))
        row.removed_at = None
        row.save()
    if replace:
        GithubAppRepository.objects.filter(installation=installation, removed_at__isnull=True).exclude(
            github_id__in=seen
        ).update(removed_at=now)
    installation.synced_at = now
    installation.save(update_fields=["synced_at", "updated_at"])


def _handle_installation(payload):
    action = payload.get("action")
    data = payload.get("installation") or {}
    if not data.get("id"):
        return "ignored"
    if action == "deleted":
        now = timezone.now()
        row = GithubAppInstallation.objects.filter(installation_id=data["id"]).first()
        if row is not None:
            row.removed_at = now
            row.save(update_fields=["removed_at", "updated_at"])
            GithubAppRepository.objects.filter(installation=row, removed_at__isnull=True).update(removed_at=now)
        return "removed"
    row = upsert_installation(data)
    if action == "suspend":
        row.suspended_at = row.suspended_at or timezone.now()
        row.save(update_fields=["suspended_at", "updated_at"])
    elif action == "unsuspend":
        row.suspended_at = None
        row.save(update_fields=["suspended_at", "updated_at"])
    if action == "created" and payload.get("repositories"):
        upsert_repositories(row, payload["repositories"])
    return action or "ignored"


def _handle_installation_repositories(payload):
    data = payload.get("installation") or {}
    if not data.get("id"):
        return "ignored"
    row = upsert_installation(data)
    upsert_repositories(row, payload.get("repositories_added") or [])
    now = timezone.now()
    removed = [item["id"] for item in payload.get("repositories_removed") or []]
    GithubAppRepository.objects.filter(installation=row, github_id__in=removed).update(removed_at=now)
    return payload.get("action") or "ignored"


# ------------------------------------------------------------------ code events


def _linked_installation(payload):
    """The workspace-linked, live installation the delivery came through, or None."""
    installation_id = (payload.get("installation") or {}).get("id")
    if not installation_id:
        return None
    return GithubAppInstallation.objects.filter(
        installation_id=installation_id,
        workspace__isnull=False,
        removed_at__isnull=True,
        suspended_at__isnull=True,
    ).first()


def _repository(payload):
    repository = payload.get("repository") or {}
    return repository.get("full_name", ""), repository.get("default_branch") or "main"


def _branch_name(ref):
    return ref[len("refs/heads/") :] if (ref or "").startswith("refs/heads/") else None


def _branch_url(repository, branch):
    return f"https://github.com/{repository}/tree/{branch}"


def _link_branch(installation, repository, branch, when, state="open"):
    issues = resolve_issues(installation.workspace_id, extract_identifiers(branch, any_case=True))
    for issue in issues:
        link(
            issue, CodeLink.Kind.BRANCH, repository, branch, title=branch, url=_branch_url(repository, branch),
            state=state, when=when,
        )  # fmt: skip
    return issues


def _handle_create(installation, payload):
    if payload.get("ref_type") != "branch":
        return "ignored"
    repository, _ = _repository(payload)
    return f"linked {len(_link_branch(installation, repository, payload.get('ref', ''), timezone.now()))}"


def _handle_delete(installation, payload):
    if payload.get("ref_type") != "branch":
        return "ignored"
    repository, _ = _repository(payload)
    updated = CodeLink.objects.filter(
        workspace_id=installation.workspace_id, kind=CodeLink.Kind.BRANCH, repository=repository, ref=payload.get("ref")
    ).update(state="deleted", updated_at=timezone.now())
    return f"deleted {updated}"


def _handle_push(installation, payload):
    repository, default_branch = _repository(payload)
    branch = _branch_name(payload.get("ref"))
    if branch is None or payload.get("deleted"):
        return "ignored"
    on_default = branch == default_branch
    linked = moved = 0
    if not on_default:
        linked += len(_link_branch(installation, repository, branch, timezone.now()))
    for commit in payload.get("commits") or []:
        if not commit.get("distinct", True):
            continue
        message = commit.get("message", "")
        when = _moment(commit.get("timestamp"))
        author = (commit.get("author") or {}).get("username") or (commit.get("author") or {}).get("name", "")
        for issue in resolve_issues(installation.workspace_id, extract_identifiers(message)):
            link(
                issue, CodeLink.Kind.COMMIT, repository, commit.get("id", ""),
                title=message.split("\n", 1)[0], url=commit.get("url", ""),
                state="merged" if on_default else "pushed", author=author, on_default_branch=on_default, when=when,
            )  # fmt: skip
            linked += 1
            if on_default and move_to_review(issue, f"Commit {commit.get('id', '')[:7]} on {default_branch}"):
                moved += 1
    return f"linked {linked}, moved {moved}"


def _pull_request_state(pull_request):
    if pull_request.get("merged"):
        return "merged"
    if pull_request.get("state") == "closed":
        return "closed"
    return "draft" if pull_request.get("draft") else "open"


def _handle_pull_request(installation, payload):
    pull_request = payload.get("pull_request") or {}
    repository, default_branch = _repository(payload)
    head = (pull_request.get("head") or {}).get("ref", "")
    base = (pull_request.get("base") or {}).get("ref", "")
    state = _pull_request_state(pull_request)
    on_default = state == "merged" and base == default_branch
    named = extract_identifiers(pull_request.get("title", ""))
    pairs = named + [pair for pair in extract_identifiers(head, any_case=True) if pair not in named]
    # Only the merge itself moves an item; an edit or a push to a merged pull request later does not
    moves = payload.get("action") == "closed" and on_default
    when = _moment(pull_request.get("merged_at") or pull_request.get("updated_at"))
    linked = moved = 0
    for issue in resolve_issues(installation.workspace_id, pairs):
        link(
            issue, CodeLink.Kind.PULL_REQUEST, repository, pull_request.get("number", ""),
            title=pull_request.get("title", ""), url=pull_request.get("html_url", ""), state=state,
            author=(pull_request.get("user") or {}).get("login", ""), on_default_branch=on_default, when=when,
        )  # fmt: skip
        linked += 1
        if moves and move_to_review(issue, f"Pull request #{pull_request.get('number')} merged into {base}"):
            moved += 1
    return f"linked {linked}, moved {moved}"


HANDLERS = {
    "create": _handle_create,
    "delete": _handle_delete,
    "push": _handle_push,
    "pull_request": _handle_pull_request,
}


def handle(event, payload):
    """Apply one delivery; and say what happened in a word. Unknown events and unlinked installations change nothing."""
    if event == "ping":
        return "pong"
    if event == "installation":
        return _handle_installation(payload)
    if event == "installation_repositories":
        return _handle_installation_repositories(payload)
    handler = HANDLERS.get(event)
    if handler is None:
        return "ignored"
    installation = _linked_installation(payload)
    if installation is None:
        return "unlinked"
    return handler(installation, payload)


def link_data(row):
    """A code link as the API and the work brief show it."""
    return {
        "id": str(row.id),
        "kind": row.kind,
        "repository": row.repository,
        "ref": row.ref,
        "title": row.title,
        "url": row.url,
        "state": row.state,
        "author": row.author,
        "on_default_branch": row.on_default_branch,
        "occurred_at": row.occurred_at,
    }
