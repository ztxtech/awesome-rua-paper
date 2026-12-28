"""Concurrency and failure regressions for metrics refresh commits."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from rua_awesome import atomic
from rua_awesome.config import RepoPaths
from rua_awesome.crawlers import citations
from rua_awesome.crawlers import discover as discover_module
from rua_awesome.crawlers import metrics as refresh
from rua_awesome.heat import compute_heat
from rua_awesome.metrics import MetricsFile, MetricsRecord, load_metrics, save_metrics
from rua_awesome.models import ValidationError


def _taxonomy_payload() -> dict[str, Any]:
    """Build the minimal taxonomy used by refresh test repositories.

    Returns:
        dict[str, Any]: Parseable taxonomy mapping.

    Examples:
        ```python
        payload = _taxonomy_payload()
        ```
    """
    dimensions = {
        "topic": ["robot-use-agents"],
        "artifact": ["paper"],
        "platform": ["arxiv"],
    }
    return {
        "schema_version": 1,
        "dimensions": {
            name: {
                "name": name.title(),
                "description": f"Test dimension for {name}.",
                "tags": {
                    slug: {
                        "name": slug.replace("-", " ").title(),
                        "description": f"Test tag for {slug}.",
                    }
                    for slug in slugs
                },
            }
            for name, slugs in dimensions.items()
        },
    }


def _record() -> MetricsRecord:
    """Build a valid metrics record without signals.

    Returns:
        MetricsRecord: Record whose heat matches an empty signal list.

    Examples:
        ```python
        record = _record()
        ```
    """
    heat = compute_heat(0, [])
    return MetricsRecord(
        heat_score=heat["score"],
        heat_level=heat["level"],
        citation_updated_at="2026-01-01",
        heat_updated_at="2026-01-01",
        updated_at="2026-01-01",
    )


def _record_with_stars(value: int) -> MetricsRecord:
    """Build a valid metrics record with one GitHub stars signal.

    Args:
        value: GitHub star count.

    Returns:
        MetricsRecord: Record whose heat matches the signal.

    Examples:
        ```python
        record = _record_with_stars(100)
        ```
    """
    signals = [
        {
            "source": "github",
            "metric": "stars",
            "value": value,
            "url": "https://github.com/example/project",
            "collected_at": "2026-01-01T00:00:00Z",
        }
    ]
    heat = compute_heat(0, signals)
    return MetricsRecord(
        signals=signals,
        heat_score=heat["score"],
        heat_level=heat["level"],
        citation_updated_at="2026-01-01",
        heat_updated_at="2026-01-01",
        updated_at="2026-01-01",
    )


def _write_repo(root: Path) -> RepoPaths:
    """Create a valid two-entry repository with an initial metrics snapshot.

    Args:
        root: Temporary repository root.

    Returns:
        RepoPaths: Resolved paths for the temporary repository.

    Examples:
        ```python
        paths = _write_repo(tmp_path)
        ```
    """
    paths = RepoPaths.from_root(root)
    (paths.entries_dir / "journal").mkdir(parents=True)
    paths.taxonomy_path.write_text(
        yaml.safe_dump(_taxonomy_payload(), sort_keys=False),
        encoding="utf-8",
    )
    for index, entry_id in enumerate(("demo", "second")):
        arxiv_id = f"2612.{10000 + index:05d}"
        entry = {
            "id": entry_id,
            "source_type": "journal",
            "kind": "paper",
            "title": f"Refresh concurrency study {entry_id}",
            "authors": ["Test Author"],
            "date": "2026-01-10",
            "venue": "arXiv",
            "venue_type": "preprint",
            "url": f"https://arxiv.org/abs/{arxiv_id}",
            "tldr": "This paper studies reliable refresh behavior for robot-use agents.",
            "tags": [
                "topic/robot-use-agents",
                "artifact/paper",
                "platform/arxiv",
            ],
            "links": {},
            "arxiv": arxiv_id,
            "language": "en",
            "featured": False,
        }
        (paths.entries_dir / "journal" / f"{entry_id}.yml").write_text(
            yaml.safe_dump(entry, sort_keys=False),
            encoding="utf-8",
        )
    save_metrics(
        paths.metrics_path,
        MetricsFile(
            schema_version=1,
            generated_at="2026-01-01T00:00:00Z",
            entries={"demo": _record(), "second": _record()},
        ),
    )
    return paths


def _star_value(record: MetricsRecord) -> int | None:
    """Return the record's GitHub star count when present.

    Args:
        record: Stored metrics record.

    Returns:
        int | None: Star count, or ``None`` when no GitHub stars signal exists.

    Examples:
        ```python
        value = _star_value(record)
        ```
    """
    for signal in record.signals:
        if signal.get("source") == "github" and signal.get("metric") == "stars":
            return int(signal["value"])
    return None


def _ignore_citations(
    entries: list[Any],
    *,
    session: Any = None,
    updated_at: str | None = None,
    sleep_func: Any = None,
) -> tuple[dict[str, Any], list[str]]:
    """Return an empty citation fetch result without network access.

    Args:
        entries: Curated entries that would normally be queried.
        session: Optional HTTP session ignored by the stub.
        updated_at: Optional refresh date ignored by the stub.
        sleep_func: Optional retry delay function ignored by the stub.

    Returns:
        tuple[dict[str, Any], list[str]]: No citation updates and no errors.

    Examples:
        ```python
        results, errors = _ignore_citations()
        ```
    """
    return {}, []


def test_overlapping_only_refreshes_preserve_both_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Distinct targets refreshed simultaneously both survive the final commit.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Asserts both refreshed signals remain in the strict snapshot.

    Examples:
        ```python
        test_overlapping_only_refreshes_preserve_both_targets(tmp_path, monkeypatch)
        ```
    """
    paths = _write_repo(tmp_path)
    barrier = threading.Barrier(2)

    def fetch(entry: Any, *, session: Any, collected_at: str) -> tuple[dict[str, Any], list[str]]:
        """Synchronize both refreshes before either starts its commit.

        Args:
            entry: Target entry being refreshed.
            session: Shared HTTP session.
            collected_at: Timestamp assigned to fetched signals.

        Returns:
            tuple[dict[str, Any], list[str]]: Fetched signals and no errors.

        Examples:
            ```python
            fetched, errors = fetch(entry, session=session, collected_at="2026-01-01")
            ```
        """
        barrier.wait(timeout=5)
        value = 101 if entry.id == "demo" else 202
        return {
            "github": [
                {
                    "source": "github",
                    "metric": "stars",
                    "value": value,
                    "url": "https://github.com/example/project",
                    "collected_at": collected_at,
                }
            ]
        }, []

    monkeypatch.setattr(refresh, "_fetch_entry_social", fetch)
    monkeypatch.setattr(citations, "fetch_citations", _ignore_citations)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                refresh.refresh_metrics,
                tmp_path,
                only=[entry_id],
                offline=False,
                max_workers=1,
            )
            for entry_id in ("demo", "second")
        ]
        summaries = [future.result(timeout=10) for future in futures]

    loaded = load_metrics(paths.metrics_path, strict_heat=True)
    assert [summary["updated"] for summary in summaries] == [1, 1]
    assert _star_value(loaded.entries["demo"]) == 101
    assert _star_value(loaded.entries["second"]) == 202


