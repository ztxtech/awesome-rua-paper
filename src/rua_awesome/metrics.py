"""Metrics snapshot loading, validation, and defaults."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

from .heat import WEIGHT_BY_SIGNAL, compute_heat, validate_signal
from .models import ValidationError

CITATION_SOURCES = ("semantic_scholar", "openalex", "crossref", "manual", "none")
CITATION_SOURCE_PRIORITY = {
    "none": 0,
    "crossref": 1,
    "openalex": 2,
    "semantic_scholar": 3,
}
DATE_OR_DATETIME_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)?$"
)


@dataclass
class MetricsRecord:
    """Metrics snapshot for one entry.

    Attributes:
        citations: Citation count.
        citation_source: Where the citation count came from.
        citation_updated_at: Date or timestamp of the citation count.
        signals: Engagement signal mappings.
        heat_score: Stored heat score.
        heat_level: Stored heat level.
        heat_updated_at: Date or timestamp of the heat snapshot.
        updated_at: Date or timestamp of this record.
    """

    citations: int = 0
    citation_source: str = "none"
    citation_updated_at: str = ""
    signals: list[dict[str, Any]] = field(default_factory=list)
    heat_score: float = 0.0
    heat_level: str = "cold"
    heat_updated_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Convert the record to the YAML/JSON representation.

        Returns:
            dict[str, Any]: Serializable metrics record.

        Examples:
            ```python
            MetricsRecord().to_dict()["citations"]["count"]
            ```
        """
        return {
            "updated_at": self.updated_at,
            "citations": {
                "count": self.citations,
                "source": self.citation_source,
                "updated_at": self.citation_updated_at,
            },
            "heat": {
                "score": self.heat_score,
                "level": self.heat_level,
                "updated_at": self.heat_updated_at,
            },
            "signals": list(self.signals),
        }


@dataclass
class MetricsFile:
    """All metrics snapshots from ``data/metrics.yml``.

    Attributes:
        schema_version: Metrics schema version.
        generated_at: ISO timestamp when the file was generated.
        entries: Metrics records keyed by entry id.
    """

    schema_version: int
    generated_at: str
    entries: dict[str, MetricsRecord]


def today_utc() -> str:
    """Return the current UTC date in ISO format.

    Returns:
        str: Date such as ``2026-12-16``.

    Examples:
        ```python
        len(today_utc()) == 10
        ```
    """
    return datetime.now(UTC).date().isoformat()


def now_utc() -> str:
    """Return the current UTC timestamp in ISO-8601 form.

    Returns:
        str: Timestamp such as ``2026-12-16T15:00:00Z``.

    Examples:
        ```python
        now_utc().endswith("Z")
        ```
    """
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def default_record(now_date: str | None = None) -> MetricsRecord:
    """Create a zeroed metrics record for a newly added entry.

    Args:
        now_date: Snapshot date; defaults to UTC today.

    Returns:
        MetricsRecord: Zero citations, no signals, cold heat.

    Examples:
        ```python
        default_record("2026-12-16").citations == 0
        ```
    """
    stamp = now_date or today_utc()
    return MetricsRecord(
        citations=0,
        citation_source="none",
        citation_updated_at=stamp,
        signals=[],
        heat_score=0.0,
        heat_level="cold",
        heat_updated_at=stamp,
        updated_at=stamp,
    )


def validate_date_string(value: Any, *, label: str) -> list[str]:
    """Validate an ISO date or datetime string.

    Args:
        value: Candidate value.
        label: Field label used in error messages.

    Returns:
        list[str]: Error messages; empty when valid.

    Examples:
        ```python
        validate_date_string("2026-12-16", label="updated_at")
        ```
    """
    if not isinstance(value, str) or not DATE_OR_DATETIME_PATTERN.match(value):
        return [f"{label} must be an ISO date (YYYY-MM-DD) or datetime string."]
    try:
        if len(value) == 10:
            date.fromisoformat(value)
        else:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return [f"{label} is not a valid date or datetime: '{value}'."]
    return []


