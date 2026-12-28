"""Metrics snapshot loading, validation, and defaults."""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

from .atomic import repository_lock, write_text_atomic
from .heat import (
    MAX_CITATION_COUNT,
    MAX_HEAT_SCORE,
    WEIGHT_BY_SIGNAL,
    compute_heat,
    validate_signal,
)
from .models import ValidationError, is_valid_http_url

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
_MISSING_METRICS_DIGEST = "missing"
METRICS_TOP_LEVEL_KEYS = ("schema_version", "generated_at", "entries")


def _metrics_text_digest(text: str) -> str:
    """Return a content digest for serialized metrics text.

    Args:
        text: Complete UTF-8 metrics document.

    Returns:
        str: Prefixed SHA-256 digest used for optimistic concurrency checks.

    Examples:
        ```python
        _metrics_text_digest("schema_version: 1")
        ```
    """
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _metrics_file_digest(path: Path) -> str:
    """Read the current metrics content digest without validating its contents.

    Args:
        path: Metrics YAML path.

    Returns:
        str: Content digest, or ``"missing"`` when the file does not exist.

    Examples:
        ```python
        digest = _metrics_file_digest(Path("data/metrics.yml"))
        ```
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return _MISSING_METRICS_DIGEST
    return _metrics_text_digest(text)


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
        citation_url: Optional citation page URL.
    """

    citations: int = 0
    citation_source: str = "none"
    citation_updated_at: str = ""
    signals: list[dict[str, Any]] = field(default_factory=list)
    heat_score: float = 0.0
    heat_level: str = "cold"
    heat_updated_at: str = ""
    updated_at: str = ""
    citation_url: str | None = None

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
                **({"url": self.citation_url} if self.citation_url is not None else {}),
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
        source_digest: Content digest captured by :func:`load_metrics` for
            optimistic concurrency checks; ``None`` disables that check for
            programmatically constructed files. Not part of the YAML payload.
    """

    schema_version: int
    generated_at: str
    entries: dict[str, MetricsRecord]
    source_digest: str | None = field(default=None, repr=False, compare=False)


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
    unknown = sorted(set(raw) - allowed_top, key=str)
    if unknown:
        errors.append(
            f"{entry_id}: unknown metrics field(s) {', '.join(str(key) for key in unknown)}."
        )
    errors.extend(
        f"{entry_id}: " + message
        for message in validate_date_string(raw.get("updated_at"), label="updated_at")
    )

    citations = raw.get("citations")
    citation_count = 0
    citation_source = "none"
    citation_updated_at = str(raw.get("updated_at", ""))
    citation_url: str | None = None
    if not isinstance(citations, dict):
        errors.append(f"{entry_id}: 'citations' must be a mapping.")
    else:
        unknown_cit = sorted(
            set(citations) - {"count", "source", "updated_at", "url"},
            key=str,
        )
        if unknown_cit:
            errors.append(
                f"{entry_id}: unknown citations field(s) "
                f"{', '.join(str(key) for key in unknown_cit)}."
            )
        count = citations.get("count")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            errors.append(f"{entry_id}: citations.count must be a non-negative integer.")
        elif count > MAX_CITATION_COUNT:
            errors.append(
                f"{entry_id}: citations.count must be a non-negative integer no greater than "
                f"{MAX_CITATION_COUNT}."
            )
        else:
            citation_count = count
        source = citations.get("source")
        if not isinstance(source, str) or source not in CITATION_SOURCES:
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
        # 复用条目校验的安全 URL 解析，避免畸形 IPv6 括号抛出 ValueError。
        if url is not None and not is_valid_http_url(url):
            errors.append(f"{entry_id}: citations.url must be an http(s) URL when present.")
        elif isinstance(url, str):
            citation_url = url

    signals_raw = raw.get("signals", [])
    signals: list[dict[str, Any]] = []
    if signals_raw is None:
        signals_raw = []
    if not isinstance(signals_raw, list):
        errors.append(f"{entry_id}: 'signals' must be a list.")
    else:
        seen_pairs: set[tuple[str, str]] = set()
        for index, signal in enumerate(signals_raw):
            signal_errors = validate_signal(signal)
            for message in signal_errors:
                errors.append(f"{entry_id}: signals[{index}]: {message}")
            if isinstance(signal, dict):
                pair = (str(signal.get("source", "")), str(signal.get("metric", "")))
                if pair in seen_pairs:
                    errors.append(
                        f"{entry_id}: duplicate signal '{pair[0]}/{pair[1]}'; keep one per metric."
                    )
                seen_pairs.add(pair)
                if (pair[0], pair[1]) in WEIGHT_BY_SIGNAL and not any(
                    "value must be" in message for message in signal_errors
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
        unknown_heat = sorted(
            set(heat) - {"score", "level", "updated_at"},
            key=str,
        )
        if unknown_heat:
            errors.append(
                f"{entry_id}: unknown heat field(s) "
                f"{', '.join(str(key) for key in unknown_heat)}."
            )
        score = heat.get("score")
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            errors.append(f"{entry_id}: heat.score must be a non-negative number.")
        elif isinstance(score, float) and not math.isfinite(score):
            errors.append(f"{entry_id}: heat.score must be a finite non-negative number.")
        elif score < 0:
            errors.append(f"{entry_id}: heat.score must be a non-negative number.")
        elif score > MAX_HEAT_SCORE:
            errors.append(
                f"{entry_id}: heat.score must be a finite non-negative number no greater than "
                f"{MAX_HEAT_SCORE:.17g}."
            )
        else:
            heat_score = float(score)
        level = heat.get("level")
        if not isinstance(level, str) or level not in {"cold", "warm", "hot", "blazing"}:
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
            citation_url=citation_url,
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
        MetricsFile: Parsed metrics file; an empty file when the path does not exist
            or contains no mapping.

    Raises:
        ValidationError: If the file is malformed, has unknown top-level fields,
            or omits the required ``entries`` mapping.

    Examples:
        ```python
        metrics = load_metrics("data/metrics.yml")
        ```
    """
    file_path = Path(path)
    if not file_path.exists():
        return MetricsFile(
            schema_version=1,
            generated_at=now_utc(),
            entries={},
            source_digest=_MISSING_METRICS_DIGEST,
        )
    text = file_path.read_text(encoding="utf-8")
    digest = _metrics_text_digest(text)
    try:
        raw: Any = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValidationError([f"Metrics YAML is invalid: {exc}"]) from exc
    if raw is None:
        return MetricsFile(
            schema_version=1,
            generated_at=now_utc(),
            entries={},
            source_digest=digest,
        )
    if not isinstance(raw, dict):
        raise ValidationError(["Metrics file must contain a mapping."])
    errors: list[str] = []
    unknown_top = sorted(set(raw) - set(METRICS_TOP_LEVEL_KEYS), key=str)
    if unknown_top:
        errors.append(
            "Metrics has unknown top-level field(s) "
            f"{', '.join(str(key) for key in unknown_top)}; "
            f"allowed: {', '.join(METRICS_TOP_LEVEL_KEYS)}."
        )
    schema_version = raw.get("schema_version")
    if (
        isinstance(schema_version, bool)
        or not isinstance(schema_version, int)
        or schema_version != 1
    ):
        errors.append("Metrics 'schema_version' must be 1.")
    generated_at = raw.get("generated_at", "")
    if not isinstance(generated_at, str) or not generated_at:
        errors.append("Metrics 'generated_at' must be an ISO timestamp string.")
    if "entries" not in raw:
        errors.append("Metrics is missing required top-level field 'entries'.")
        entries_raw: Any = {}
    else:
        entries_raw = raw["entries"]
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
    return MetricsFile(
        schema_version=1,
        generated_at=str(generated_at),
        entries=records,
        source_digest=digest,
    )


