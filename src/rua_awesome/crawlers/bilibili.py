"""Extract and fetch Bilibili video engagement metrics."""

from __future__ import annotations

import re
from typing import Any

import requests

from ..heat import validate_signal
from ..metrics import now_utc
from ..models import Entry
from .http import request_json

BILIBILI_ID_PATTERN = re.compile(r"bilibili\.com/video/(BV[0-9A-Za-z]+)", re.IGNORECASE)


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


def extract_bilibili_id(entry: Entry) -> str | None:
    """Extract the first Bilibili BV identifier from an entry.

    Args:
        entry: Curated entry whose URL or links may reference Bilibili.

    Returns:
        str | None: BV identifier when present, otherwise ``None``.

    Examples:
        ```python
        bvid = extract_bilibili_id(entry)
        ```
    """
    for url in _entry_urls(entry):
        match = BILIBILI_ID_PATTERN.search(url)
        if match:
            return match.group(1)
    return None


def parse_bilibili_payload(
    payload: Any,
    *,
    video_url: str,
    collected_at: str | None = None,
) -> list[dict[str, Any]]:
    """Map a Bilibili video API response to engagement signals.

    Args:
        payload: Decoded Bilibili ``x/web-interface/view`` JSON mapping.
        video_url: Canonical Bilibili video URL stored on each signal.
        collected_at: ISO collection time; ``None`` uses the current UTC time.

    Returns:
        list[dict[str, Any]]: View, like, and comment signals when available.

    Examples:
        ```python
        signals = parse_bilibili_payload(
            {"data": {"stat": {"view": 10}}},
            video_url="https://www.bilibili.com/video/BV1xx411c7mD",
        )
        ```
    """
    if not isinstance(payload, dict) or payload.get("code", 0) != 0:
        return []
    data = payload.get("data")
    stat = data.get("stat") if isinstance(data, dict) else None
    if not isinstance(stat, dict):
        return []
    stamp = collected_at or now_utc()
    field_map = (("view", "views"), ("like", "likes"), ("reply", "comments"))
    signals: list[dict[str, Any]] = []
    for field, metric in field_map:
        value = stat.get(field)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            continue
        signal = {
            "source": "bilibili",
            "metric": metric,
            "value": value,
            "url": video_url,
            "collected_at": stamp,
        }
        if not validate_signal(signal):
            signals.append(signal)
    return signals


def fetch_bilibili(
    entry: Entry,
    *,
    session: requests.Session | None = None,
    collected_at: str | None = None,
) -> list[dict[str, Any]]:
    """Fetch Bilibili views, likes, and comments for the first linked video.

    Args:
        entry: Curated entry with an optional Bilibili video URL.
        session: Reusable HTTP session; ``None`` creates a local session.
        collected_at: ISO collection time; ``None`` uses the current UTC time.

    Returns:
        list[dict[str, Any]]: Engagement signals, or an empty list without a BV identifier.

    Examples:
        ```python
        signals = fetch_bilibili(entry)
        ```
    """
    bvid = extract_bilibili_id(entry)
    if bvid is None:
        return []
    video_url = f"https://www.bilibili.com/video/{bvid}"
    payload = request_json(
        f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}",
        session=session,
    )
    return parse_bilibili_payload(payload, video_url=video_url, collected_at=collected_at)
