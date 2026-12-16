"""Shared HTTP session and bounded retry helpers for crawlers."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import requests

from ..config import USER_AGENT

DEFAULT_TIMEOUT = 15.0
DEFAULT_ATTEMPTS = 3
RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})


class CrawlerError(RuntimeError):
    """Raised when an external source cannot return usable data."""


def build_session() -> requests.Session:
    """Create the shared HTTP session used by crawler requests.

    Returns:
        requests.Session: Session configured with the repository user agent.

    Examples:
        ```python
        session = build_session()
        ```
    """
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    return session


def _request(
    url: str,
    *,
    session: requests.Session | None = None,
    method: str = "GET",
    payload: Any | None = None,
    headers: dict[str, str] | None = None,
    attempts: int = DEFAULT_ATTEMPTS,
    timeout: float = DEFAULT_TIMEOUT,
    sleep_func: Callable[[float], None] = time.sleep,
) -> requests.Response:
    """Send one request with bounded retries for transient failures.

    Args:
        url: Absolute URL to request.
        session: Reusable HTTP session; ``None`` creates and closes a local session.
        method: HTTP method; ``GET`` and ``POST`` are used by crawlers. Defaults to ``GET``.
        payload: JSON body; ``None`` sends no body. Defaults to ``None``.
        headers: Request headers; ``None`` uses the session defaults. Defaults to ``None``.
        attempts: Total attempts, including the first request. Defaults to ``3``.
        timeout: Per-request timeout in seconds. Defaults to ``15.0``.
        sleep_func: Delay function for retry backoff. Defaults to ``time.sleep``.

    Returns:
        requests.Response: Successful HTTP response.

    Raises:
        CrawlerError: If the request fails after all allowed attempts.

    Examples:
        ```python
        response = _request("https://example.com")
        ```
    """
    active = session or build_session()
    owns_session = session is None
    total_attempts = max(int(attempts), 1)
    try:
        for attempt in range(1, total_attempts + 1):
            try:
                response = active.request(
                    method,
                    url,
                    json=payload if payload is not None else None,
                    headers=headers,
                    timeout=timeout,
                )
            except requests.RequestException as exc:
                if attempt == total_attempts:
                    raise CrawlerError(f"Request failed for {url}: {exc}") from exc
                sleep_func(min(attempt, 2))
                continue
            if response.status_code in RETRYABLE_STATUSES and attempt < total_attempts:
                response.close()
                sleep_func(min(attempt, 2))
                continue
            if response.status_code >= 400:
                status = response.status_code
                response.close()
                raise CrawlerError(f"HTTP {status} for {url}")
            return response
    finally:
        if owns_session:
            active.close()
    raise CrawlerError(f"Request failed for {url}")


def request_text(
    url: str,
    *,
    session: requests.Session | None = None,
    method: str = "GET",
    payload: Any | None = None,
    headers: dict[str, str] | None = None,
    attempts: int = DEFAULT_ATTEMPTS,
    timeout: float = DEFAULT_TIMEOUT,
    sleep_func: Callable[[float], None] = time.sleep,
) -> str:
    """Request a URL and return its decoded response text.

    Args:
        url: Absolute URL to request.
        session: Reusable HTTP session; ``None`` creates a local session.
        method: HTTP method; ``GET`` and ``POST`` are used by crawlers. Defaults to ``GET``.
        payload: JSON body; ``None`` sends no body. Defaults to ``None``.
        headers: Request headers; ``None`` uses the session defaults. Defaults to ``None``.
        attempts: Total attempts, including the first request. Defaults to ``3``.
        timeout: Per-request timeout in seconds. Defaults to ``15.0``.
        sleep_func: Delay function for retry backoff. Defaults to ``time.sleep``.

    Returns:
        str: Decoded response body.

    Examples:
        ```python
        text = request_text("https://example.com")
        ```
    """
    return _request(
        url,
        session=session,
        method=method,
        payload=payload,
        headers=headers,
        attempts=attempts,
        timeout=timeout,
        sleep_func=sleep_func,
    ).text


def request_json(
    url: str,
    *,
    session: requests.Session | None = None,
    method: str = "GET",
    payload: Any | None = None,
    headers: dict[str, str] | None = None,
    attempts: int = DEFAULT_ATTEMPTS,
    timeout: float = DEFAULT_TIMEOUT,
    sleep_func: Callable[[float], None] = time.sleep,
) -> Any:
    """Request a URL and decode its JSON response.

    Args:
        url: Absolute URL to request.
        session: Reusable HTTP session; ``None`` creates a local session.
        method: HTTP method; ``GET`` and ``POST`` are used by crawlers. Defaults to ``GET``.
        payload: JSON body; ``None`` sends no body. Defaults to ``None``.
        headers: Request headers; ``None`` uses the session defaults. Defaults to ``None``.
        attempts: Total attempts, including the first request. Defaults to ``3``.
        timeout: Per-request timeout in seconds. Defaults to ``15.0``.
        sleep_func: Delay function for retry backoff. Defaults to ``time.sleep``.

    Returns:
        Any: Decoded JSON value.

    Raises:
        CrawlerError: If the body is not valid JSON.

    Examples:
        ```python
        payload = request_json("https://api.github.com/repos/owner/repo")
        ```
    """
    response = _request(
        url,
        session=session,
        method=method,
        payload=payload,
        headers=headers,
        attempts=attempts,
        timeout=timeout,
        sleep_func=sleep_func,
    )
    try:
        return response.json()
    except ValueError as exc:
        raise CrawlerError(f"Invalid JSON response from {url}") from exc