def test_refresh_preserves_non_target_edit_made_during_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A non-target update written during fetching survives the refresh commit.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Asserts the refreshed target and concurrent non-target edit coexist.

    Examples:
        ```python
        test_refresh_preserves_non_target_edit_made_during_fetch(tmp_path, monkeypatch)
        ```
    """
    paths = _write_repo(tmp_path)
    fetch_reached = threading.Barrier(2)
    edit_written = threading.Barrier(2)

    def fetch(entry: Any, *, session: Any, collected_at: str) -> tuple[dict[str, Any], list[str]]:
        """Pause after loading so the test can edit another record.

        Args:
            entry: Target entry being refreshed.
            session: Shared HTTP session.
            collected_at: Timestamp assigned to fetched signals.

        Returns:
            tuple[dict[str, Any], list[str]]: Fetched signals and no errors.

        Examples:
            ```python
            fetched, errors = fetch(entry, session=session, collected_at="2026-01-01")
            ```
        """
        fetch_reached.wait(timeout=5)
        edit_written.wait(timeout=5)
        return {
            "github": [
                {
                    "source": "github",
                    "metric": "stars",
                    "value": 101,
                    "url": "https://github.com/example/project",
                    "collected_at": collected_at,
                }
            ]
        }, []

    monkeypatch.setattr(refresh, "_fetch_entry_social", fetch)
    monkeypatch.setattr(citations, "fetch_citations", _ignore_citations)

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(
            refresh.refresh_metrics,
            tmp_path,
            only=["demo"],
            offline=False,
            max_workers=1,
        )
        fetch_reached.wait(timeout=5)
        current = load_metrics(paths.metrics_path, strict_heat=True)
        updated = _record_with_stars(303)
        updated.citation_url = "https://example.com/citations/second"
        current.entries["second"] = updated
        save_metrics(paths.metrics_path, current)
        edit_written.wait(timeout=5)
        future.result(timeout=10)

    loaded = load_metrics(paths.metrics_path, strict_heat=True)
    assert _star_value(loaded.entries["demo"]) == 101
    assert _star_value(loaded.entries["second"]) == 303
    assert loaded.entries["second"].citation_url == "https://example.com/citations/second"


def test_refresh_conflicts_when_target_changes_during_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A concurrent target edit fails explicitly without writing partial output.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Asserts the conflict error and preservation of the external edit.

    Examples:
        ```python
        test_refresh_conflicts_when_target_changes_during_fetch(tmp_path, monkeypatch)
        ```
    """
    paths = _write_repo(tmp_path)
    fetch_reached = threading.Barrier(2)
    edit_written = threading.Barrier(2)

    def fetch(entry: Any, *, session: Any, collected_at: str) -> tuple[dict[str, Any], list[str]]:
        """Pause after loading so the test can edit the refresh target.

        Args:
            entry: Target entry being refreshed.
            session: Shared HTTP session.
            collected_at: Timestamp assigned to fetched signals.

        Returns:
            tuple[dict[str, Any], list[str]]: Fetched signals and no errors.

        Examples:
            ```python
            fetched, errors = fetch(entry, session=session, collected_at="2026-01-01")
            ```
        """
        fetch_reached.wait(timeout=5)
        edit_written.wait(timeout=5)
        return {
            "github": [
                {
                    "source": "github",
                    "metric": "stars",
                    "value": 101,
                    "url": "https://github.com/example/project",
                    "collected_at": collected_at,
                }
            ]
        }, []

    monkeypatch.setattr(refresh, "_fetch_entry_social", fetch)
    monkeypatch.setattr(citations, "fetch_citations", _ignore_citations)

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(
            refresh.refresh_metrics,
            tmp_path,
            only=["demo"],
            offline=False,
            max_workers=1,
        )
        fetch_reached.wait(timeout=5)
        current = load_metrics(paths.metrics_path, strict_heat=True)
        current.entries["demo"] = _record_with_stars(404)
        save_metrics(paths.metrics_path, current)
        edit_written.wait(timeout=5)
        with pytest.raises(ValidationError) as exc_info:
            future.result(timeout=10)
        assert "conflict" in str(exc_info.value)
        assert "demo" in str(exc_info.value)

    loaded = load_metrics(paths.metrics_path, strict_heat=True)
    assert _star_value(loaded.entries["demo"]) == 404
    assert _star_value(loaded.entries["second"]) is None


