"""Find Hacker News discussions and collect their engagement signals."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

import requests

from ..heat import validate_signal
from ..metrics import now_utc
from ..models import Entry, normalize_url
from .http import request_json

HN_ITEM_PATTERN = re.compile(r"news\.ycombinator\.com/item\?id=(\d+)", re.IGNORECASE)
TOKEN_PATTERN = re.compile(r"[a-z0-9]+")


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


def extract_hn_item_id(entry: Entry) -> str | None:
    """Extract the first Hacker News item id from an entry.

    Args:
        entry: Curated entry whose URL or links may reference Hacker News.

    Returns:
        str | None: Numeric item id when present, otherwise ``None``.

    Examples:
        ```python
        item_id = extract_hn_item_id(entry)
        ```
    """
    for url in _entry_urls(entry):
        match = HN_ITEM_PATTERN.search(url)
        if match:
            return match.group(1)
    return None


def _title_tokens(text: str) -> set[str]:
    """Tokenize text for approximate title matching.

    Args:
        text: Candidate title or query text.

    Returns:
        set[str]: Lowercase ASCII alphanumeric tokens.

    Examples:
        ```python
        tokens = _title_tokens("Robot-use agents")
        ```
    """
    return set(TOKEN_PATTERN.findall(text.casefold()))


def title_jaccard(first: str, second: str) -> float:
    """Measure title similarity with alphanumeric token Jaccard overlap.

    Args:
        first: First title string.
        second: Second title string.

    Returns:
        float: Jaccard similarity in the closed interval from 0 to 1.

    Examples:
        ```python
        similarity = title_jaccard("Robot agents", "Robot agents")
        ```
    """
    left = _title_tokens(first)
    right = _title_tokens(second)
    if not left and not right:
        return 0.0
    return len(left & right) / len(left | right)


def _hit_rank(item: tuple[float, int, dict[str, Any]]) -> tuple[float, int]:
    """Rank a qualified HN hit by points and deterministic input order.

    Args:
        item: Points, negated input index, and hit mapping.

    Returns:
        tuple[float, int]: Sortable points and tie-breaker.

    Examples:
        ```python
        rank = _hit_rank((10.0, 0, {"objectID": "1"}))
        ```
    """
    return (item[0], item[1])


def select_hn_story(
    hits: Any,
    *,
    entry_url: str,
    entry_title: str,
) -> dict[str, Any] | None:
    """Choose the best matching Hacker News search hit.

    Args:
        hits: Decoded ``hits`` list from Algolia search.
        entry_url: Normalized comparison URL for the curated entry.
        entry_title: Curated title used for Jaccard matching.

    Returns:
        dict[str, Any] | None: Highest-point qualifying hit, or ``None``.

    Examples:
        ```python
        story = select_hn_story([], entry_url="https://example.com", entry_title="Example")
        ```
    """
    if not isinstance(hits, list):
        return None
    target_url = normalize_url(entry_url)
    qualifying: list[tuple[float, int, dict[str, Any]]] = []
    for index, hit in enumerate(hits):
        if not isinstance(hit, dict):
            continue
        hit_url = hit.get("url") or hit.get("story_url")
        url_matches = isinstance(hit_url, str) and normalize_url(hit_url) == target_url
        title = hit.get("title") or hit.get("story_title") or ""
        title_matches = title_jaccard(entry_title, str(title)) >= 0.6
        if not (url_matches or title_matches):
            continue
        points = hit.get("points")
        numeric_points = float(points) if isinstance(points, (int, float)) else 0.0
        qualifying.append((numeric_points, -index, hit))
    if not qualifying:
        return None
    return max(qualifying, key=_hit_rank)[2]


def parse_hn_payload(
    payload: Any,
    *,
    item_url: str,
    collected_at: str | None = None,
) -> list[dict[str, Any]]:
    """Map an Algolia item or search hit to Hacker News signals.

    Args:
        payload: Decoded Algolia item or search hit mapping.
        item_url: Canonical Hacker News discussion URL.
        collected_at: ISO collection time; ``None`` uses the current UTC time.

    Returns:
        list[dict[str, Any]]: Points and comment-count signals.

    Examples:
        ```python
        signals = parse_hn_payload({"points": 10}, item_url="https://news.ycombinator.com/item?id=1")
        ```
    """
    if not isinstance(payload, dict):
        return []
    stamp = collected_at or now_utc()
    points = payload.get("points", 0)
    if isinstance(points, bool) or not isinstance(points, (int, float)):
        points = 0
    children = payload.get("children")
    comments = payload.get("num_comments")
    if not isinstance(comments, (int, float)) or isinstance(comments, bool):
        comments = len(children) if isinstance(children, list) else 0
    signals: list[dict[str, Any]] = []
    for metric, value in (("points", points), ("comments", comments)):
        signal = {
            "source": "hacker_news",
            "metric": metric,
            "value": value,
            "url": item_url,
            "collected_at": stamp,
        }
        if not validate_signal(signal):
            signals.append(signal)
    return signals


def fetch_hackernews(
    entry: Entry,
    *,
    session: requests.Session | None = None,
    collected_at: str | None = None,
) -> list[dict[str, Any]]:
    """Fetch Hacker News points and comments for a linked discussion.

    Args:
        entry: Curated entry with a direct HN link or matching story title.
        session: Reusable HTTP session; ``None`` creates a local session.
        collected_at: ISO collection time; ``None`` uses the current UTC time.

    Returns:
        list[dict[str, Any]]: Hacker News signals, or an empty list without a match.

    Examples:
        ```python
        signals = fetch_hackernews(entry)
        ```
    """
    item_id = extract_hn_item_id(entry)
    if item_id is not None:
        payload = request_json(
            f"https://hn.algolia.com/api/v1/items/{item_id}",
            session=session,
        )
        item_url = f"https://news.ycombinator.com/item?id={item_id}"
        return parse_hn_payload(payload, item_url=item_url, collected_at=collected_at)

    query = quote(entry.title, safe="")
    search_url = (
        "https://hn.algolia.com/api/v1/search"
        f"?query={query}&tags=story&hitsPerPage=5"
    )
    payload = request_json(search_url, session=session)
    hits = payload.get("hits") if isinstance(payload, dict) else None
    hit = select_hn_story(hits, entry_url=entry.url, entry_title=entry.title)
    if hit is None:
        return []
    hit_id = str(hit.get("objectID", ""))
    if not hit_id:
        return []
    item_url = f"https://news.ycombinator.com/item?id={hit_id}"
    return parse_hn_payload(hit, item_url=item_url, collected_at=collected_at)