def validate_metrics_record(
    entry_id: str,
    raw: Any,
    *,
    strict_heat: bool = True,
) -> tuple[MetricsRecord | None, list[str]]:
    """Validate one metrics record mapping.

    Args:
        entry_id: Entry id that owns the record.
        raw: Parsed record mapping.
        strict_heat: Whether to require the stored heat to match ``compute_heat``.
            ``True`` recomputes and rejects mismatches; ``False`` accepts the stored
            snapshot without checking it. Defaults to ``True``.

    Returns:
        tuple[MetricsRecord | None, list[str]]: Parsed record or None, plus errors.

    Examples:
        ```python
        validate_metrics_record("openrua", raw_mapping)
        ```
    """
    errors: list[str] = []
    if not isinstance(raw, dict):
        return None, [f"{entry_id}: metrics record must be a mapping."]
    allowed_top = {"updated_at", "citations", "heat", "signals"}
    unknown = sorted(set(raw) - allowed_top)
    if unknown:
        errors.append(f"{entry_id}: unknown metrics field(s) {', '.join(unknown)}.")
    errors.extend(
        f"{entry_id}: " + message
        for message in validate_date_string(raw.get("updated_at"), label="updated_at")
    )

    citations = raw.get("citations")
    citation_count = 0
    citation_source = "none"
    citation_updated_at = str(raw.get("updated_at", ""))
    if not isinstance(citations, dict):
        errors.append(f"{entry_id}: 'citations' must be a mapping.")
    else:
        unknown_cit = sorted(set(citations) - {"count", "source", "updated_at", "url"})
        if unknown_cit:
            errors.append(f"{entry_id}: unknown citations field(s) {', '.join(unknown_cit)}.")
        count = citations.get("count")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            errors.append(f"{entry_id}: citations.count must be a non-negative integer.")
        else:
            citation_count = count
        source = citations.get("source")
        if source not in CITATION_SOURCES:
            errors.append(
                f"{entry_id}: citations.source must be one of {', '.join(CITATION_SOURCES)}."
            )
        else:
            citation_source = source
        stamp = citations.get("updated_at", raw.get("updated_at"))
        cit_date_errors = validate_date_string(stamp, label="citations.updated_at")
        errors.extend(f"{entry_id}: {message}" for message in cit_date_errors)
        if isinstance(stamp, str):
            citation_updated_at = stamp
        url = citations.get("url")
        if url is not None and (
            not isinstance(url, str)
            or urlparse(url).scheme not in {"http", "https"}
            or not urlparse(url).netloc
        ):
            errors.append(f"{entry_id}: citations.url must be an http(s) URL when present.")

    signals_raw = raw.get("signals", [])
    signals: list[dict[str, Any]] = []
    if signals_raw is None:
        signals_raw = []
    if not isinstance(signals_raw, list):
        errors.append(f"{entry_id}: 'signals' must be a list.")
    else:
        seen_pairs: set[tuple[str, str]] = set()
        for index, signal in enumerate(signals_raw):
            for message in validate_signal(signal):
                errors.append(f"{entry_id}: signals[{index}]: {message}")
            if isinstance(signal, dict):
                pair = (str(signal.get("source", "")), str(signal.get("metric", "")))
                if pair in seen_pairs:
                    errors.append(
                        f"{entry_id}: duplicate signal '{pair[0]}/{pair[1]}'; keep one per metric."
                    )
                seen_pairs.add(pair)
                if (pair[0], pair[1]) in WEIGHT_BY_SIGNAL and not any(
                    "value must be" in message for message in validate_signal(signal)
                ):
                    signals.append(
                        {
                            "source": pair[0],
                            "metric": pair[1],
                            "value": signal.get("value", 0),
                            **(
                                {"url": signal["url"]}
                                if isinstance(signal.get("url"), str)
                                else {}
                            ),
                            **(
                                {"collected_at": signal["collected_at"]}
                                if isinstance(signal.get("collected_at"), str)
                                else {}
                            ),
                        }
                    )

    heat = raw.get("heat")
    heat_score = 0.0
    heat_level = "cold"
    heat_updated_at = str(raw.get("updated_at", ""))
    if not isinstance(heat, dict):
        errors.append(f"{entry_id}: 'heat' must be a mapping.")
    else:
        unknown_heat = sorted(set(heat) - {"score", "level", "updated_at"})
        if unknown_heat:
            errors.append(f"{entry_id}: unknown heat field(s) {', '.join(unknown_heat)}.")
        score = heat.get("score")
        if isinstance(score, bool) or not isinstance(score, (int, float)) or score < 0:
            errors.append(f"{entry_id}: heat.score must be a non-negative number.")
        else:
            heat_score = float(score)
        level = heat.get("level")
        if level not in {"cold", "warm", "hot", "blazing"}:
            errors.append(f"{entry_id}: heat.level must be cold, warm, hot, or blazing.")
        else:
            heat_level = level
        stamp = heat.get("updated_at", raw.get("updated_at"))
        heat_date_errors = validate_date_string(stamp, label="heat.updated_at")
        errors.extend(f"{entry_id}: {message}" for message in heat_date_errors)
        if isinstance(stamp, str):
            heat_updated_at = stamp

    if strict_heat and not errors:
        expected = compute_heat(citation_count, signals)
        if abs(expected["score"] - heat_score) > 0.06 or expected["level"] != heat_level:
            errors.append(
                f"{entry_id}: heat snapshot mismatch: stored {heat_level} {heat_score}, "
                f"expected {expected['level']} {expected['score']} "
                "(run `rua-awesome refresh` or recompute from signals)."
            )

    if errors:
        return None, errors
    return (
        MetricsRecord(
            citations=citation_count,
            citation_source=citation_source,
            citation_updated_at=citation_updated_at,
            signals=signals,
            heat_score=heat_score,
            heat_level=heat_level,
            heat_updated_at=heat_updated_at,
            updated_at=str(raw.get("updated_at", "")),
        ),
        [],
    )