def test_refresh_rejects_invalid_merged_snapshot_without_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Strict validation still fails before any refreshed bytes are written.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Asserts validation failure and byte-for-byte preservation.

    Examples:
        ```python
        test_refresh_rejects_invalid_merged_snapshot_without_writing(tmp_path, monkeypatch)
        ```
    """
    paths = _write_repo(tmp_path)
    original = paths.metrics_path.read_bytes()

    def fetch(entry: Any, *, session: Any, collected_at: str) -> tuple[dict[str, Any], list[str]]:
        """Return a signal that strict validation must reject.

        Args:
            entry: Target entry being refreshed.
            session: Shared HTTP session.
            collected_at: Timestamp assigned to fetched signals.

        Returns:
            tuple[dict[str, Any], list[str]]: Invalid fetched signal and no errors.

        Examples:
            ```python
            fetched, errors = fetch(entry, session=session, collected_at="2026-01-01")
            ```
        """
        return {
            "github": [
                {
                    "source": "github",
                    "metric": "stars",
                    "value": -1,
                    "url": "https://github.com/example/project",
                    "collected_at": collected_at,
                }
            ]
        }, []

    monkeypatch.setattr(refresh, "_fetch_entry_social", fetch)
    monkeypatch.setattr(citations, "fetch_citations", _ignore_citations)

    with pytest.raises(ValidationError, match="strict validation"):
        refresh.refresh_metrics(tmp_path, only=["demo"], offline=False, max_workers=1)

    assert paths.metrics_path.read_bytes() == original


def test_refresh_atomic_write_failure_leaves_original_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A replace failure leaves no partial snapshot or temporary sibling.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Asserts the original bytes remain and the temporary file is removed.

    Examples:
        ```python
        test_refresh_atomic_write_failure_leaves_original_file(tmp_path, monkeypatch)
        ```
    """
    paths = _write_repo(tmp_path)
    original = paths.metrics_path.read_bytes()

    def fail_replace(source: Path | str, target: Path | str) -> None:
        """Raise after the temporary sibling has been written and fsynced.

        Args:
            source: Prepared temporary file that would replace the target.
            target: Final metrics path that remains unchanged.

        Returns:
            None: Always raises before replacement.

        Examples:
            ```python
            fail_replace("metrics.tmp", "metrics.yml")
            ```
        """
        raise OSError("simulated replace failure")

    monkeypatch.setattr(atomic, "replace_atomic", fail_replace)

    with pytest.raises(OSError, match="simulated replace failure"):
        refresh.refresh_metrics(tmp_path, only=["demo"], offline=True)

    assert paths.metrics_path.read_bytes() == original
    assert list(paths.metrics_path.parent.glob(".metrics.yml.*.tmp")) == []


