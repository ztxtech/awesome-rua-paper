"""Transparent social-heat scoring from public engagement signals."""

from __future__ import annotations

import math
import sys
from collections.abc import Iterable, Mapping
from typing import Any

CITATION_WEIGHT = 2.0
MAX_SQLITE_INTEGER = (1 << 63) - 1
MAX_SQLITE_REAL = sys.float_info.max
MAX_CITATION_COUNT = MAX_SQLITE_INTEGER
MAX_SIGNAL_VALUE = MAX_SQLITE_REAL
MAX_HEAT_SCORE = MAX_SQLITE_REAL

# Each metric contributes weight * log10(1 + value) to the heat score.
WEIGHT_BY_SIGNAL: dict[tuple[str, str], float] = {
    ("github", "stars"): 2.2,
    ("github", "forks"): 0.5,
    ("hacker_news", "points"): 2.0,
    ("hacker_news", "comments"): 0.6,
    ("reddit", "score"): 1.5,
    ("reddit", "comments"): 0.5,
    ("x", "likes"): 1.5,
    ("x", "reposts"): 1.2,
    ("x", "replies"): 0.5,
    ("x", "bookmarks"): 0.7,
    ("x", "views"): 0.6,
    ("youtube", "views"): 1.8,
    ("youtube", "likes"): 0.5,
    ("youtube", "comments"): 0.3,
    ("bilibili", "views"): 1.8,
    ("bilibili", "likes"): 0.5,
    ("bilibili", "comments"): 0.3,
    ("huggingface", "likes"): 1.0,
    ("huggingface", "downloads"): 0.6,
}

HEAT_THRESHOLDS: tuple[tuple[str, float], ...] = (
    ("blazing", 20.0),
    ("hot", 12.0),
    ("warm", 5.0),
    ("cold", 0.0),
)

HEAT_DESCRIPTIONS: dict[str, str] = {
    "cold": "Below 5.0",
    "warm": "5.0 to 11.9",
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


def _heat_signal_value(value: Any, *, label: str) -> float:
    """Convert a signal value to a safe, non-negative heat contribution input.

    Args:
        value: Signal value parsed from YAML or supplied by a caller.
        label: Signal label included in range error messages.

    Returns:
        float: Finite non-negative value within the SQLite REAL range.

    Raises:
        ValueError: If the value is non-finite or exceeds the supported range.

    Examples:
        ```python
        _heat_signal_value(10, label="Signal 'github/stars'")
        # 10.0
        ```
    """
    if isinstance(value, int):
        if value < 0:
            return 0.0
        if value > MAX_SIGNAL_VALUE:
            raise ValueError(
                f"{label} value must be a finite non-negative number no greater than "
                f"{MAX_SIGNAL_VALUE:.17g}."
            )
        return float(value)
    converted = float(value)
    if not math.isfinite(converted):
        raise ValueError(f"{label} value must be a finite non-negative number.")
    return max(converted, 0.0)


def compute_heat(citations: int, signals: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Compute heat score and level from citation count and engagement signals.

    Unknown signal pairs are ignored so new metrics can be stored before their
    weights are tuned. Negative values are treated as zero, while citations and
    signal values must fit the SQLite INTEGER and REAL ranges.

    Args:
        citations: Citation count; negative values are treated as zero.
        signals: Mappings with ``source``, ``metric``, and numeric ``value`` keys.

    Returns:
        dict[str, Any]: ``score`` (rounded to one decimal) and ``level``.

    Raises:
        ValueError: If the citation count or a known signal value is outside the
            supported range, or if the computed score is not finite.

    Examples:
        ```python
        compute_heat(10, [{"source": "github", "metric": "stars", "value": 100}])
        # {'score': 6.5, 'level': 'warm'}
        ```
    """
    citation_count = max(int(citations), 0)
    if citation_count > MAX_CITATION_COUNT:
        raise ValueError(
            f"Citation count must be between 0 and {MAX_CITATION_COUNT}."
        )
    raw = CITATION_WEIGHT * math.log10(1 + citation_count)
    for signal in signals:
        key = (str(signal.get("source", "")), str(signal.get("metric", "")))
        weight = WEIGHT_BY_SIGNAL.get(key)
        if weight is None:
            continue
        value = _heat_signal_value(
            signal.get("value", 0) or 0,
            label=f"Signal '{key[0]}/{key[1]}'",
        )
        if value > 0:
            raw += weight * math.log10(1 + value)
    if not math.isfinite(raw) or raw > MAX_HEAT_SCORE:
        raise ValueError(
            f"Computed heat score must be a finite non-negative number no greater than "
            f"{MAX_HEAT_SCORE:.17g}."
        )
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
        value = _heat_signal_value(
            signal.get("value", 0) or 0,
            label=f"Signal '{key[0]}/{key[1]}'",
        )
        if weight > 0 and value > 0:
            ranked.append((weight * math.log10(1 + value), dict(signal)))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [signal for _, signal in ranked[: max(limit, 0)]]


def validate_signal(signal: Any) -> list[str]:
    """Validate one signal mapping.

    ``source`` and ``metric`` must be strings before pair membership is checked.
    Non-finite values such as ``NaN`` and infinities are rejected.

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
    source_is_string = isinstance(source, str)
    metric_is_string = isinstance(metric, str)
    signal_label = (
        f"Signal '{source}/{metric}'"
        if source_is_string and metric_is_string
        else "Signal"
    )
    if not source_is_string:
        errors.append("Signal 'source' must be a string.")
    if not metric_is_string:
        errors.append("Signal 'metric' must be a string.")
    if (
        source_is_string
        and metric_is_string
        and (source, metric) not in WEIGHT_BY_SIGNAL
    ):
        errors.append(
            f"Unsupported signal '{source}/{metric}'; add it to heat.WEIGHT_BY_SIGNAL first."
        )
    value = signal.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        errors.append(f"{signal_label} value must be a non-negative number.")
    elif isinstance(value, float) and not math.isfinite(value):
        errors.append(f"{signal_label} value must be a finite non-negative number.")
    elif value < 0:
        errors.append(f"{signal_label} value must be a non-negative number.")
    elif value > MAX_SIGNAL_VALUE:
        errors.append(
            f"{signal_label} value must be a finite non-negative number no greater than "
            f"{MAX_SIGNAL_VALUE:.17g}."
        )
    url = signal.get("url")
    if url is not None and not isinstance(url, str):
        errors.append("Signal 'url' must be a string when present.")
    collected_at = signal.get("collected_at")
    if collected_at is not None and not isinstance(collected_at, str):
        errors.append("Signal 'collected_at' must be an ISO string when present.")
    return errors