def load_metrics(path: Path | str, *, strict_heat: bool = True) -> MetricsFile:
    """Load and validate ``data/metrics.yml``.

    Args:
        path: Metrics YAML path.
        strict_heat: Whether to verify stored heat against recomputation.
            ``True`` rejects stale heat snapshots; ``False`` loads them as written.
            Defaults to ``True``.

    Returns:
        MetricsFile: Parsed metrics file; an empty file when the path does not exist.

    Raises:
        ValidationError: If the file is malformed.

    Examples:
        ```python
        metrics = load_metrics("data/metrics.yml")
        ```
    """
    file_path = Path(path)
    if not file_path.exists():
        return MetricsFile(schema_version=1, generated_at=now_utc(), entries={})
    try:
        raw: Any = yaml.safe_load(file_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValidationError([f"Metrics YAML is invalid: {exc}"]) from exc
    if raw is None:
        return MetricsFile(schema_version=1, generated_at=now_utc(), entries={})
    if not isinstance(raw, dict):
        raise ValidationError(["Metrics file must contain a mapping."])
    errors: list[str] = []
    if raw.get("schema_version") != 1:
        errors.append("Metrics 'schema_version' must be 1.")
    generated_at = raw.get("generated_at", "")
    if not isinstance(generated_at, str) or not generated_at:
        errors.append("Metrics 'generated_at' must be an ISO timestamp string.")
    entries_raw = raw.get("entries", {})
    if not isinstance(entries_raw, dict):
        raise ValidationError(errors + ["Metrics 'entries' must be a mapping."])
    records: dict[str, MetricsRecord] = {}
    for entry_id, record_raw in entries_raw.items():
        record, record_errors = validate_metrics_record(
            str(entry_id), record_raw, strict_heat=strict_heat
        )
        errors.extend(record_errors)
        if record is not None:
            records[str(entry_id)] = record
    if errors:
        raise ValidationError(errors)
    return MetricsFile(schema_version=1, generated_at=str(generated_at), entries=records)


def save_metrics(path: Path | str, metrics: MetricsFile) -> None:
    """Write ``data/metrics.yml`` in stable id order.

    Args:
        path: Destination YAML path.
        metrics: Metrics file to serialize.

    Returns:
        None: Writes the file in place.

    Examples:
        ```python
        save_metrics("data/metrics.yml", metrics)
        ```
    """
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "generated_at": metrics.generated_at,
        "entries": {entry_id: metrics.entries[entry_id].to_dict() for entry_id in sorted(metrics.entries)},
    }
    tmp_path = file_path.with_suffix(".yml.tmp")
    tmp_path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True, width=100),
        encoding="utf-8",
    )
    tmp_path.replace(file_path)


def merge_default_records(
    entry_ids: list[str], metrics: MetricsFile, *, now_date: str | None = None
) -> tuple[dict[str, MetricsRecord], list[str]]:
    """Fill missing metrics records with zeroed defaults.

    Args:
        entry_ids: All curated entry ids.
        metrics: Existing metrics file.
        now_date: Snapshot date for defaults; defaults to UTC today.

    Returns:
        tuple[dict[str, MetricsRecord], list[str]]: Complete record mapping and ids
        whose metrics were synthesized.

    Examples:
        ```python
        records, missing = merge_default_records(["a"], MetricsFile(1, "", {}))
        ```
    """
    stamp = now_date or today_utc()
    result: dict[str, MetricsRecord] = {}
    missing: list[str] = []
    for entry_id in entry_ids:
        if entry_id in metrics.entries:
            result[entry_id] = metrics.entries[entry_id]
        else:
            result[entry_id] = default_record(stamp)
            missing.append(entry_id)
    return result, missing
