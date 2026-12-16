"""Extract YouTube video ids and parse public view counts."""

from __future__ import annotations

import json
import re
from typing import Any

import requests

from ..heat import validate_signal
from ..metrics import now_utc
from ..models import Entry
from .http import request_text

YOUTUBE_ID_PATTERN = re.compile(
    r"(?:(?:youtube\.com/watch\?(?:[^#]*&)?v=)|(?:youtu\.be/)|(?:youtube\.com/shorts/))"
    r"([A-Za-z0-9_-]{11})",
    re.IGNORECASE,
)
PLAYER_PATTERN = re.compile(r"ytInitialPlayerResponse\s*=\s*", re.IGNORECASE)
FALLBACK_VIEWS_PATTERN = re.compile(r'"viewCount"\s*:\s*"(\d+)"')
ORIGINAL_VIEWS_PATTERN = re.compile(r'"originalViewCount"\s*:\s*"(\d+)"')
VIEW_TEXT_PATTERN = re.compile(
    r'"videoViewCountRenderer"\s*:\s*\{\s*"viewCount"\s*:\s*\{\s*"simpleText"\s*:\s*"([\d,]+)'
)
YOUTUBE_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)


def _candidate_urls(entry: Entry) -> list[str]:
    """Return YouTube-relevant URLs in priority order.

    Args:
        entry: Curated entry whose primary URL or video links may point to YouTube.

    Returns:
        list[str]: Unique primary, video, demo, and talk URLs.

    Examples:
        ```python
        urls = _candidate_urls(entry)
        ```
    """
    values = [entry.url]
    for key in ("video", "demo", "talk"):
        value = entry.links.get(key)
        if value:
            values.append(value)
    return list(dict.fromkeys(values))


def extract_youtube_video_id(entry: Entry) -> str | None:
    """Extract the first YouTube video id from supported URL forms.

    Args:
        entry: Curated entry to inspect.

    Returns:
        str | None: Eleven-character video id, or ``None`` for playlists and
            non-YouTube URLs.

    Examples:
        ```python
        video_id = extract_youtube_video_id(entry)
        ```
    """
    for url in _candidate_urls(entry):
        match = YOUTUBE_ID_PATTERN.search(url)
        if match:
            return match.group(1)
    return None


def parse_youtube_html(html: str) -> int:
    """Extract a YouTube view count from watch-page HTML.

    Args:
        html: Watch-page HTML containing a player response or view-count field.

    Returns:
        int: Parsed view count, or 0 when no valid count is present.

    Examples:
        ```python
        views = parse_youtube_html('{"viewCount":"12"}')
        ```
    """
    marker = PLAYER_PATTERN.search(html)
    if marker:
        try:
            payload, _ = json.JSONDecoder().raw_decode(html[marker.end() :])
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict):
            details = payload.get("videoDetails")
            if isinstance(details, dict):
                raw = details.get("viewCount")
                if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                    return max(int(raw), 0)
                if isinstance(raw, str) and raw.replace(",", "").isdigit():
                    return int(raw.replace(",", ""))
    fallback = FALLBACK_VIEWS_PATTERN.search(html)
    if fallback:
        return int(fallback.group(1))
    original = ORIGINAL_VIEWS_PATTERN.search(html)
    if original:
        return int(original.group(1))
    text_match = VIEW_TEXT_PATTERN.search(html)
    if text_match:
        return int(text_match.group(1).replace(",", ""))
    return 0


def fetch_youtube(
    entry: Entry,
    *,
    session: requests.Session | None = None,
    collected_at: str | None = None,
) -> list[dict[str, Any]]:
    """Fetch a YouTube video's public view count.

    Args:
        entry: Curated entry with a supported YouTube video URL.
        session: Reusable HTTP session; ``None`` creates a local session.
        collected_at: ISO collection time; ``None`` uses the current UTC time.

    Returns:
        list[dict[str, Any]]: A view signal when the count is positive; otherwise an
            empty list. Playlist-only URLs are skipped.

    Examples:
        ```python
        signals = fetch_youtube(entry)
        ```
    """
    video_id = extract_youtube_video_id(entry)
    if video_id is None:
        return []
    video_url = f"https://www.youtube.com/watch?v={video_id}"
    html = request_text(
        f"{video_url}&hl=en&gl=US",
        session=session,
        headers={
            "User-Agent": YOUTUBE_USER_AGENT,
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    views = parse_youtube_html(html)
    if views <= 0:
        return []
    signal = {
        "source": "youtube",
        "metric": "views",
        "value": views,
        "url": video_url,
        "collected_at": collected_at or now_utc(),
    }
    return [] if validate_signal(signal) else [signal]
