"""Tests for heat scoring and signal validation."""

from __future__ import annotations

import math

import pytest

from rua_awesome.heat import (
    MAX_CITATION_COUNT,
    MAX_HEAT_SCORE,
    MAX_SIGNAL_VALUE,
    compute_heat,
    heat_level_for,
    top_signals,
    validate_signal,
)
from rua_awesome.metrics import validate_metrics_record


def test_compute_heat_zero() -> None:
    """Zero citations and no signals produce a cold zero score.

    Returns:
        None: Asserts the computed heat mapping.

    Examples:
        ```python
        test_compute_heat_zero()
        ```
    """
    assert compute_heat(0, []) == {"score": 0.0, "level": "cold"}


def test_compute_heat_example() -> None:
    """A citation count and GitHub stars produce the documented example score.

    Returns:
        None: Asserts the computed heat mapping.

    Examples:
        ```python
        test_compute_heat_example()
        ```
    """
    heat = compute_heat(10, [{"source": "github", "metric": "stars", "value": 100}])
    assert heat == {"score": 6.5, "level": "warm"}


def test_compute_heat_ignores_unknown_and_negative() -> None:
    """Unknown signals are ignored and negative values are clamped to zero.

    Returns:
        None: Asserts the computed heat mapping.

    Examples:
        ```python
        test_compute_heat_ignores_unknown_and_negative()
        ```
    """
    heat = compute_heat(-5, [{"source": "unknown", "metric": "x", "value": 999}])
    assert heat == {"score": 0.0, "level": "cold"}


def test_heat_level_thresholds() -> None:
    """Heat thresholds map boundaries to the expected labels.

    Returns:
        None: Asserts level labels at boundary scores.

    Examples:
        ```python
        test_heat_level_thresholds()
        ```
    """
    assert heat_level_for(0.0) == "cold"
    assert heat_level_for(4.9) == "cold"
    assert heat_level_for(5.0) == "warm"
    assert heat_level_for(11.9) == "warm"
    assert heat_level_for(12.0) == "hot"
    assert heat_level_for(19.9) == "hot"
    assert heat_level_for(20.0) == "blazing"


def test_top_signals_sorted_by_contribution() -> None:
    """The largest weighted signal is returned first.

    Returns:
        None: Asserts signal ordering.

    Examples:
        ```python
        test_top_signals_sorted_by_contribution()
        ```
    """
    signals = [
        {"source": "x", "metric": "replies", "value": 5},
        {"source": "github", "metric": "stars", "value": 1000},
    ]
    ranked = top_signals(signals, limit=1)
    assert ranked == [{"source": "github", "metric": "stars", "value": 1000}]


def test_validate_signal_rejects_bad_values() -> None:
    """Unsupported pairs, negative numbers, booleans, and non-numbers are rejected.

    Returns:
        None: Asserts validation errors are returned.

    Examples:
        ```python
        test_validate_signal_rejects_bad_values()
        ```
    """
    assert validate_signal({"source": "github", "metric": "stars", "value": 10}) == []
    assert validate_signal({"source": "nope", "metric": "stars", "value": 10})
    assert validate_signal({"source": "github", "metric": "stars", "value": -1})
    assert validate_signal({"source": "github", "metric": "stars", "value": True})
    assert validate_signal({"source": "github", "metric": "stars", "value": "10"})
    assert validate_signal({"source": "github", "metric": "stars", "value": None})


def test_validate_signal_rejects_non_finite_values() -> None:
    """NaN and both infinities are rejected for the specific signal field.

    Returns:
        None: Asserts field-specific validation errors.

    Examples:
        ```python
        test_validate_signal_rejects_non_finite_values()
        ```
    """
    for value in (float("nan"), float("inf"), float("-inf")):
        errors = validate_signal({"source": "github", "metric": "stars", "value": value})
        assert errors == [
            "Signal 'github/stars' value must be a finite non-negative number."
        ]


