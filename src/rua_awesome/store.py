"""SQLite storage for entries, tags, metrics, and full-text search."""

from __future__ import annotations

import json
import math
import sqlite3
from pathlib import Path
from typing import Any

from .atomic import replace_atomic, temporary_sibling
from .config import SCHEMA_VERSION
from .heat import (
    MAX_CITATION_COUNT,
    MAX_HEAT_SCORE,
    MAX_SIGNAL_VALUE,
)
from .metrics import MetricsRecord
from .models import SOURCE_TYPES, Entry
from .taxonomy import Taxonomy

SCHEMA_SQL = """
CREATE TABLE meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE entries (
    id TEXT PRIMARY KEY,
    source_type TEXT NOT NULL CHECK (source_type IN ('journal', 'conference', 'blog', 'social', 'video')),
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    authors TEXT NOT NULL,
    date TEXT NOT NULL,
    venue TEXT NOT NULL,
    venue_type TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    tldr TEXT NOT NULL,
    links TEXT NOT NULL,
    arxiv_id TEXT,
    doi TEXT,
    language TEXT NOT NULL DEFAULT 'en',
    featured INTEGER NOT NULL DEFAULT 0 CHECK (featured IN (0, 1)),
    citation_count INTEGER NOT NULL DEFAULT 0 CHECK (citation_count >= 0),
    citation_source TEXT NOT NULL DEFAULT 'none',
    citation_updated_at TEXT NOT NULL DEFAULT '',
    heat_score REAL NOT NULL DEFAULT 0 CHECK (heat_score >= 0),
    heat_level TEXT NOT NULL DEFAULT 'cold' CHECK (heat_level IN ('cold', 'warm', 'hot', 'blazing')),
    heat_updated_at TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL
);

CREATE TABLE tags (
    id TEXT PRIMARY KEY,
    dimension TEXT NOT NULL,
    slug TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    entry_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE entry_tags (
    entry_id TEXT NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    tag_id TEXT NOT NULL REFERENCES tags(id),
    position INTEGER NOT NULL,
    PRIMARY KEY (entry_id, tag_id)
);

CREATE TABLE metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id TEXT NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    metric TEXT NOT NULL,
    value REAL NOT NULL CHECK (value >= 0),
    url TEXT,
    collected_at TEXT,
    UNIQUE (entry_id, source, metric)
);

CREATE INDEX idx_entries_source_date ON entries (source_type, date DESC);
CREATE INDEX idx_entries_date ON entries (date DESC);
CREATE INDEX idx_entries_citations ON entries (citation_count DESC);
CREATE INDEX idx_entries_heat ON entries (heat_score DESC);
CREATE INDEX idx_entry_tags_tag ON entry_tags (tag_id, entry_id);
CREATE INDEX idx_metrics_entry ON metrics (entry_id);
"""

FTS_SQL = """
CREATE VIRTUAL TABLE entries_fts USING fts5(
    id UNINDEXED,
    title,
    tldr,
    venue,
    authors,
    tags
);
"""


def _sqlite_integer(value: Any, *, label: str) -> int:
    """Validate a non-negative value for an SQLite INTEGER column.

    Args:
        value: Candidate citation count.
        label: Field label included in error messages.

    Returns:
        int: Validated SQLite INTEGER value.

    Raises:
        ValueError: If the value is outside the signed 64-bit SQLite range.

    Examples:
        ```python
        _sqlite_integer(12, label="demo: citations.count")
        # 12
        ```
    """
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or value < 0
        or value > MAX_CITATION_COUNT
    ):
        raise ValueError(
            f"{label} must be a non-negative integer no greater than {MAX_CITATION_COUNT}."
        )
    return value


def _sqlite_real(value: Any, *, label: str, maximum: float) -> float:
    """Validate and convert a non-negative value for an SQLite REAL column.

    Args:
        value: Candidate numeric value.
        label: Field label included in error messages.
        maximum: Inclusive upper bound for the accepted range.

    Returns:
        float: Finite SQLite REAL value.

    Raises:
        ValueError: If the value is not a finite non-negative representable number.

    Examples:
        ```python
        _sqlite_real(12, label="demo: heat.score", maximum=MAX_HEAT_SCORE)
        # 12.0
        ```
    """
    message = (
        f"{label} must be a finite non-negative number no greater than {maximum:.17g}."
    )
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(message)
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(message)
    if value < 0 or value > maximum:
        raise ValueError(message)
    converted = float(value)
    if not math.isfinite(converted):
        raise ValueError(message)
    return converted


