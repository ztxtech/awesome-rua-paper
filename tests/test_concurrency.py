"""Concurrency regressions for atomic writes and full repository builds."""

from __future__ import annotations

import json
import os
import stat
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from rua_awesome import build as build_module
from rua_awesome.build import build_all, write_text_atomic
from rua_awesome.crawlers import discover as discover_module
from rua_awesome.metrics import load_metrics
from rua_awesome.store import query_database

REPO_ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 17)


def _write_yaml(path: Path, payload: object) -> None:
    """Write a YAML payload to a path, creating parent directories.

    Args:
        path: Destination file path.
        payload: YAML-serializable object.

    Returns:
        None: Writes the file.

    Examples:
        ```python
        _write_yaml(Path("data/entries.yml"), {"x": 1})
        ```
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")


def _make_repo(tmp_path: Path) -> Path:
    """Create a minimal one-entry repository for build concurrency tests.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        Path: Temporary repository root.

    Examples:
        ```python
        root = _make_repo(Path("/tmp/example"))
        ```
    """
    root = tmp_path / "repo"
    taxonomy = (REPO_ROOT / "data" / "taxonomy.yml").read_text(encoding="utf-8")
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "taxonomy.yml").write_text(taxonomy, encoding="utf-8")
    _write_yaml(
        root / "data" / "entries" / "journal" / "sample.yml",
        {
            "id": "sample",
            "source_type": "journal",
            "kind": "paper",
            "title": "Sample Concurrency Paper",
            "authors": ["Example Author"],
            "date": "2026-12-10",
            "venue": "arXiv",
            "venue_type": "preprint",
            "url": "https://arxiv.org/abs/2612.00001",
            "tldr": "Describes a sample robot-use agent that plans, acts, and checks feedback.",
            "tags": ["topic/robot-use-agents", "artifact/paper", "platform/arxiv"],
            "links": {"code": "https://github.com/example/sample"},
            "language": "en",
        },
    )
    return root


def test_concurrent_writes_use_unique_temp_files(tmp_path: Path) -> None:
    """Parallel writes to one target never collide on a shared temporary path.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts all writes complete and the final file is one complete snapshot.

    Examples:
        ```python
        test_concurrent_writes_use_unique_temp_files(tmp_path)
        ```
    """
    target = tmp_path / "generated.txt"
    payloads = ("a" * 4_000_000, "b" * 4_000_000)
    failures: list[BaseException] = []

    def write_once(payload: str, barrier: threading.Barrier) -> None:
        """Write one snapshot repeatedly after aligning both writers.

        Args:
            payload: Full snapshot text for this writer.
            barrier: Barrier that releases both writers together.

        Returns:
            None: Writes the target file.

        Examples:
            ```python
            write_once("a" * 10, barrier)
            ```
        """
        try:
            for _ in range(4):
                barrier.wait()
                write_text_atomic(target, payload)
        except BaseException as exc:  # pragma: no cover - reported through assertion
            failures.append(exc)

    for _ in range(3):
        barrier = threading.Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(write_once, payload, barrier) for payload in payloads]
            for future in futures:
                future.result()
        assert not failures
        assert target.read_text(encoding="utf-8") in payloads
    assert list(tmp_path.glob("*.tmp")) == []


def test_atomic_text_write_preserves_permissions_and_respects_umask(tmp_path: Path) -> None:
    """Atomic text writes keep existing modes and use umask for new files.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts new and existing target permissions after replacement.

    Examples:
        ```python
        test_atomic_text_write_preserves_permissions_and_respects_umask(tmp_path)
        ```
    """
    baseline = tmp_path / "baseline.txt"
    baseline.write_text("baseline\n", encoding="utf-8")
    expected_new_mode = stat.S_IMODE(baseline.stat().st_mode)

    new_target = tmp_path / "new.txt"
    write_text_atomic(new_target, "new\n")
    assert stat.S_IMODE(new_target.stat().st_mode) == expected_new_mode

    existing = tmp_path / "existing.txt"
    existing.write_text("old\n", encoding="utf-8")
    os.chmod(existing, 0o640)
    write_text_atomic(existing, "new\n")
    assert existing.read_text(encoding="utf-8") == "new\n"
    assert stat.S_IMODE(existing.stat().st_mode) == 0o640


def test_build_preserves_existing_artifact_permissions(tmp_path: Path) -> None:
    """Full builds retain artifact modes and apply umask to newly created files.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts text and SQLite artifacts keep expected permission bits.

    Examples:
        ```python
        test_build_preserves_existing_artifact_permissions(tmp_path)
        ```
    """
    root = _make_repo(tmp_path)
    baseline = root / "baseline.txt"
    baseline.write_text("baseline\n", encoding="utf-8")
    expected_new_mode = stat.S_IMODE(baseline.stat().st_mode)

    build_all(root, generated_at="2026-12-16T12:00:00Z", today=TODAY)
    readme = root / "README.md"
    tags_doc = root / "docs" / "TAGS.md"
    data_page = root / "docs" / "data.md"
    database = root / "data" / "rua.sqlite"
    stats = root / "data" / "exports" / "stats.json"
    entries = root / "data" / "exports" / "entries.json"
    artifacts = (readme, tags_doc, data_page, database, stats, entries)

    for artifact in artifacts:
        assert stat.S_IMODE(artifact.stat().st_mode) == expected_new_mode

    preserved_modes = {
        readme: 0o640,
        tags_doc: 0o644,
        data_page: 0o640,
        database: 0o640,
        stats: 0o644,
        entries: 0o640,
    }
    for artifact, mode in preserved_modes.items():
        os.chmod(artifact, mode)

    build_all(root, generated_at="2026-12-17T13:45:00Z", today=TODAY)
    for artifact, mode in preserved_modes.items():
        assert stat.S_IMODE(artifact.stat().st_mode) == mode
    assert list(root.rglob("*.tmp")) == []


def test_concurrent_full_builds_leave_one_consistent_snapshot(tmp_path: Path) -> None:
    """Parallel builds of one repository produce artifacts from a single build.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts every generated artifact carries the same build timestamp.

    Examples:
        ```python
        test_concurrent_full_builds_leave_one_consistent_snapshot(tmp_path)
        ```
    """
    root = _make_repo(tmp_path)
    stamps = ("2026-12-16T12:00:00Z", "2026-12-17T13:45:00Z")
    failures: list[BaseException] = []
    barrier = threading.Barrier(2)

    def build_once(stamp: str) -> None:
        """Run one complete build for a distinct timestamp.

        Args:
            stamp: Build timestamp identifying this snapshot.

        Returns:
            None: Writes all build artifacts.

        Examples:
            ```python
            build_once("2026-12-16T12:00:00Z")
            ```
        """
        try:
            barrier.wait()
            build_all(root, generated_at=stamp, today=TODAY)
        except BaseException as exc:  # pragma: no cover - reported through assertion
            failures.append(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(build_once, stamp) for stamp in stamps]
        for future in futures:
            future.result()
    assert not failures

    readme = (root / "README.md").read_text(encoding="utf-8")
    tags_doc = (root / "docs" / "TAGS.md").read_text(encoding="utf-8")
    data_page = (root / "docs" / "data.md").read_text(encoding="utf-8")
    stats = json.loads((root / "data" / "exports" / "stats.json").read_text(encoding="utf-8"))
    db_meta = query_database(
        root / "data" / "rua.sqlite",
        "SELECT value FROM meta WHERE key = 'generated_at'",
    )
    db_stamp = db_meta[0]["value"]

    assert db_stamp in stamps
    assert stats["generated_at"] == db_stamp
    assert f"Generated {db_stamp} by `rua-awesome build`" in readme
    assert f"Last built: {db_stamp}" in tags_doc
    assert f"Built `{db_stamp[:16].replace('T', ' ')} UTC`" in data_page
    assert list(root.rglob("*.tmp")) == []


def test_discover_waits_for_build_lock_and_preserves_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A full build and discovery serialize their data snapshots safely.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Asserts build consistency and preservation of the discovered record.

    Examples:
        ```python
        test_discover_waits_for_build_lock_and_preserves_data(tmp_path, monkeypatch)
        ```
    """
    root = _make_repo(tmp_path)
    build_paused = threading.Event()
    continue_build = threading.Event()
    discover_requested_lock = threading.Event()
    real_load_repository = build_module.load_repository
    real_repository_lock = discover_module.repository_lock
    published = f"{datetime.now(UTC).date().isoformat()}T10:00:00Z"
    title = "Robot-Use Agents Build Overlap"
    feed = f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2612.51008v1</id>
    <title>{title}</title>
    <summary>We present a robot-use agent harness with full-duplex scheduling and generated code that coordinates streaming interaction.</summary>
    <published>{published}</published>
    <updated>{published}</updated>
    <author><name>Test Author</name></author>
    <category term="cs.RO"/>
  </entry>
