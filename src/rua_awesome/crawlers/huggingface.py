"""Extract and fetch Hugging Face repository engagement metrics."""

from __future__ import annotations

import os
import re
from typing import Any

import requests

from ..heat import validate_signal
from ..metrics import now_utc
from ..models import Entry
from .http import request_json

HUGGINGFACE_PATTERN = re.compile(
    r"huggingface\.co/(models|datasets)/([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?)",
    re.IGNORECASE,
)


def _candidate_urls(entry: Entry) -> list[str]:
    """Return Hugging Face candidate URLs in repository-kind preference order.

    Args:
        entry: Curated entry whose links or primary URL may reference Hugging Face.

    Returns:
        list[str]: Unique URLs ordered by weights, dataset, model, primary URL, then
            remaining links.

    Examples:
        ```python
        urls = _candidate_urls(entry)
        ```
    """
    values: list[str] = []
    for key in ("weights", "dataset", "model"):
        value = entry.links.get(key)
        if value:
            values.append(value)
    values.append(entry.url)
    for key, value in entry.attributable_links.items():
        if key not in {"weights", "dataset", "model"} and value:
            values.append(value)
    return list(dict.fromkeys(values))


def extract_huggingface_repositories(
    entry: Entry,
) -> list[tuple[str, str, str]]:
    """Find Hugging Face model and dataset repositories referenced by an entry.

    Args:
        entry: Curated entry to inspect.

    Returns:
        list[tuple[str, str, str]]: Unique ``(kind, repo, url)`` tuples in preference
            order, where kind is ``models`` or ``datasets``.

    Examples:
        ```python
        repositories = extract_huggingface_repositories(entry)
        ```
    """
    found: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str]] = set()
    for url in _candidate_urls(entry):
        match = HUGGINGFACE_PATTERN.search(url)
        if not match:
            continue
        kind = match.group(1).lower()
        repo = match.group(2).removesuffix(".git").rstrip(".")
        key = (kind, repo.casefold())
        if key in seen:
            continue
        seen.add(key)
        found.append((kind, repo, f"https://huggingface.co/{kind}/{repo}"))
    return found


def parse_huggingface_payload(
    payload: Any,
    *,
    repo_url: str,
    collected_at: str | None = None,
) -> list[dict[str, Any]]:
    """Map a Hugging Face repository API response to engagement signals.

    Args:
        payload: Decoded Hugging Face API mapping.
        repo_url: Canonical repository URL stored on each signal.
        collected_at: ISO collection time; ``None`` uses the current UTC time.

    Returns:
        list[dict[str, Any]]: Likes and downloads signals for fields present in the
            response.

    Examples:
        ```python
        signals = parse_huggingface_payload(
            {"likes": 4, "downloads": 20},
            repo_url="https://huggingface.co/models/owner/model",
        )
        ```
    """
    if not isinstance(payload, dict):
        return []
    stamp = collected_at or now_utc()
    signals: list[dict[str, Any]] = []
    for field, metric in (("likes", "likes"), ("downloads", "downloads")):
        if field not in payload:
            continue
        value = payload[field]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            continue
        signal = {
            "source": "huggingface",
            "metric": metric,
            "value": value,
            "url": repo_url,
            "collected_at": stamp,
        }
        if not validate_signal(signal):
            signals.append(signal)
    return signals


def fetch_huggingface(
    entry: Entry,
    *,
    session: requests.Session | None = None,
    collected_at: str | None = None,
) -> list[dict[str, Any]]:
    """Fetch likes and downloads for the preferred Hugging Face repository.

    Args:
        entry: Curated entry with an optional Hugging Face model or dataset link.
        session: Reusable HTTP session; ``None`` creates a local session.
        collected_at: ISO collection time; ``None`` uses the current UTC time.

    Returns:
        list[dict[str, Any]]: Repository engagement signals, or an empty list when no
            repository URL is present.

    Examples:
        ```python
        signals = fetch_huggingface(entry)
        ```
    """
    repositories = extract_huggingface_repositories(entry)
    if not repositories:
        return []
    kind, repo, repo_url = repositories[0]
    headers: dict[str, str] = {}
    token = os.environ.get("HF_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload = request_json(
        f"https://huggingface.co/api/{kind}/{repo}",
        session=session,
        headers=headers or None,
    )
    return parse_huggingface_payload(payload, repo_url=repo_url, collected_at=collected_at)
