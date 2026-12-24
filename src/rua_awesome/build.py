"""Repository loading, artifact generation, exports, and statistics."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from .atomic import repository_lock
from .atomic import write_text_atomic as _write_text_atomic
from .config import SCHEMA_VERSION, RepoPaths
from .metrics import (
    MetricsFile,
    MetricsRecord,
    load_metrics,
    merge_default_records,
    now_utc,
)
from .models import (
    SOURCE_TYPES,
    Entry,
    ValidationError,
    find_duplicate_errors,
    parse_entry,
)
from .render import render_readme, render_tags_doc
from .site import write_site
from .store import write_database
from .taxonomy import Taxonomy, load_taxonomy

CSV_COLUMNS = [
    "id",
    "source_type",
    "kind",
    "title",
    "authors",
    "date",
    "venue",
    "venue_type",
    "url",
    "tldr",
    "tags",
    "links",
    "arxiv",
    "doi",
    "language",
    "featured",
    "citation_count",
    "citation_source",
    "citation_updated_at",
    "heat_score",
    "heat_level",
    "heat_updated_at",
]

CSV_FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r", "\n")


def csv_safe_cell(value: Any) -> Any:
    r"""Neutralize spreadsheet formula triggers in one CSV cell value.

    Spreadsheet applications treat a cell whose first character is ``=``, ``+``,
    ``-``, ``@``, a tab, or a line break as a formula before quoting is
    considered. Text cells starting with one of those characters are prefixed
    with a single quote so the exported CSV opens as inert text. Non-string and
    ordinary cell values pass through unchanged.

    Args:
        value: One cell value destined for the CSV export.

    Returns:
        Any: Quote-prefixed text for formula-like strings, otherwise the input.

    Examples:
        ```python
        csv_safe_cell("=1+1")
        # "'=1+1"
        csv_safe_cell("plain")
        # 'plain'
        ```
    """
    if isinstance(value, str) and value.startswith(CSV_FORMULA_TRIGGERS):
        return f"'{value}"
    return value


@dataclass
class RepositoryState:
    """Validated repository data loaded from YAML files.

    Attributes:
        paths: Resolved repository paths.
        taxonomy: Loaded tag taxonomy.
        entries: Validated entries in deterministic order.
        records: Complete metrics records including zeroed defaults.
        raw_metrics: Metrics file exactly as loaded from disk.
        missing_metrics: Entry ids without a record in ``data/metrics.yml``.
        errors: Blocking validation errors.
        warnings: Non-blocking validation warnings.
    """

    paths: RepoPaths
    taxonomy: Taxonomy
    entries: list[Entry]
    records: dict[str, MetricsRecord]
    raw_metrics: MetricsFile
    missing_metrics: list[str]
    errors: list[str]
    warnings: list[str]


@dataclass
class BuildResult:
    """Summary returned by :func:`build_all`.

    Attributes:
        generated_at: ISO timestamp used for the build.
        stats: Statistics mapping written to ``stats.json``.
        warnings: Non-blocking warnings collected during loading.
        missing_metrics: Entry ids that received synthesized default metrics.
        paths: Resolved repository paths.
    """

    generated_at: str
    stats: dict[str, Any]
    warnings: list[str]
    missing_metrics: list[str]
    paths: RepoPaths


def write_text_atomic(path: Path | str, text: str) -> None:
    r"""Write UTF-8 text through a temporary sibling file.

    Args:
        path: Destination file path.
        text: Complete file content.

    Returns:
        None: Writes the file in place.

    Examples:
        ```python
        write_text_atomic("README.md", "# Title")
        ```
    """
    _write_text_atomic(path, text)


def sort_entries(entries: list[Entry]) -> list[Entry]:
    """Sort entries by source section, date descending, then title.

    Args:
        entries: Entries to sort.

    Returns:
        list[Entry]: New sorted list without mutating the input.

    Examples:
        ```python
        sort_entries(entries)
        ```
    """
    order = {source: index for index, source in enumerate(SOURCE_TYPES)}

    def sort_key(entry: Entry) -> tuple[int, str, str]:
        """Build a deterministic display key for one entry.

        Args:
            entry: Entry to derive a key from.

        Returns:
            tuple[int, str, str]: Section index, inverted date marker, and lowercase title.

        Examples:
            ```python
            sort_key(entry)
            ```
        """
        inverted = "".join(chr(0x10FFFF - ord(char)) for char in entry.date)
        return (order.get(entry.source_type, 99), inverted, entry.title.lower())

    return sorted(entries, key=sort_key)


def load_entries(
    paths: RepoPaths,
    taxonomy: Taxonomy,
    *,
    today: date | None = None,
) -> tuple[list[Entry], list[str], list[str]]:
    """Load and validate every entry YAML file.

    Args:
        paths: Resolved repository paths.
        taxonomy: Tag taxonomy used to validate tag ids.
        today: Reference date for future-date checks; defaults to UTC today.

    Returns:
        tuple[list[Entry], list[str], list[str]]: Valid entries, errors, and warnings.

    Examples:
        ```python
        entries, errors, warnings = load_entries(paths, taxonomy)
        ```
    """
    entries: list[Entry] = []
    errors: list[str] = []
    warnings: list[str] = []
    if not paths.entries_dir.exists():
        return [], [f"Entries directory not found: {paths.entries_dir}"], []

    known_dirs = set(SOURCE_TYPES)
    for child in sorted(paths.entries_dir.iterdir()):
        if child.is_dir() and child.name not in known_dirs and not child.name.startswith("."):
            warnings.append(f"Ignoring unknown directory under data/entries/: {child.name}/")

    for source_type in SOURCE_TYPES:
        source_dir = paths.entries_dir / source_type
        if not source_dir.exists():
            continue
        for file_path in sorted(source_dir.iterdir()):
            if file_path.name.startswith(".") or file_path.suffix not in {".yml", ".yaml"}:
                if file_path.is_file():
                    warnings.append(f"Ignoring non-YAML file: {file_path.relative_to(paths.root)}")
                continue
            relative = file_path.relative_to(paths.root).as_posix()
            try:
                raw = yaml.safe_load(file_path.read_text(encoding="utf-8"))
            except UnicodeDecodeError as exc:
                errors.append(
                    f"{relative}: file is not valid UTF-8 ({exc}). "
                    "Re-save the file with UTF-8 encoding."
                )
                continue
            except yaml.YAMLError as exc:
                errors.append(f"{relative}: invalid YAML: {exc}")
                continue
            if not isinstance(raw, dict):
                errors.append(f"{relative}: file must contain a YAML mapping.")
                continue
            entry, entry_errors = parse_entry(
                raw,
                tag_ids=taxonomy.tag_ids,
                today=today,
                expected_id=file_path.stem,
                expected_source_type=source_type,
            )
            for message in entry_errors:
                errors.append(f"{relative}: {message}")
            if entry is not None:
                entries.append(entry)

    duplicates = find_duplicate_errors(entries)
    errors.extend(duplicates)
    return sort_entries(entries), errors, warnings


def load_repository(
    root: Path | str,
    *,
    today: date | None = None,
    strict_heat: bool = True,
) -> RepositoryState:
    """Load taxonomy, entries, and metrics and assemble a repository state.

    Args:
        root: Repository root directory.
        today: Reference date for future-date checks; defaults to UTC today.
        strict_heat: Whether stored heat must match recomputation.
            ``True`` rejects stale heat snapshots; ``False`` accepts them as stored.
            Defaults to ``True``.

    Returns:
        RepositoryState: Loaded data plus validation errors and warnings.

    Raises:
        ValidationError: If the taxonomy file is missing or invalid.

    Examples:
        ```python
        state = load_repository(".")
        ```
    """
    paths = RepoPaths.from_root(root)
    taxonomy = load_taxonomy(paths.taxonomy_path)
    entries, entry_errors, warnings = load_entries(paths, taxonomy, today=today)
    errors = list(entry_errors)

    metrics = MetricsFile(schema_version=1, generated_at=now_utc(), entries={})
    try:
        metrics = load_metrics(paths.metrics_path, strict_heat=strict_heat)
    except ValidationError as exc:
        errors.extend(f"data/metrics.yml: {message}" for message in exc.errors)

    entry_ids = [entry.id for entry in entries]
    entry_id_set = set(entry_ids)
    for stale_id in sorted(set(metrics.entries) - entry_id_set):
        warnings.append(
            f"data/metrics.yml: metrics for unknown entry '{stale_id}' (ignored until entry returns)."
        )

    records, missing_metrics = merge_default_records(entry_ids, metrics)
    warnings.extend(
        f"metrics pending for '{entry_id}': bot will populate citations and social heat after merge "
        "(zeroed defaults used in this build)."
        for entry_id in missing_metrics
    )
    return RepositoryState(
        paths=paths,
        taxonomy=taxonomy,
        entries=entries,
        records=records,
        raw_metrics=metrics,
        missing_metrics=missing_metrics,
        errors=errors,
        warnings=warnings,
    )


def build_stats(
    entries: list[Entry],
    records: dict[str, MetricsRecord],
    taxonomy: Taxonomy,
    *,
    generated_at: str,
    missing_metrics: list[str] | None = None,
) -> dict[str, Any]:
    """Compute summary statistics for exports and the README footer.

    Args:
        entries: Validated entries.
        records: Complete metrics records.
        taxonomy: Tag vocabulary.
        generated_at: ISO timestamp of the build.
        missing_metrics: Entry ids using synthesized default metrics.

    Returns:
        dict[str, Any]: JSON-serializable summary statistics.

    Examples:
        ```python
        stats = build_stats(entries, records, taxonomy, generated_at=now)
        ```
    """
    by_source = {source: 0 for source in SOURCE_TYPES}
    by_kind: dict[str, int] = {}
    by_venue_type: dict[str, int] = {}
    by_tag: dict[str, int] = {tag_id: 0 for tag_id in taxonomy.tags}
    total_citations = 0
    with_signals = 0
    featured = 0
    for entry in entries:
        by_source[entry.source_type] = by_source.get(entry.source_type, 0) + 1
        by_kind[entry.kind] = by_kind.get(entry.kind, 0) + 1
        by_venue_type[entry.venue_type] = by_venue_type.get(entry.venue_type, 0) + 1
        if entry.featured:
            featured += 1
        for tag_id in entry.tags:
            by_tag[tag_id] = by_tag.get(tag_id, 0) + 1
        record = records[entry.id]
        total_citations += record.citations
        if record.signals:
            with_signals += 1
    top_tags = sorted(
        (
            {"tag": tag_id, "count": count}
            for tag_id, count in by_tag.items()
            if count > 0
        ),
        key=lambda item: (-item["count"], item["tag"]),
    )
    return {
        "generated_at": generated_at,
        "total_entries": len(entries),
        "featured_entries": featured,
        "by_source_type": by_source,
        "by_kind": dict(sorted(by_kind.items())),
        "by_venue_type": dict(sorted(by_venue_type.items())),
        "by_tag": dict(sorted(by_tag.items())),
        "top_tags": top_tags[:30],
        "total_citations": total_citations,
        "entries_with_social_signals": with_signals,
        "missing_metrics": list(missing_metrics or []),
    }


def export_rows(
    entries: list[Entry],
    records: dict[str, MetricsRecord],
) -> list[dict[str, Any]]:
    """Build flattened export rows ordered for display.

    Args:
        entries: Validated entries in display order.
        records: Complete metrics records.

    Returns:
        list[dict[str, Any]]: One dictionary per entry suitable for JSON and CSV.

    Examples:
        ```python
        rows = export_rows(entries, records)
        ```
    """
    rows: list[dict[str, Any]] = []
    for entry in entries:
        record = records[entry.id]
        row = entry.to_dict()
        row.update(
            {
                "citation_count": record.citations,
                "citation_source": record.citation_source,
                "citation_updated_at": record.citation_updated_at,
                "heat_score": record.heat_score,
                "heat_level": record.heat_level,
                "heat_updated_at": record.heat_updated_at,
                "signals": list(record.signals),
            }
        )
        rows.append(row)
    return rows


def write_exports(
    paths: RepoPaths,
    entries: list[Entry],
    records: dict[str, MetricsRecord],
    stats: dict[str, Any],
) -> None:
    """Write JSON, CSV, and statistics exports.

    Args:
        paths: Resolved repository paths.
        entries: Validated entries in display order.
        records: Complete metrics records.
        stats: Statistics mapping from :func:`build_stats`.

    Returns:
        None: Writes files under ``data/exports/``.

    Examples:
        ```python
        write_exports(paths, entries, records, stats)
        ```
    """
    paths.exports_dir.mkdir(parents=True, exist_ok=True)
    rows = export_rows(entries, records)
    write_text_atomic(
        paths.exports_dir / "entries.json",
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n",
    )
    csv_path = paths.exports_dir / "entries.csv"
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(
        buffer,
        fieldnames=CSV_COLUMNS,
        extrasaction="ignore",
        lineterminator="\n",
    )
    writer.writeheader()
    for row in rows:
        csv_row = {
            **row,
            "authors": "; ".join(row["authors"]),
            "tags": ";".join(row["tags"]),
            "links": json.dumps(row["links"], ensure_ascii=False, sort_keys=True),
            "arxiv": row.get("arxiv") or "",
            "doi": row.get("doi") or "",
            "featured": "true" if row.get("featured") else "false",
        }
        writer.writerow({key: csv_safe_cell(value) for key, value in csv_row.items()})
    write_text_atomic(csv_path, buffer.getvalue())
    write_text_atomic(
        paths.exports_dir / "stats.json",
        json.dumps(stats, ensure_ascii=False, indent=2) + "\n",
    )


def build_all(
    root: Path | str,
    *,
    generated_at: str | None = None,
    today: date | None = None,
    strict_heat: bool = True,
) -> BuildResult:
    """Validate data and regenerate database, exports, docs, and website sources.

    Args:
        root: Repository root directory.
        generated_at: ISO timestamp to record; defaults to the current UTC time.
        today: Reference date for future-date checks; defaults to UTC today.
        strict_heat: Whether stored heat must match recomputation.
            ``True`` rejects stale snapshots; ``False`` trusts them. Defaults to ``True``.

    Returns:
        BuildResult: Build summary and statistics.

    Raises:
        ValidationError: If any entry, taxonomy, metrics, or duplicate check fails.

    Examples:
        ```python
        result = build_all(".")
        result.stats["total_entries"]
        ```
    """
    stamp = generated_at or now_utc()
    with repository_lock(root):
        state = load_repository(root, today=today, strict_heat=strict_heat)
        if state.errors:
            raise ValidationError(state.errors)

        stats = build_stats(
            state.entries,
            state.records,
            state.taxonomy,
            generated_at=stamp,
            missing_metrics=state.missing_metrics,
        )
        write_database(
            state.paths.db_path,
            state.entries,
            state.records,
            state.taxonomy,
            generated_at=stamp,
        )
        write_exports(state.paths, state.entries, state.records, stats)
        write_text_atomic(
            state.paths.readme_path,
            render_readme(
                state.entries,
                state.records,
                state.taxonomy,
                stats=stats,
                generated_at=stamp,
            ),
        )
        write_text_atomic(
            state.paths.tags_doc_path,
            render_tags_doc(state.taxonomy, state.entries, generated_at=stamp),
        )
        write_site(
            state.paths,
            state.entries,
            state.records,
            state.taxonomy,
            stats,
            generated_at=stamp,
        )
    return BuildResult(
        generated_at=stamp,
        stats=stats,
        warnings=state.warnings,
        missing_metrics=state.missing_metrics,
        paths=state.paths,
    )


def schema_version() -> int:
    """Return the dataset schema version constant.

    Returns:
        int: Current schema version.

    Examples:
        ```python
        schema_version()
        # 1
        ```
    """
    return SCHEMA_VERSION
