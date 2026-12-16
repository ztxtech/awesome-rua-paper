"""Tests for heat scoring and signal validation."""

from __future__ import annotations

from rua_awesome.heat import compute_heat, heat_level_for, top_signals, validate_signal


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
    """Unsupported pairs, negative numbers, and booleans are rejected.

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