def save_metrics(path: Path | str, metrics: MetricsFile) -> None:
    """Write ``data/metrics.yml`` in stable id order.

    Args:
        path: Destination YAML path.
        metrics: Metrics file to serialize. When :attr:`MetricsFile.source_digest`
            is present, the save fails if the on-disk content changed since it was
            loaded.

    Returns:
        None: Writes the file in place.

    Raises:
        ValidationError: If the on-disk metrics changed after ``metrics`` was
            loaded, preventing a stale whole-file overwrite.

    Examples:
        ```python
        save_metrics("data/metrics.yml", metrics)
        ```
    """
    file_path = Path(path)
    lock_root = (
        file_path.parent.parent if file_path.parent.name == "data" else file_path.parent
    )
    with repository_lock(lock_root):
        current_digest = _metrics_file_digest(file_path)
        if (
            metrics.source_digest is not None
            and current_digest != metrics.source_digest
        ):
            raise ValidationError(
                [
                    "Metrics conflict: data/metrics.yml changed after it was loaded; "
                    "refusing to overwrite external changes."
                ]
            )
        file_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": 1,
            "generated_at": metrics.generated_at,
            "entries": {
                entry_id: metrics.entries[entry_id].to_dict()
                for entry_id in sorted(metrics.entries)
            },
        }
        text = yaml.safe_dump(
            payload,
            sort_keys=False,
            allow_unicode=True,
            width=100,
        )
        write_text_atomic(file_path, text)
        metrics.source_digest = _metrics_text_digest(text)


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