def write_database(
    path: Path | str,
    entries: list[Entry],
    records: dict[str, MetricsRecord],
    taxonomy: Taxonomy,
    *,
    generated_at: str,
) -> None:
    """Rebuild the SQLite database atomically from validated data.

    Args:
        path: Destination SQLite file path.
        entries: Validated entries sorted in display order.
        records: Metrics records keyed by entry id.
        taxonomy: Tag vocabulary.
        generated_at: ISO timestamp stored in the database metadata.

    Returns:
        None: Writes the database file in place.

    Raises:
        ValueError: If a metric value cannot be represented safely by SQLite.

    Examples:
        ```python
        write_database("data/rua.sqlite", entries, records, taxonomy, generated_at=now)
        ```
    """
    db_path = Path(path)
    storage_values: dict[
        str, tuple[int, float, list[tuple[dict[str, Any], float]]]
    ] = {}
    for entry in entries:
        record = records[entry.id]
        signal_values: list[tuple[dict[str, Any], float]] = []
        for index, signal in enumerate(record.signals):
            source = str(signal.get("source", ""))
            metric = str(signal.get("metric", ""))
            value = _sqlite_real(
                signal.get("value", 0) or 0,
                label=f"{entry.id}: signals[{index}]: Signal '{source}/{metric}' value",
                maximum=MAX_SIGNAL_VALUE,
            )
            signal_values.append((signal, value))
        storage_values[entry.id] = (
            _sqlite_integer(record.citations, label=f"{entry.id}: citations.count"),
            _sqlite_real(
                record.heat_score,
                label=f"{entry.id}: heat.score",
                maximum=MAX_HEAT_SCORE,
            ),
            signal_values,
        )

    with temporary_sibling(db_path) as tmp_path:
        connection = sqlite3.connect(tmp_path)
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript(SCHEMA_SQL)
            fts_enabled = True
            try:
                connection.executescript(FTS_SQL)
            except sqlite3.OperationalError:
                fts_enabled = False

            tag_counts: dict[str, int] = {tag_id: 0 for tag_id in taxonomy.tags}
            for entry in entries:
                for tag_id in entry.tags:
                    tag_counts[tag_id] = tag_counts.get(tag_id, 0) + 1

            for tag in taxonomy.tags.values():
                connection.execute(
                    "INSERT INTO tags (id, dimension, slug, name, description, entry_count) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        tag.id,
                        tag.dimension,
                        tag.slug,
                        tag.name,
                        tag.description,
                        tag_counts.get(tag.id, 0),
                    ),
                )

            for entry in entries:
                record = records[entry.id]
                citation_count, heat_score, signal_values = storage_values[entry.id]
                connection.execute(
                    "INSERT INTO entries ("
                    "id, source_type, kind, title, authors, date, venue, venue_type, url, tldr, "
                    "links, arxiv_id, doi, language, featured, citation_count, citation_source, "
                    "citation_updated_at, heat_score, heat_level, heat_updated_at, tags"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        entry.id,
                        entry.source_type,
                        entry.kind,
                        entry.title,
                        json.dumps(list(entry.authors), ensure_ascii=False),
                        entry.date,
                        entry.venue,
                        entry.venue_type,
                        entry.url,
                        entry.tldr,
                        json.dumps(entry.links, ensure_ascii=False),
                        entry.arxiv,
                        entry.doi,
                        entry.language,
                        1 if entry.featured else 0,
                        citation_count,
                        record.citation_source,
                        record.citation_updated_at,
                        heat_score,
                        record.heat_level,
                        record.heat_updated_at,
                        json.dumps(list(entry.tags), ensure_ascii=False),
                    ),
                )
                for position, tag_id in enumerate(entry.tags):
                    connection.execute(
                        "INSERT INTO entry_tags (entry_id, tag_id, position) VALUES (?, ?, ?)",
                        (entry.id, tag_id, position),
                    )
                for signal, value in signal_values:
                    connection.execute(
                        "INSERT INTO metrics (entry_id, source, metric, value, url, collected_at) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (
                            entry.id,
                            str(signal.get("source", "")),
                            str(signal.get("metric", "")),
                            value,
                            signal.get("url"),
                            signal.get("collected_at"),
                        ),
                    )
                if fts_enabled:
                    connection.execute(
                        "INSERT INTO entries_fts (id, title, tldr, venue, authors, tags) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (
                            entry.id,
                            entry.title,
                            entry.tldr,
                            entry.venue,
                            " ".join(entry.authors),
                            " ".join(tag.split("/", 1)[-1] for tag in entry.tags),
                        ),
                    )

            meta = {
                "schema_version": str(SCHEMA_VERSION),
                "generated_at": generated_at,
                "entry_count": str(len(entries)),
                "source_types": ",".join(SOURCE_TYPES),
                "fts_enabled": "1" if fts_enabled else "0",
            }
            connection.executemany(
                "INSERT INTO meta (key, value) VALUES (?, ?)", sorted(meta.items())
            )
            connection.commit()
            connection.execute("VACUUM")
        finally:
            connection.close()
        replace_atomic(tmp_path, db_path)


def query_database(
    path: Path | str, sql: str, params: tuple[Any, ...] = ()
) -> list[dict[str, Any]]:
    """Run a read-only query and return rows as dictionaries.

    Args:
        path: SQLite database path.
        sql: SQL query text.
        params: Positional query parameters.

    Returns:
        list[dict[str, Any]]: Rows keyed by column name.

    Examples:
        ```python
        query_database("data/rua.sqlite", "SELECT COUNT(*) AS n FROM entries")
        ```
    """
    connection = sqlite3.connect(f"file:{Path(path)}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(sql, params).fetchall()
    finally:
        connection.close()
    return [dict(row) for row in rows]