def test_validate_signal_rejects_values_above_sqlite_real_range() -> None:
    """Integers beyond the finite SQLite REAL range are rejected.

    Returns:
        None: Asserts the range error without attempting ``float()`` conversion.

    Examples:
        ```python
        test_validate_signal_rejects_values_above_sqlite_real_range()
        ```
    """
    errors = validate_signal(
        {"source": "github", "metric": "stars", "value": 10**400}
    )
    assert errors == [
        "Signal 'github/stars' value must be a finite non-negative number "
        f"no greater than {MAX_SIGNAL_VALUE:.17g}."
    ]


def test_compute_heat_rejects_non_finite_values() -> None:
    """Non-finite known signal values raise instead of producing a score.

    Returns:
        None: Asserts ``ValueError`` for NaN and both infinities.

    Examples:
        ```python
        test_compute_heat_rejects_non_finite_values()
        ```
    """
    for value in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="github/stars"):
            compute_heat(0, [{"source": "github", "metric": "stars", "value": value}])
    assert math.isfinite(
        compute_heat(0, [{"source": "github", "metric": "stars", "value": 1e308}])["score"]
    )


def test_compute_heat_enforces_sqlite_numeric_ranges() -> None:
    """Heat computation accepts boundaries and rejects values outside storage ranges.

    Returns:
        None: Asserts finite boundary scores and explicit ``ValueError`` diagnostics.

    Examples:
        ```python
        test_compute_heat_enforces_sqlite_numeric_ranges()
        ```
    """
    boundary = compute_heat(
        MAX_CITATION_COUNT,
        [{"source": "github", "metric": "stars", "value": int(MAX_SIGNAL_VALUE)}],
    )
    assert math.isfinite(boundary["score"])
    assert boundary["score"] <= MAX_HEAT_SCORE

    with pytest.raises(ValueError, match="no greater than"):
        compute_heat(
            0,
            [{"source": "github", "metric": "stars", "value": 10**400}],
        )
    with pytest.raises(ValueError, match=f"between 0 and {MAX_CITATION_COUNT}"):
        compute_heat(MAX_CITATION_COUNT + 1, [])


def test_validate_metrics_record_rejects_non_finite_signal_value() -> None:
    """Stored signals with NaN or infinite values are rejected with field context.

    Returns:
        None: Asserts validation errors are returned.

    Examples:
        ```python
        test_validate_metrics_record_rejects_non_finite_signal_value()
        ```
    """
    for value in (float("nan"), float("inf"), float("-inf")):
        raw = {
            "updated_at": "2026-12-16",
            "citations": {"count": 0, "source": "none", "updated_at": "2026-12-16"},
            "heat": {"score": 0.0, "level": "cold", "updated_at": "2026-12-16"},
            "signals": [{"source": "github", "metric": "stars", "value": value}],
        }
        record, errors = validate_metrics_record("demo", raw, strict_heat=True)
        assert record is None
        assert errors == [
            "demo: signals[0]: Signal 'github/stars' value must be a finite non-negative number."
        ]


def test_validate_metrics_record_rejects_values_above_sqlite_real_range() -> None:
    """Stored signals and heat scores beyond the REAL range return structured errors.

    Returns:
        None: Asserts both field errors without raising ``OverflowError``.

    Examples:
        ```python
        test_validate_metrics_record_rejects_values_above_sqlite_real_range()
        ```
    """
    raw = {
        "updated_at": "2026-12-16",
        "citations": {"count": 0, "source": "none", "updated_at": "2026-12-16"},
        "heat": {"score": 10**400, "level": "cold", "updated_at": "2026-12-16"},
        "signals": [{"source": "github", "metric": "stars", "value": 10**400}],
    }
    record, errors = validate_metrics_record("demo", raw, strict_heat=True)
    assert record is None
    assert errors == [
        "demo: signals[0]: Signal 'github/stars' value must be a finite "
        f"non-negative number no greater than {MAX_SIGNAL_VALUE:.17g}.",
        "demo: heat.score must be a finite non-negative number "
        f"no greater than {MAX_HEAT_SCORE:.17g}.",
    ]