def test_save_metrics_rejects_stale_whole_file_snapshot(tmp_path: Path) -> None:
    """A writer holding an old snapshot cannot silently replace newer metrics.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts the stale save fails and the first writer's record survives.

    Examples:
        ```python
        test_save_metrics_rejects_stale_whole_file_snapshot(tmp_path)
        ```
    """
    paths = _write_repo(tmp_path)
    first = load_metrics(paths.metrics_path, strict_heat=True)
    stale = load_metrics(paths.metrics_path, strict_heat=True)

    first.entries["demo"] = _record_with_stars(101)
    first.generated_at = "2026-01-02T00:00:00Z"
    save_metrics(paths.metrics_path, first)

    stale.entries["second"] = _record_with_stars(202)
    stale.generated_at = "2026-01-03T00:00:00Z"
    with pytest.raises(ValidationError, match="Metrics conflict"):
        save_metrics(paths.metrics_path, stale)

    loaded = load_metrics(paths.metrics_path, strict_heat=True)
    assert _star_value(loaded.entries["demo"]) == 101
    assert _star_value(loaded.entries["second"]) is None


def test_discover_and_refresh_preserve_both_updates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A discovery committed during refresh fetching survives the refresh merge.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Asserts the refreshed signal, new entry, and new metric all remain.

    Examples:
        ```python
        test_discover_and_refresh_preserve_both_updates(tmp_path, monkeypatch)
        ```
    """
    paths = _write_repo(tmp_path)
    refresh_reached = threading.Event()
    continue_refresh = threading.Event()
    published = f"{datetime.now(UTC).date().isoformat()}T10:00:00Z"
    title = "Robot-Use Agents Refresh Overlap"
    feed = f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2612.51007v1</id>
    <title>{title}</title>
    <summary>We present a robot-use agent harness with full-duplex scheduling and generated code that coordinates streaming interaction.</summary>
    <published>{published}</published>
    <updated>{published}</updated>
    <author><name>Test Author</name></author>
    <category term="cs.RO"/>
  </entry>
</feed>"""

    def fetch(entry: Any, *, session: Any, collected_at: str) -> tuple[dict[str, Any], list[str]]:
        """Pause refresh after its initial snapshot so discovery can commit.

        Args:
            entry: Existing entry being refreshed.
            session: Shared HTTP session.
            collected_at: Timestamp assigned to fetched signals.

        Returns:
            tuple[dict[str, Any], list[str]]: Refreshed GitHub stars and no errors.

        Examples:
            ```python
            fetched, errors = fetch(entry, session=session, collected_at="2026-01-01")
            ```
        """
        refresh_reached.set()
        assert continue_refresh.wait(timeout=10)
        return {
            "github": [
                {
                    "source": "github",
                    "metric": "stars",
                    "value": 101,
                    "url": "https://github.com/example/project",
                    "collected_at": collected_at,
                }
            ]
        }, []

    def discover_fetch(query: str, *, session: Any = None) -> str:
        """Return one newly discovered paper without network access.

        Args:
            query: arXiv query string; unused by the stub.
            session: Unused injected HTTP session.

        Returns:
            str: One-entry Atom feed.

        Examples:
            ```python
            xml_text = discover_fetch("all:robot", session=None)
            ```
        """
        return feed

    monkeypatch.setattr(refresh, "_fetch_entry_social", fetch)
    monkeypatch.setattr(citations, "fetch_citations", _ignore_citations)
    monkeypatch.setattr(discover_module, "fetch_arxiv_query", discover_fetch)

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(
            refresh.refresh_metrics,
            tmp_path,
            only=["demo"],
            offline=False,
            max_workers=1,
        )
        try:
            assert refresh_reached.wait(timeout=10)
            summary = discover_module.discover(tmp_path, days=14, limit=1, dry_run=False)
        finally:
            continue_refresh.set()
        refresh_summary = future.result(timeout=15)

    entry_id = summary["created"][0]
    assert (paths.entries_dir / "journal" / f"{entry_id}.yml").exists()
    assert refresh_summary["updated"] == 1
    loaded = load_metrics(paths.metrics_path, strict_heat=True)
    assert _star_value(loaded.entries["demo"]) == 101
    assert loaded.entries[entry_id].citations == 0