</feed>"""

    def paused_load(
        repo_root: Path | str, *, today: date | None = None, strict_heat: bool = True
    ) -> build_module.RepositoryState:
        """Pause a build while it holds the repository lock.

        Args:
            repo_root: Repository root passed to the build loader.
            today: Reference date for entry validation; ``None`` uses today.
            strict_heat: ``True`` validates heat snapshots; ``False`` trusts
                stored values. Defaults to ``True``.

        Returns:
            build_module.RepositoryState: Normally loaded repository state.

        Examples:
            ```python
            state = paused_load(root, today=TODAY, strict_heat=True)
            ```
        """
        state = real_load_repository(
            repo_root, today=today, strict_heat=strict_heat
        )
        build_paused.set()
        assert continue_build.wait(timeout=10)
        return state

    def observed_lock(repo_root: Path | str) -> Any:
        """Record that discovery has reached its serialized commit lock.

        Args:
            repo_root: Repository root passed to the repository lock.

        Returns:
            Any: The real repository lock context manager.

        Examples:
            ```python
            with observed_lock(root):
                pass
            ```
        """
        discover_requested_lock.set()
        return real_repository_lock(repo_root)

    def fetch(query: str, *, session: Any = None) -> str:
        """Return one new relevant paper without network access.

        Args:
            query: arXiv query string; unused by the stub.
            session: Unused injected HTTP session.

        Returns:
            str: One-entry Atom feed.

        Examples:
            ```python
            xml_text = fetch("all:robot", session=None)
            ```
        """
        return feed

    monkeypatch.setattr(build_module, "load_repository", paused_load)
    monkeypatch.setattr(discover_module, "repository_lock", observed_lock)
    monkeypatch.setattr(discover_module, "fetch_arxiv_query", fetch)

    with ThreadPoolExecutor(max_workers=2) as executor:
        build_future = executor.submit(
            build_all,
            root,
            generated_at="2026-12-17T13:45:00Z",
            today=TODAY,
        )
        assert build_paused.wait(timeout=10)
        discover_future = executor.submit(
            discover_module.discover, root, days=14, limit=1
        )
        try:
            assert discover_requested_lock.wait(timeout=10)
            assert not discover_future.done()
        finally:
            continue_build.set()
        build_result = build_future.result(timeout=15)
        summary = discover_future.result(timeout=15)

    entry_id = summary["created"][0]
    assert build_result.stats["total_entries"] == 1
    assert (
        root / "data" / "entries" / "journal" / f"{entry_id}.yml"
    ).exists()
    loaded = load_metrics(root / "data" / "metrics.yml", strict_heat=True)
    assert entry_id in loaded.entries
    assert loaded.entries[entry_id].citations == 0
    assert list(root.rglob("*.tmp")) == []
