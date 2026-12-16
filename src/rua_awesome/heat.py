"""Transparent social-heat scoring from public engagement signals."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from typing import Any

CITATION_WEIGHT = 2.5

# Each metric contributes weight * log10(1 + value) to the heat score.
WEIGHT_BY_SIGNAL: dict[tuple[str, str], float] = {
    ("github", "stars"): 2.0,
    ("github", "forks"): 0.5,
    ("hacker_news", "points"): 1.4,
    ("hacker_news", "comments"): 0.4,
    ("reddit", "score"): 1.0,
    ("reddit", "comments"): 0.35,
    ("x", "likes"): 1.0,
    ("x", "reposts"): 0.8,
    ("x", "replies"): 0.35,
    ("x", "bookmarks"): 0.5,
    ("x", "views"): 0.35,
    ("youtube", "views"): 0.9,
    ("youtube", "likes"): 0.35,
    ("youtube", "comments"): 0.25,
    ("bilibili", "views"): 0.9,
    ("bilibili", "likes"): 0.35,
    ("bilibili", "comments"): 0.25,
    ("huggingface", "likes"): 0.8,
    ("huggingface", "downloads"): 0.5,
}

HEAT_THRESHOLDS: tuple[tuple[str, float], ...] = (
    ("blazing", 20.0),
    ("hot", 12.0),
    ("warm", 6.0),
    ("cold", 0.0),
)

HEAT_DESCRIPTIONS: dict[str, str] = {
    "cold": "Below 6.0",
    "warm": "6.0 to 11.9",
    "hot": "12.0 to 19.9",
    "blazing": "20.0 and above",
}


def heat_level_for(score: float) -> str:
    """Map a numeric heat score to its level label.

    Args:
        score: Non-negative heat score.

    Returns:
        str: ``cold``, ``warm``, ``hot``, or ``blazing``.

    Examples:
        ```python
        heat_level_for(13.5)
        # 'hot'
        ```
    """
    for label, threshold in HEAT_THRESHOLDS:
        if score >= threshold:
            return label
    return "cold"


def compute_heat(citations: int, signals: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Compute heat score and level from citation count and engagement signals.

    Unknown signal pairs are ignored so new metrics can be stored before their
    weights are tuned. Negative values are treated as zero.

    Args:
        citations: Citation count; negative values are treated as zero.
        signals: Mappings with ``source``, ``metric``, and numeric ``value`` keys.

    Returns:
        dict[str, Any]: ``score`` (rounded to one decimal) and ``level``.

    Examples:
        ```python
        compute_heat(10, [{"source": "github", "metric": "stars", "value": 100}])
        # {'score': 6.6, 'level': 'warm'}
        ```
    """
    raw = CITATION_WEIGHT * math.log10(1 + max(int(citations), 0))
    for signal in signals:
        key = (str(signal.get("source", "")), str(signal.get("metric", "")))
        weight = WEIGHT_BY_SIGNAL.get(key)
        if weight is None:
            continue
        value = float(signal.get("value", 0) or 0)
        if value > 0:
            raw += weight * math.log10(1 + value)
    score = round(raw, 1)
    return {"score": score, "level": heat_level_for(score)}


def top_signals(signals: Iterable[Mapping[str, Any]], limit: int = 2) -> list[dict[str, Any]]:
    """Return the most informative engagement signals by weighted contribution.

    Args:
        signals: Mappings with ``source``, ``metric``, and ``value`` keys.
        limit: Maximum number of signals to return.

    Returns:
        list[dict[str, Any]]: Signals sorted by descending contribution.

    Examples:
        ```python
        top_signals([{"source": "github", "metric": "stars", "value": 100}], 1)
        ```
    """
    ranked: list[tuple[float, dict[str, Any]]] = []
    for signal in signals:
        key = (str(signal.get("source", "")), str(signal.get("metric", "")))
        weight = WEIGHT_BY_SIGNAL.get(key, 0.0)
        value = float(signal.get("value", 0) or 0)
        if weight > 0 and value > 0:
            ranked.append((weight * math.log10(1 + value), dict(signal)))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [signal for _, signal in ranked[: max(limit, 0)]]


def validate_signal(signal: Any) -> list[str]:
    """Validate one signal mapping.

    Args:
        signal: Candidate signal mapping.

    Returns:
        list[str]: Error messages; empty when valid.

    Examples:
        ```python
        validate_signal({"source": "github", "metric": "stars", "value": 10})
        ```
    """
    errors: list[str] = []
    if not isinstance(signal, Mapping):
        return ["Signal must be a mapping."]
    source = signal.get("source")
    metric = signal.get("metric")
    if (source, metric) not in WEIGHT_BY_SIGNAL:
        errors.append(
            f"Unsupported signal '{source}/{metric}'; add it to heat.WEIGHT_BY_SIGNAL first."
        )
    value = signal.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        errors.append(f"Signal '{source}/{metric}' value must be a non-negative number.")
    url = signal.get("url")
    if url is not None and not isinstance(url, str):
        errors.append("Signal 'url' must be a string when present.")
    collected_at = signal.get("collected_at")
    if collected_at is not None and not isinstance(collected_at, str):
        errors.append("Signal 'collected_at' must be an ISO string when present.")
    return errors