def _write_metrics_mapping(paths: RepoPaths, payload: Any) -> None:
    """Write a raw metrics YAML payload for load_metrics failure tests.

    Args:
        paths: Resolved paths of the temporary repository.
        payload: YAML-serializable metrics document to write.

    Returns:
        None: Replaces ``data/metrics.yml`` in place.

    Examples:
        ```python
        _write_metrics_mapping(paths, {"schema_version": 1})
        ```
    """
    paths.metrics_path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )


def test_load_metrics_rejects_unknown_top_level_fields(tmp_path: Path) -> None:
    """Unknown top-level metrics keys fail instead of clearing every record.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts ValidationError names the unknown top-level key.

    Examples:
        ```python
        test_load_metrics_rejects_unknown_top_level_fields(tmp_path)
        ```
    """
    paths = _write_repo(tmp_path)
    payload = yaml.safe_load(paths.metrics_path.read_text(encoding="utf-8"))
    payload["entires"] = payload.pop("entries")
    paths.metrics_path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )

    with pytest.raises(ValidationError) as exc_info:
        load_metrics(paths.metrics_path, strict_heat=True)
    assert any("unknown top-level field" in message for message in exc_info.value.errors)
    assert any("entires" in message for message in exc_info.value.errors)


def test_load_metrics_rejects_missing_entries_mapping(tmp_path: Path) -> None:
    """A metrics file without an entries key fails instead of loading empty.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts ValidationError names the missing entries key.

    Examples:
        ```python
        test_load_metrics_rejects_missing_entries_mapping(tmp_path)
        ```
    """
    paths = _write_repo(tmp_path)
    payload = yaml.safe_load(paths.metrics_path.read_text(encoding="utf-8"))
    payload.pop("entries")
    _write_metrics_mapping(paths, payload)

    with pytest.raises(ValidationError) as exc_info:
        load_metrics(paths.metrics_path, strict_heat=True)
    assert any(
        "missing required top-level field 'entries'" in message
        for message in exc_info.value.errors
    )


def test_load_metrics_empty_file_still_returns_empty_entries(tmp_path: Path) -> None:
    """An empty metrics file keeps the documented empty-snapshot fallback.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts an empty file loads as zero entries.

    Examples:
        ```python
        test_load_metrics_empty_file_still_returns_empty_entries(tmp_path)
        ```
    """
    paths = _write_repo(tmp_path)
    paths.metrics_path.write_text("", encoding="utf-8")

    loaded = load_metrics(paths.metrics_path, strict_heat=True)

    assert loaded.schema_version == 1
    assert loaded.generated_at.endswith("Z")
    assert loaded.entries == {}