def test_validate_metrics_record_rejects_citation_count_above_sqlite_integer() -> None:
    """A matching heat snapshot does not make an oversized citation count valid.

    Returns:
        None: Asserts the citation count error while preserving the consistent snapshot.

    Examples:
        ```python
        test_validate_metrics_record_rejects_citation_count_above_sqlite_integer()
        ```
    """
    citation_count = MAX_CITATION_COUNT + 1
    score = round(2.0 * math.log10(1 + citation_count), 1)
    raw = {
        "updated_at": "2026-12-16",
        "citations": {
            "count": citation_count,
            "source": "none",
            "updated_at": "2026-12-16",
        },
        "heat": {
            "score": score,
            "level": heat_level_for(score),
            "updated_at": "2026-12-16",
        },
        "signals": [],
    }
    record, errors = validate_metrics_record("demo", raw, strict_heat=True)
    assert record is None
    assert errors == [
        "demo: citations.count must be a non-negative integer no greater than "
        f"{MAX_CITATION_COUNT}."
    ]


def test_validate_metrics_record_rejects_non_finite_heat_score() -> None:
    """Stored heat scores of NaN or either infinity are rejected.

    Returns:
        None: Asserts validation errors are returned regardless of ``strict_heat``.

    Examples:
        ```python
        test_validate_metrics_record_rejects_non_finite_heat_score()
        ```
    """
    for score in (float("nan"), float("inf"), float("-inf")):
        raw = {
            "updated_at": "2026-12-16",
            "citations": {"count": 0, "source": "none", "updated_at": "2026-12-16"},
            "heat": {"score": score, "level": "cold", "updated_at": "2026-12-16"},
            "signals": [],
        }
        record, errors = validate_metrics_record("demo", raw, strict_heat=False)
        assert record is None
        assert errors == ["demo: heat.score must be a finite non-negative number."]


def test_validate_signal_rejects_unhashable_source_and_metric() -> None:
    """Unhashable source and metric values return field-specific errors.

    Returns:
        None: Asserts invalid identifiers never reach dictionary membership checks.

    Examples:
        ```python
        test_validate_signal_rejects_unhashable_source_and_metric()
        ```
    """
    for field in ("source", "metric"):
        for value in ([], {}):
            signal = {"source": "github", "metric": "stars", "value": 1}
            signal[field] = value
            assert validate_signal(signal) == [f"Signal '{field}' must be a string."]


def test_validate_metrics_record_rejects_unhashable_heat_and_citation_fields() -> None:
    """Unhashable memberships under heat and citations return stable errors.

    Returns:
        None: Asserts the affected field names appear in validation errors.

    Examples:
        ```python
        test_validate_metrics_record_rejects_unhashable_heat_and_citation_fields()
        ```
    """
    for path in ("heat.level", "citations.source"):
        for value in ([], {}):
            raw = {
                "updated_at": "2026-12-16",
                "citations": {
                    "count": 0,
                    "source": "none",
                    "updated_at": "2026-12-16",
                },
                "heat": {
                    "score": 0.0,
                    "level": "cold",
                    "updated_at": "2026-12-16",
                },
                "signals": [],
            }
            parent, field = path.split(".")
            raw[parent][field] = value
            record, errors = validate_metrics_record("demo", raw, strict_heat=False)
            assert record is None
            assert any(path in message for message in errors), (path, value, errors)


def test_validate_metrics_record_rejects_unhashable_signal_fields() -> None:
    """Unhashable signal identifiers and values return indexed field errors.

    Returns:
        None: Asserts signal validation does not raise before reporting errors.

    Examples:
        ```python
        test_validate_metrics_record_rejects_unhashable_signal_fields()
        ```
    """
    for field, value in (("source", []), ("metric", {}), ("value", [])):
        raw = {
            "updated_at": "2026-12-16",
            "citations": {
                "count": 0,
                "source": "none",
                "updated_at": "2026-12-16",
            },
            "heat": {
                "score": 0.0,
                "level": "cold",
                "updated_at": "2026-12-16",
            },
            "signals": [
                {"source": "github", "metric": "stars", "value": 1},
            ],
        }
        raw["signals"][0][field] = value
        record, errors = validate_metrics_record("demo", raw, strict_heat=False)
        assert record is None
        assert any(
            message.startswith("demo: signals[0]: ") and field in message
            for message in errors
        ), (field, value, errors)
