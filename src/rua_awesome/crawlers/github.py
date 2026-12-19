"""Extract and fetch GitHub repository engagement metrics."""

from __future__ import annotations

import os
import re
from typing import Any

import requests

from ..heat import validate_signal
from ..metrics import now_utc
from ..models import Entry
from .http import request_json

GITHUB_URL_PATTERN = re.compile(
    r"https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)",
    re.IGNORECASE,
)
RESERVED_OWNERS = {
    "about",
    "actions",
    "apps",
    "blog",
    "careers",
    "collections",
    "contact",
    "customer-stories",
    "enterprise",
    "events",
    "explore",
    "features",
    "join",
    "login",
    "marketplace",
    "new",
    "notifications",
    "open-source",
    "organizations",
    "orgs",
    "pricing",
    "readme",
    "resources",
    "security",
    "settings",
    "signup",
    "site",
    "solutions",
    "sponsors",
    "team",
    "topics",
    "users",
}
RESERVED_REPOS = {
    "actions",
    "archive",
    "blob",
    "commit",
    "discussions",
    "issues",
    "packages",
    "pull",
    "raw",
    "releases",
    "tree",
    "wiki",
}


def _candidate_urls(entry: Entry) -> list[str]:
    """Return entry URLs in GitHub repository preference order.

    Args:
        entry: Curated entry whose links may point to repositories.

    Returns:
        list[str]: Unique URLs ordered by code, project, primary URL, then other links.

    Examples:
        ```python
        urls = _candidate_urls(entry)
        ```
    """
    ordered: list[str] = []
    for key in ("code", "project"):
        value = entry.links.get(key)
        if value:
            ordered.append(value)
    ordered.append(entry.url)
    for key, value in entry.attributable_links.items():
        if key not in {"code", "project"} and value:
            ordered.append(value)
    return list(dict.fromkeys(ordered))


def extract_github_repositories(entry: Entry) -> list[tuple[str, str]]:
    """Find non-reserved GitHub repositories referenced by an entry.

    Args:
        entry: Curated entry to inspect.

    Returns:
        list[tuple[str, str]]: Unique owner/repository pairs in preference order.

    Examples:
        ```python
        repos = extract_github_repositories(entry)
        ```
    """
    found: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for url in _candidate_urls(entry):
        for match in GITHUB_URL_PATTERN.finditer(url):
            owner = match.group(1).rstrip(".")
            repo = match.group(2).removesuffix(".git").rstrip(".")
            key = (owner.casefold(), repo.casefold())
            if (
                owner.casefold() in RESERVED_OWNERS
                or repo.casefold() in RESERVED_REPOS
                or key in seen
            ):
                continue
            seen.add(key)
            found.append((owner, repo))
    return found


def parse_github_payload(
    payload: Any,
    *,
    repo_url: str,
    collected_at: str | None = None,
) -> list[dict[str, Any]]:
    """Map a GitHub repository API response to heat signals.

    Args:
        payload: Decoded GitHub repository API mapping.
        repo_url: Canonical repository page URL stored on each signal.
        collected_at: ISO collection time; ``None`` uses the current UTC time.

    Returns:
        list[dict[str, Any]]: Star and fork signals supported by the repository schema.

    Examples:
        ```python
        signals = parse_github_payload({"stargazers_count": 10}, repo_url="https://github.com/a/b")
        ```
    """
    if not isinstance(payload, dict):
        return []
    stamp = collected_at or now_utc()
    signals: list[dict[str, Any]] = []
    for key, metric in (("stargazers_count", "stars"), ("forks_count", "forks")):
        value = payload.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            continue
        signal = {
            "source": "github",
            "metric": metric,
            "value": value,
            "url": repo_url,
            "collected_at": stamp,
        }
        if not validate_signal(signal):
            signals.append(signal)
    return signals


def fetch_github(
    entry: Entry,
    *,
    session: requests.Session | None = None,
    collected_at: str | None = None,
) -> list[dict[str, Any]]:
    """Fetch GitHub stars and forks for an entry's preferred repository.

    Args:
        entry: Curated entry with an optional GitHub repository link.
        session: Reusable HTTP session; ``None`` creates a local session.
        collected_at: ISO collection time; ``None`` uses the current UTC time.

    Returns:
        list[dict[str, Any]]: Repository engagement signals, or an empty list when no
            valid repository URL is present.

    Examples:
        ```python
        signals = fetch_github(entry)
        ```
    """
    repositories = extract_github_repositories(entry)
    if not repositories:
        return []
    owner, repo = repositories[0]
    repo_url = f"https://github.com/{owner}/{repo}"
    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload = request_json(
        f"https://api.github.com/repos/{owner}/{repo}",
        session=session,
        headers=headers,
    )
    return parse_github_payload(payload, repo_url=repo_url, collected_at=collected_at)
