"""Extract and fetch Reddit thread engagement metrics."""

from __future__ import annotations

import re
from typing import Any

import requests

from ..heat import validate_signal
from ..metrics import now_utc
from ..models import Entry
from .http import CrawlerError, request_json

REDDIT_URL_PATTERN = re.compile(
    r"reddit\.com/(?:r/[^/]+/)?comments/([A-Za-z0-9]+)",
    re.IGNORECASE,
)
REDDIT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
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


def extract_reddit_thread_id(entry: Entry) -> str | None:
    """Extract the first Reddit thread id referenced by an entry.

    Args:
        entry: Curated entry whose URL or links may reference Reddit.

    Returns:
        str | None: Thread id when present, otherwise ``None``.

    Examples:
        ```python
        thread_id = extract_reddit_thread_id(entry)
        ```
    """
    for url in _entry_urls(entry):
        match = REDDIT_URL_PATTERN.search(url)
        if match:
            return match.group(1)
    return None


def parse_reddit_payload(
    payload: Any,
    *,
    thread_url: str,
    collected_at: str | None = None,
) -> list[dict[str, Any]]:
    """Map a Reddit comment listing response to engagement signals.

    Args:
        payload: Decoded JSON listing containing the thread post as its first child.
        thread_url: Canonical Reddit thread URL stored on each signal.
        collected_at: ISO collection time; ``None`` uses the current UTC time.

    Returns:
        list[dict[str, Any]]: Score and comment-count signals.

    Examples:
        ```python
        signals = parse_reddit_payload(
            [{"data": {"children": [{"data": {"score": 4, "num_comments": 2}}]}}],
            thread_url="https://www.reddit.com/comments/abc",
        )
        ```
    """
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
        return []
    listing = payload[0].get("data")
    if not isinstance(listing, dict):
        return []
    children = listing.get("children")
    if not isinstance(children, list) or not children or not isinstance(children[0], dict):
        return []
    post = children[0].get("data")
    if not isinstance(post, dict):
        return []
    stamp = collected_at or now_utc()
    signals: list[dict[str, Any]] = []
    for key, metric in (("score", "score"), ("num_comments", "comments")):
        value = post.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            continue
        signal = {
            "source": "reddit",
            "metric": metric,
            "value": value,
            "url": thread_url,
            "collected_at": stamp,
        }
        if not validate_signal(signal):
            signals.append(signal)
    return signals


def fetch_reddit(
    entry: Entry,
    *,
    session: requests.Session | None = None,
    collected_at: str | None = None,
) -> list[dict[str, Any]]:
    """Fetch Reddit score and comments for the first linked thread.

    Args:
        entry: Curated entry with an optional Reddit thread URL.
        session: Reusable HTTP session; ``None`` creates a local session.
        collected_at: ISO collection time; ``None`` uses the current UTC time.

    Returns:
        list[dict[str, Any]]: Thread signals; blocked or non-JSON responses return an
            empty list so a refresh can continue.

    Examples:
        ```python
        signals = fetch_reddit(entry)
        ```
    """
    thread_id = extract_reddit_thread_id(entry)
    if thread_id is None:
        return []
    thread_url = f"https://www.reddit.com/comments/{thread_id}"
    try:
        payload = request_json(
            f"{thread_url}.json?limit=1",
            session=session,
            headers={"User-Agent": REDDIT_USER_AGENT},
        )
    except CrawlerError as exc:
        message = str(exc)
        if "HTTP 403" in message or "Invalid JSON" in message:
            return []
        raise
    return parse_reddit_payload(payload, thread_url=thread_url, collected_at=collected_at)
