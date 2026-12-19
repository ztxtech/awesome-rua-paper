"""Extract and fetch X/Twitter status engagement metrics."""

from __future__ import annotations

import re
from typing import Any

import requests

from ..heat import validate_signal
from ..metrics import now_utc
from ..models import Entry
from .http import request_json

X_STATUS_PATTERN = re.compile(
    r"(?:x|twitter)\.com/[A-Za-z0-9_]+/status/(\d+)",
    re.IGNORECASE,
)


def _entry_urls(entry: Entry) -> list[str]:
    """Return primary and linked URLs in deterministic order.

    Args:
        entry: Curated entry to inspect.

    Returns:
        list[str]: Primary URL followed by unique secondary links.

    Examples:
        ```python
        urls = _entry_urls(entry)
        ```
    """
    return list(dict.fromkeys([entry.url, *entry.attributable_links.values()]))


def extract_x_status_id(entry: Entry) -> str | None:
    """Extract the first X/Twitter status id referenced by an entry.

    Args:
        entry: Curated entry whose URL or links may reference a status.

    Returns:
        str | None: Numeric status id when present, otherwise ``None``.

    Examples:
        ```python
        status_id = extract_x_status_id(entry)
        ```
    """
    for url in _entry_urls(entry):
        match = X_STATUS_PATTERN.search(url)
        if match:
            return match.group(1)
    return None


def _as_count(value: Any) -> int | None:
    """Convert an API count to a non-negative integer.

    Args:
        value: Raw integer, float, or numeric string.

    Returns:
        int | None: Non-negative count, or ``None`` when the value is unusable.

    Examples:
        ```python
        count = _as_count("1,234")
        ```
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return max(int(value), 0) if value >= 0 else None
    if isinstance(value, str):
        cleaned = value.replace(",", "").strip()
        if cleaned.isdigit():
            return int(cleaned)
    return None


def parse_fxtwitter_payload(
    payload: Any,
    *,
    status_url: str,
    collected_at: str | None = None,
) -> list[dict[str, Any]]:
    """Map an FxTwitter response to X engagement signals.

    Args:
        payload: Decoded FxTwitter API mapping.
        status_url: Canonical ``x.com`` status URL stored on each signal.
        collected_at: ISO collection time; ``None`` uses the current UTC time.

    Returns:
        list[dict[str, Any]]: Likes, reposts, replies, bookmarks, and view signals.

    Examples:
        ```python
        signals = parse_fxtwitter_payload(
            {"tweet": {"likes": 10}}, status_url="https://x.com/user/status/1"
        )
        ```
    """
    if not isinstance(payload, dict):
        return []
    tweet = payload.get("tweet")
    if not isinstance(tweet, dict):
        return []
    stamp = collected_at or now_utc()
    field_map = (
        ("likes", "likes"),
        ("retweets", "reposts"),
        ("replies", "replies"),
        ("bookmarks", "bookmarks"),
        ("views", "views"),
    )
    signals: list[dict[str, Any]] = []
    for field, metric in field_map:
        count = _as_count(tweet.get(field))
        if count is None:
            continue
        signal = {
            "source": "x",
            "metric": metric,
            "value": count,
            "url": status_url,
            "collected_at": stamp,
        }
        if not validate_signal(signal):
            signals.append(signal)
    return signals


def fetch_x(
    entry: Entry,
    *,
    session: requests.Session | None = None,
    collected_at: str | None = None,
) -> list[dict[str, Any]]:
    """Fetch engagement counts for the first linked X/Twitter status.

    Args:
        entry: Curated entry with an optional X/Twitter status URL.
        session: Reusable HTTP session; ``None`` creates a local session.
        collected_at: ISO collection time; ``None`` uses the current UTC time.

    Returns:
        list[dict[str, Any]]: Status engagement signals, or an empty list without a
            status URL.

    Examples:
        ```python
        signals = fetch_x(entry)
        ```
    """
    status_id = extract_x_status_id(entry)
    if status_id is None:
        return []
    payload = request_json(f"https://api.fxtwitter.com/status/{status_id}", session=session)
    return parse_fxtwitter_payload(
        payload,
        status_url=f"https://x.com/i/status/{status_id}",
        collected_at=collected_at,
    )
