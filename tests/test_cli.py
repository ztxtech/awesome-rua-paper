"""Tests for the command-line interface using a temporary repository."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from html.parser import HTMLParser
from pathlib import Path

import markdown
import pytest
import yaml

from rua_awesome.cli import main
from rua_awesome.heat import compute_heat

REPO_ROOT = Path(__file__).resolve().parents[1]


def make_cli_repo(tmp_path: Path) -> Path:
    """Create a one-entry temporary repository for CLI tests.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        Path: Temporary repository root.

    Examples:
        ```python
        make_cli_repo(Path("/tmp/example"))
        ```
    """
    root = tmp_path / "repo"
    (root / "data" / "entries" / "journal").mkdir(parents=True, exist_ok=True)
    taxonomy = (REPO_ROOT / "data" / "taxonomy.yml").read_text(encoding="utf-8")
    (root / "data" / "taxonomy.yml").write_text(taxonomy, encoding="utf-8")
    entry = {
        "id": "cli-entry",
        "source_type": "journal",
        "kind": "paper",
        "title": "A CLI Test Entry",
        "authors": ["Ada Lovelace"],
        "date": "2026-12-10",
        "venue": "arXiv",
        "venue_type": "preprint",
        "url": "https://arxiv.org/abs/2612.00009",
        "tldr": "Describes a CLI test entry that plans robot actions and verifies execution feedback.",
        "tags": ["topic/robot-use-agents", "artifact/paper", "platform/arxiv"],
        "arxiv": "2612.00009",
    }
    (root / "data" / "entries" / "journal" / "cli-entry.yml").write_text(
        yaml.safe_dump(entry, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    return root


def _make_search_cli_repo(tmp_path: Path) -> Path:
    """Create a temporary repository with searchable hyphenated entries.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        Path: Temporary repository root with five valid entries and metrics.

    Examples:
        ```python
        root = _make_search_cli_repo(Path("/tmp/example"))
        ```
    """
    root = make_cli_repo(tmp_path)
    (root / "data" / "entries" / "journal" / "cli-entry.yml").unlink()
    entries = [
        (
            "blog",
            {
                "id": "alpha-full-duplex",
                "source_type": "blog",
                "kind": "blog",
                "title": "Alpha Full-Duplex Voice",
                "authors": ["Ada Lovelace"],
                "date": "2026-12-14",
                "venue": "Example Blog",
                "venue_type": "blog",
                "url": "https://example.com/alpha-full-duplex",
                "tldr": "Alpha implements full-duplex voice interaction with streaming audio.",
                "tags": [
                    "topic/voice-agents",
                    "media/full-duplex",
                    "artifact/article",
                    "platform/official-blog",
                ],
                "featured": True,
            },
        ),
        (
            "journal",
            {
                "id": "beta-robot-use",
                "source_type": "journal",
                "kind": "paper",
                "title": "Beta Robot-Use Agent",
                "authors": ["Ada Lovelace"],
                "date": "2026-12-13",
                "venue": "arXiv",
                "venue_type": "preprint",
                "url": "https://arxiv.org/abs/2612.00011",
                "tldr": "Beta pairs a full-duplex audio loop with robot-use planning.",
                "tags": [
                    "topic/robot-use-agents",
                    "media/full-duplex",
                    "artifact/paper",
                    "platform/arxiv",
                ],
                "arxiv": "2612.00011",
                "featured": False,
            },
        ),
        (
            "conference",
            {
                "id": "gamma-duplex",
                "source_type": "conference",
                "kind": "paper",
                "title": "Gamma Full-Duplex Interaction",
                "authors": ["Ada Lovelace"],
                "date": "2025-10-19",
                "venue": "ExampleConf 2025",
                "venue_type": "conference",
                "url": "https://arxiv.org/abs/2510.00012",
                "tldr": "Gamma studies full-duplex turn-taking for embodied agents.",
                "tags": [
                    "topic/voice-agents",
                    "media/full-duplex",
                    "artifact/paper",
                    "platform/arxiv",
                ],
                "arxiv": "2510.00012",
                "featured": False,
            },
        ),
        (
            "blog",
            {
                "id": "delta-streaming-notes",
                "source_type": "blog",
                "kind": "blog",
                "title": "Delta Streaming Notes",
                "authors": ["Ada Lovelace"],
                "date": "2025-01-05",
                "venue": "Example Blog",
                "venue_type": "blog",
                "url": "https://example.com/delta-streaming-notes",
                "tldr": "Delta describes streaming voice agents and turn-taking.",
                "tags": [
                    "topic/voice-agents",
                    "media/full-duplex",
                    "artifact/article",
                    "platform/official-blog",
                ],
                "featured": False,
            },
        ),
        (
            "journal",
            {
                "id": "epsilon-robot-use",
                "source_type": "journal",
                "kind": "paper",
                "title": "Epsilon Robot-Use Update",
                "authors": ["Ada Lovelace"],
                "date": "2026-12-01",
                "venue": "arXiv",
                "venue_type": "preprint",
                "url": "https://arxiv.org/abs/2612.00013",
                "tldr": "Epsilon updates robot-use benchmarks and evaluation.",
                "tags": [
                    "topic/robot-use-agents",
                    "artifact/paper",
                    "platform/arxiv",
                ],
                "arxiv": "2612.00013",
                "featured": False,
            },
        ),
    ]
    for source_type, entry in entries:
        destination = root / "data" / "entries" / source_type / f"{entry['id']}.yml"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            yaml.safe_dump(entry, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
    citation_counts = {
        "alpha-full-duplex": 10,
        "beta-robot-use": 5,
        "gamma-duplex": 2,
        "delta-streaming-notes": 0,
        "epsilon-robot-use": 2,
    }
    metrics: dict[str, object] = {
        "schema_version": 1,
        "generated_at": "2026-12-16T00:00:00Z",
        "entries": {},
    }
    records: dict[str, object] = {}
    for entry_id, citations in citation_counts.items():
        heat = compute_heat(citations, [])
        records[entry_id] = {
            "updated_at": "2026-12-16",
            "citations": {
                "count": citations,
                "source": "semantic_scholar",
                "updated_at": "2026-12-16",
            },
            "heat": {
                "score": heat["score"],
                "level": heat["level"],
                "updated_at": "2026-12-16",
            },
            "signals": [],
        }
    metrics["entries"] = records
    (root / "data" / "metrics.yml").write_text(
        yaml.safe_dump(metrics, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return root


def _run_cli(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the package CLI in a fresh interpreter against a repository root.

    Args:
        root: Repository root used as the child process working directory.
        *args: CLI arguments passed after ``python -m rua_awesome``.

    Returns:
        subprocess.CompletedProcess[str]: Completed process with captured text
            output and exit status.

    Examples:
        ```python
        _run_cli(Path("/tmp/example"), "query", "--search", "full-duplex")
        ```
    """
    env = os.environ.copy()
    paths = [str(REPO_ROOT / "src")]
    existing = env.get("PYTHONPATH")
    if existing:
        paths.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(paths)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-m", "rua_awesome", *args],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _tree_snapshot(path: Path) -> dict[str, bytes | None]:
    """Record relative paths and file contents below a directory.

    Args:
        path: Directory to inspect.

    Returns:
        dict[str, bytes | None]: Relative POSIX paths mapped to file bytes, or
            ``None`` for directories.

    Examples:
        ```python
        _tree_snapshot(Path("/tmp/example"))
        ```
    """
    snapshot: dict[str, bytes | None] = {}
    for item in sorted(path.rglob("*")):
        relative = item.relative_to(path).as_posix()
        snapshot[relative] = item.read_bytes() if item.is_file() else None
    return snapshot


def _tree_hashes(path: Path) -> dict[str, str]:
    """Record SHA-256 hashes for every file below a directory.

    Args:
        path: Directory to hash.

    Returns:
        dict[str, str]: Relative POSIX paths mapped to lowercase SHA-256 hex digests.

    Examples:
        ```python
        _tree_hashes(Path("/tmp/example"))
        ```
    """
    return {
        item.relative_to(path).as_posix(): hashlib.sha256(item.read_bytes()).hexdigest()
        for item in sorted(path.rglob("*"))
        if item.is_file()
    }


def test_cli_build_query_validate(tmp_path: Path) -> None:
    """Build, validate, and query commands succeed and write expected files.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts command exit codes and outputs.

    Examples:
        ```python
        test_cli_build_query_validate(tmp_path)
        ```
    """
    root = make_cli_repo(tmp_path)
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        assert main(["--root", str(root), "build"]) == 0
    assert "Built 1 entries" in buffer.getvalue()
    assert (root / "data" / "rua.sqlite").exists()

    report_path = tmp_path / "report.md"
    labels_path = tmp_path / "labels.json"
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        exit_code = main(
            [
                "--root",
                str(root),
                "validate",
                "--changed",
                "data/entries/journal/cli-entry.yml",
                "--report",
                str(report_path),
                "--labels",
                str(labels_path),
            ]
        )
    assert exit_code == 0
    assert "passed" in report_path.read_text(encoding="utf-8")
    labels = json.loads(labels_path.read_text(encoding="utf-8"))
    assert "source:journal" in labels
    assert "needs:metrics" in labels

    buffer = io.StringIO()
    with redirect_stdout(buffer):
        assert main(["--root", str(root), "query", "--source", "journal", "--json"]) == 0
    rows = json.loads(buffer.getvalue())
    assert len(rows) == 1
    assert rows[0]["id"] == "cli-entry"
    assert rows[0]["citation_count"] == 0


def test_cli_new_creates_valid_draft(tmp_path: Path) -> None:
    """The new command writes a draft YAML file that parses.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts the created file parses and has expected fields.

    Examples:
        ```python
        test_cli_new_creates_valid_draft(tmp_path)
        ```
    """
    root = make_cli_repo(tmp_path)
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        exit_code = main(
            [
                "--root",
                str(root),
                "new",
                "--source-type",
                "blog",
                "--title",
                "A New Blog Post",
                "--url",
                "https://example.com/post",
                "--authors",
                "Ada Lovelace",
            ]
        )
    assert exit_code == 0
    assert "Created data/entries/blog/a-new-blog-post.yml" in buffer.getvalue()
    created = root / "data" / "entries" / "blog" / "a-new-blog-post.yml"
    assert created.exists()
    data = yaml.safe_load(created.read_text(encoding="utf-8"))
    assert data["id"] == "a-new-blog-post"
    assert data["source_type"] == "blog"
    assert data["kind"] == "blog"
    assert data["venue_type"] == "blog"
    assert data["tags"] == ["topic/robot-use-agents"]

def _run_new_cli(root: Path, output: str) -> tuple[int, str, str]:
    """Run the new command with a custom output path.

    Args:
        root: Temporary repository root.
        output: Value passed to ``--output``.

    Returns:
        tuple[int, str, str]: Exit code, stdout, and stderr.

    Examples:
        ```python
        _run_new_cli(Path("/tmp/repo"), "drafts/entry.yml")
        ```
    """
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        exit_code = main(
            [
                "--root",
                str(root),
                "new",
                "--source-type",
                "blog",
                "--title",
                "A Draft Entry",
                "--url",
                "https://example.com/draft",
                "--authors",
                "Ada Lovelace",
                "--output",
                output,
            ]
        )
    return exit_code, stdout.getvalue(), stderr.getvalue()

def test_cli_new_rejects_output_outside_repository(tmp_path: Path) -> None:
    """An absolute --output path outside the repository fails before writing.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts exit 1, clear error, and no filesystem changes.

    Examples:
        ```python
        test_cli_new_rejects_output_outside_repository(tmp_path)
        ```
    """
    root = make_cli_repo(tmp_path)
    outside = tmp_path / "outside" / "escaped.yml"
    before = _tree_snapshot(tmp_path)
    exit_code, stdout, stderr = _run_new_cli(root, str(outside))
    assert exit_code == 1
    assert stdout == ""
    assert "error: --output must resolve inside the repository root" in stderr
    assert "Traceback" not in stderr
    assert not outside.exists()
    assert not outside.parent.exists()
    assert _tree_snapshot(tmp_path) == before

@pytest.mark.parametrize(
    "output",
    [
        "../escaped.yml",
        "data/../../escaped.yml",
    ],
)
def test_cli_new_rejects_output_parent_escape(tmp_path: Path, output: str) -> None:
    """Relative --output paths that escape via .. fail before writing.

    Args:
        tmp_path: Pytest temporary directory.
        output: Relative path containing parent-directory traversal.

    Returns:
        None: Asserts exit 1, clear error, and no filesystem changes.

    Examples:
        ```python
        test_cli_new_rejects_output_parent_escape(tmp_path, "../escaped.yml")
        ```
    """
    root = make_cli_repo(tmp_path)
    escaped = tmp_path / "escaped.yml"
    before = _tree_snapshot(tmp_path)
    exit_code, stdout, stderr = _run_new_cli(root, output)
    assert exit_code == 1
    assert stdout == ""
    assert "error: --output must resolve inside the repository root" in stderr
    assert "Traceback" not in stderr
    assert not escaped.exists()
    assert _tree_snapshot(tmp_path) == before

def test_cli_new_accepts_repository_relative_output(tmp_path: Path) -> None:
    """A relative --output inside the repository prints its repo-relative path.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts the file is created and the printed path is stable.

    Examples:
        ```python
        test_cli_new_accepts_repository_relative_output(tmp_path)
        ```
    """
    root = make_cli_repo(tmp_path)
    exit_code, stdout, stderr = _run_new_cli(root, "drafts/custom-entry.yml")
    assert exit_code == 0
    assert stderr == ""
    assert "Created drafts/custom-entry.yml" in stdout
    created = root / "drafts" / "custom-entry.yml"
    assert created.exists()
    assert yaml.safe_load(created.read_text(encoding="utf-8"))["id"] == "a-draft-entry"

def test_cli_new_accepts_repository_absolute_output(tmp_path: Path) -> None:
    """An absolute --output inside the repository prints its repo-relative path.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts the file is created and the printed path matches relative input.

    Examples:
        ```python
        test_cli_new_accepts_repository_absolute_output(tmp_path)
        ```
    """
    root = make_cli_repo(tmp_path)
    output = root / "drafts" / "custom-entry.yml"
    exit_code, stdout, stderr = _run_new_cli(root, str(output))
    assert exit_code == 0
    assert stderr == ""
    assert "Created drafts/custom-entry.yml" in stdout
    assert output.exists()
    assert yaml.safe_load(output.read_text(encoding="utf-8"))["id"] == "a-draft-entry"

def test_cli_new_accepts_symlink_equivalent_absolute_output(tmp_path: Path) -> None:
    """An absolute --output through a repository symlink resolves inside the repo.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts the file is created and the printed path is repo-relative.

    Examples:
        ```python
        test_cli_new_accepts_symlink_equivalent_absolute_output(tmp_path)
        ```
    """
    root = make_cli_repo(tmp_path)
    alias = tmp_path / "repo-alias"
    try:
        alias.symlink_to(root, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable: {exc}")
    output = alias / "data" / "entries" / "blog" / "symlink-entry.yml"
    exit_code, stdout, stderr = _run_new_cli(root, str(output))
    assert exit_code == 0
    assert stderr == ""
    assert "Created data/entries/blog/symlink-entry.yml" in stdout
    created = root / "data" / "entries" / "blog" / "symlink-entry.yml"
    assert created.exists()
    assert yaml.safe_load(created.read_text(encoding="utf-8"))["id"] == "a-draft-entry"


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "ab",
        "a" * 81,
        "-leading",
        "trailing-",
        "double--hyphen",
        "Uppercase",
        "has_underscore",
        "has space",
        "has.dot",
        "unicode-é",
        "../../orphan-review",
        "../orphan-review",
        "./orphan-review",
        ".",
        "..",
        "nested/slug",
        "nested\\slug",
    ],
)
def test_cli_new_rejects_invalid_explicit_id(tmp_path: Path, bad_id: str) -> None:
    """Invalid explicit ids fail before creating directories or files.

    Args:
        tmp_path: Pytest temporary directory.
        bad_id: Invalid CLI ``--id`` value.

    Returns:
        None: Asserts exit code, stderr, and unchanged filesystem.

    Examples:
        ```python
        test_cli_new_rejects_invalid_explicit_id(tmp_path, "../../orphan-review")
        ```
    """
    root = make_cli_repo(tmp_path)
    before = _tree_snapshot(tmp_path)
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        exit_code = main(
            [
                "--root",
                str(root),
                "new",
                "--source-type",
                "blog",
                "--title",
                "Rejected Explicit Id",
                "--url",
                "https://example.com/rejected",
                f"--id={bad_id}",
            ]
        )
    assert exit_code == 1
    assert stdout.getvalue() == ""
    assert "error: --id" in stderr.getvalue()
    assert _tree_snapshot(tmp_path) == before
    assert not (root / "data" / "entries" / "blog").exists()


def test_cli_new_rejects_absolute_explicit_id(tmp_path: Path) -> None:
    """An absolute explicit id is rejected without creating outside paths.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts exit code, stderr, and unchanged filesystem.

    Examples:
        ```python
        test_cli_new_rejects_absolute_explicit_id(tmp_path)
        ```
    """
    root = make_cli_repo(tmp_path)
    outside = tmp_path / "outside" / "orphan-review"
    before = _tree_snapshot(tmp_path)
    stderr = io.StringIO()
    with redirect_stderr(stderr):
        exit_code = main(
            [
                "--root",
                str(root),
                "new",
                "--source-type",
                "blog",
                "--title",
                "Absolute Explicit Id",
                "--url",
                "https://example.com/absolute",
                f"--id={outside}",
            ]
        )
    assert exit_code == 1
    assert "error: --id" in stderr.getvalue()
    assert _tree_snapshot(tmp_path) == before
    assert not outside.parent.exists()
    assert not outside.with_suffix(".yml").exists()


@pytest.mark.parametrize(
    "good_id",
    [
        "abc",
        "custom-robot-slug",
        "a" * 80,
    ],
)
def test_cli_new_accepts_valid_explicit_id(tmp_path: Path, good_id: str) -> None:
    """Valid explicit ids create the matching YAML file and entry id.

    Args:
        tmp_path: Pytest temporary directory.
        good_id: Valid CLI ``--id`` value.

    Returns:
        None: Asserts the created file path and YAML content.

    Examples:
        ```python
        test_cli_new_accepts_valid_explicit_id(tmp_path, "custom-robot-slug")
        ```
    """
    root = make_cli_repo(tmp_path)
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        exit_code = main(
            [
                "--root",
                str(root),
                "new",
                "--source-type",
                "blog",
                "--title",
                "Explicit Valid Id",
                "--url",
                "https://example.com/valid",
                f"--id={good_id}",
            ]
        )
    assert exit_code == 0
    created = root / "data" / "entries" / "blog" / f"{good_id}.yml"
    assert created.exists()
    data = yaml.safe_load(created.read_text(encoding="utf-8"))
    assert data["id"] == good_id
    assert data["source_type"] == "blog"
    assert [path.name for path in created.parent.iterdir()] == [created.name]


def test_cli_validate_reports_failure_for_invalid_entry(tmp_path: Path) -> None:
    """Validation exits non-zero and reports blocking entry errors.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts failure exit code and report content.

    Examples:
        ```python
        test_cli_validate_reports_failure_for_invalid_entry(tmp_path)
        ```
    """
    root = make_cli_repo(tmp_path)
    bad = root / "data" / "entries" / "journal" / "cli-entry.yml"
    data = yaml.safe_load(bad.read_text(encoding="utf-8"))
    data["tldr"] = "Too short"
    bad.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        exit_code = main(["--root", str(root), "validate"])
    assert exit_code == 1
    assert "failed" in buffer.getvalue()


def test_cli_validate_and_build_export_normalized_derived_arxiv(tmp_path: Path) -> None:
    """Real CLI validation and build export normalized derived and explicit arxiv ids.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts validate JSON, build exports, CSV rows, and SQLite values.

    Examples:
        ```python
        test_cli_validate_and_build_export_normalized_derived_arxiv(tmp_path)
        ```
    """
    root = make_cli_repo(tmp_path)
    explicit_path = root / "data" / "entries" / "journal" / "cli-entry.yml"
    derived = yaml.safe_load(explicit_path.read_text(encoding="utf-8"))
    derived.pop("arxiv")
    derived.update(
        {
            "id": "derived-entry",
            "title": "A Derived arXiv Entry",
            "url": "https://arxiv.org/abs/2610.12345v1/#abstract",
        }
    )
    (root / "data" / "entries" / "journal" / "derived-entry.yml").write_text(
        yaml.safe_dump(derived, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )

    validate = _run_cli(root, "validate", "--json")
    assert validate.returncode == 0
    assert validate.stderr == ""
    report = json.loads(validate.stdout)
    assert report["ok"] is True
    assert report["errors"] == []

    build = _run_cli(root, "build")
    assert build.returncode == 0, build.stderr
    assert "Traceback" not in build.stderr

    exported = json.loads((root / "data" / "exports" / "entries.json").read_text(encoding="utf-8"))
    by_id = {item["id"]: item for item in exported}
    assert by_id["derived-entry"]["arxiv"] == "2610.12345v1"
    assert by_id["cli-entry"]["arxiv"] == "2612.00009"

    with (root / "data" / "exports" / "entries.csv").open(encoding="utf-8") as handle:
        csv_rows = {row["id"]: row for row in csv.DictReader(handle)}
    assert csv_rows["derived-entry"]["arxiv"] == "2610.12345v1"
    assert csv_rows["cli-entry"]["arxiv"] == "2612.00009"

    connection = sqlite3.connect(root / "data" / "rua.sqlite")
    try:
        sqlite_rows = dict(
            connection.execute("SELECT id, arxiv_id FROM entries").fetchall()
        )
    finally:
        connection.close()
    assert sqlite_rows["derived-entry"] == "2610.12345v1"
    assert sqlite_rows["cli-entry"] == "2612.00009"


def test_cli_validate_accepts_distinct_legacy_arxiv_ids(tmp_path: Path) -> None:
    """Real CLI validation keeps distinct legacy solv-int arXiv ids apart.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts distinct archive ids pass and version-only duplicates fail.

    Examples:
        ```python
        test_cli_validate_accepts_distinct_legacy_arxiv_ids(tmp_path)
        ```
    """
    root = make_cli_repo(tmp_path)
    entry_path = root / "data" / "entries" / "journal" / "cli-entry.yml"
    base = yaml.safe_load(entry_path.read_text(encoding="utf-8"))
    entry_path.unlink()
    for entry_id, arxiv, url, day in (
        (
            "solv-paper-1",
            "solv-int/0001001",
            "https://arxiv.org/abs/solv-int/0001001",
            "2000-01-01",
        ),
        (
            "solv-paper-2",
            "solv-int/0001002",
            "https://arxiv.org/abs/solv-int/0001002",
            "2000-01-02",
        ),
    ):
        payload = dict(base)
        payload.update(
            {
                "id": entry_id,
                "title": f"Legacy Archive Entry {entry_id}",
                "arxiv": arxiv,
                "url": url,
                "date": day,
                "tldr": f"Legacy archive entry {entry_id} that ends with a period.",
            }
        )
        (root / "data" / "entries" / "journal" / f"{entry_id}.yml").write_text(
            yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8"
        )

    validate = _run_cli(root, "validate", "--json")
    assert validate.returncode == 0
    assert validate.stderr == ""
    report = json.loads(validate.stdout)
    assert report["ok"] is True
    assert report["errors"] == []

    duplicate_path = root / "data" / "entries" / "journal" / "solv-paper-2.yml"
    duplicate = yaml.safe_load(duplicate_path.read_text(encoding="utf-8"))
    duplicate["arxiv"] = "solv-int/0001001v2"
    duplicate_path.write_text(
        yaml.safe_dump(duplicate, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    rejected = _run_cli(root, "validate", "--json")
    assert rejected.returncode == 1
    assert rejected.stderr == ""
    rejected_report = json.loads(rejected.stdout)
    assert rejected_report["ok"] is False
    assert len(rejected_report["errors"]) == 1
    assert "Duplicate arXiv id solv-int/0001001" in rejected_report["errors"][0]


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://[",
        "http://]",
        "http://[::1",
    ],
)
def test_cli_validate_json_and_build_reject_malformed_ipv6_urls(
    tmp_path: Path, bad_url: str
) -> None:
    """Malformed IPv6 URLs fail validation and block builds without tracebacks.

    Args:
        tmp_path: Pytest temporary directory.
        bad_url: Malformed URL written into the entry file.

    Returns:
        None: Asserts stable exit codes, JSON errors, and an unchanged repository.

    Examples:
        ```python
        test_cli_validate_json_and_build_reject_malformed_ipv6_urls(tmp_path, "http://[")
        ```
    """
    root = make_cli_repo(tmp_path)
    entry_path = root / "data" / "entries" / "journal" / "cli-entry.yml"
    payload = yaml.safe_load(entry_path.read_text(encoding="utf-8"))
    payload["url"] = bad_url
    entry_path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    expected_error = (
        "data/entries/journal/cli-entry.yml: Field 'url' must be an absolute http(s) URL."
    )
    before = _tree_hashes(root)

    validate = _run_cli(root, "validate", "--json")
    assert validate.returncode == 1
    assert validate.stderr == ""
    assert "Traceback" not in validate.stderr
    report = json.loads(validate.stdout)
    assert report["ok"] is False
    assert expected_error in report["errors"]
    assert _tree_hashes(root) == before

    build = _run_cli(root, "build")
    assert build.returncode == 1
    assert "Traceback" not in build.stderr
    assert expected_error in build.stderr
    assert _tree_hashes(root) == before


def test_cli_validate_json_and_build_reject_non_utf8_entry(tmp_path: Path) -> None:
    """Non-UTF-8 entry files fail validation and build without tracebacks.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts stable exit codes, JSON errors, and an unchanged repository.

    Examples:
        ```python
        test_cli_validate_json_and_build_reject_non_utf8_entry(tmp_path)
        ```
    """
    root = make_cli_repo(tmp_path)
    entry_path = root / "data" / "entries" / "journal" / "cli-entry.yml"
    entry_path.write_bytes(b"id: cli-entry\ntitle: caf\xe9\n")
    relative = "data/entries/journal/cli-entry.yml"
    before = _tree_hashes(root)

    validate = _run_cli(root, "validate", "--json")
    assert validate.returncode == 1
    assert validate.stderr == ""
    assert "Traceback" not in validate.stderr
    report = json.loads(validate.stdout)
    assert report["ok"] is False
    matching_errors = [
        error for error in report["errors"] if error.startswith(f"{relative}:")
    ]
    assert len(matching_errors) == 1
    assert "UTF-8" in matching_errors[0]
    assert _tree_hashes(root) == before

    build = _run_cli(root, "build")
    assert build.returncode == 1
    assert "Traceback" not in build.stderr
    assert f"error: {relative}:" in build.stderr
    assert "UTF-8" in build.stderr
    assert _tree_hashes(root) == before

@pytest.mark.parametrize(
    "bad_url",
    [
        "http://[",
        "http://]",
        "http://[::1",
    ],
)
def test_cli_validate_json_and_build_reject_malformed_ipv6_metrics_urls(
    tmp_path: Path, bad_url: str
) -> None:
    """Malformed IPv6 citation URLs in metrics fail validation and block builds.

    Args:
        tmp_path: Pytest temporary directory.
        bad_url: Malformed URL written into the metrics record.

    Returns:
        None: Asserts stable exit codes, JSON errors, and an unchanged repository.

    Examples:
        ```python
        test_cli_validate_json_and_build_reject_malformed_ipv6_metrics_urls(
            tmp_path, "http://["
        )
        ```
    """
    root = _make_search_cli_repo(tmp_path)
    metrics_path = root / "data" / "metrics.yml"
    payload = yaml.safe_load(metrics_path.read_text(encoding="utf-8"))
    payload["entries"]["alpha-full-duplex"]["citations"]["url"] = bad_url
    metrics_path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    expected_error = (
        "data/metrics.yml: alpha-full-duplex: citations.url must be an http(s) URL when present."
    )
    before = _tree_hashes(root)

    validate = _run_cli(root, "validate", "--json")
    assert validate.returncode == 1
    assert validate.stderr == ""
    assert "Traceback" not in validate.stderr
    report = json.loads(validate.stdout)
    assert report["ok"] is False
    assert expected_error in report["errors"]
    assert _tree_hashes(root) == before

    build = _run_cli(root, "build")
    assert build.returncode == 1
    assert "Traceback" not in build.stderr
    assert expected_error in build.stderr
    assert _tree_hashes(root) == before

@pytest.mark.parametrize(
    "good_url",
    [
        "http://example.com",
        "https://example.com/path?query=1#section",
        "http://[::1]/status",
        "https://[2001:db8::1]/path",
    ],
)
def test_cli_validate_json_and_build_accept_http_and_ipv6_metrics_urls(
    tmp_path: Path, good_url: str
) -> None:
    """Valid HTTP(S) and IPv6 citation URLs in metrics pass validation and build.

    Args:
        tmp_path: Pytest temporary directory.
        good_url: Valid URL written into the metrics record.

    Returns:
        None: Asserts validation JSON success and a successful build.

    Examples:
        ```python
        test_cli_validate_json_and_build_accept_http_and_ipv6_metrics_urls(
            tmp_path, "https://[2001:db8::1]/path"
        )
        ```
    """
    root = _make_search_cli_repo(tmp_path)
    metrics_path = root / "data" / "metrics.yml"
    payload = yaml.safe_load(metrics_path.read_text(encoding="utf-8"))
    payload["entries"]["alpha-full-duplex"]["citations"]["url"] = good_url
    metrics_path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )

    validate = _run_cli(root, "validate", "--json")
    assert validate.returncode == 0
    assert validate.stderr == ""
    report = json.loads(validate.stdout)
    assert report["ok"] is True
    assert report["errors"] == []

    build = _run_cli(root, "build")
    assert build.returncode == 0, build.stderr
    assert "Traceback" not in build.stderr

@pytest.mark.parametrize(
    "good_url",
    [
        "http://example.com",
        "https://example.com/path?query=1#section",
        "https://[2001:db8::1]/path",
    ],
)
def test_cli_validate_json_and_build_accept_http_and_ipv6_urls(
    tmp_path: Path, good_url: str
) -> None:
    """Valid HTTP(S) and IPv6 literal URLs pass validation and build.

    Args:
        tmp_path: Pytest temporary directory.
        good_url: Valid URL written into the entry file.

    Returns:
        None: Asserts validation JSON success and a successful build.

    Examples:
        ```python
        test_cli_validate_json_and_build_accept_http_and_ipv6_urls(
            tmp_path, "https://[2001:db8::1]/path"
        )
        ```
    """
    root = make_cli_repo(tmp_path)
    entry_path = root / "data" / "entries" / "journal" / "cli-entry.yml"
    payload = yaml.safe_load(entry_path.read_text(encoding="utf-8"))
    payload["url"] = good_url
    entry_path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )

    validate = _run_cli(root, "validate", "--json")
    assert validate.returncode == 0
    assert validate.stderr == ""
    report = json.loads(validate.stdout)
    assert report["ok"] is True
    assert report["errors"] == []

    build = _run_cli(root, "build")
    assert build.returncode == 0, build.stderr
    assert "Traceback" not in build.stderr


def test_cli_query_document_search_example(tmp_path: Path) -> None:
    """The documented hyphenated search command succeeds with heat ordering.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts exit code, limit, and heat-sorted matches.

    Examples:
        ```python
        test_cli_query_document_search_example(tmp_path)
        ```
    """
    root = _make_search_cli_repo(tmp_path)
    build = _run_cli(root, "build")
    assert build.returncode == 0, build.stderr

    result = _run_cli(
        root,
        "query",
        "--search",
        "full-duplex",
        "--sort",
        "heat",
        "--limit",
        "3",
    )

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert "Traceback" not in result.stderr
    assert result.stdout.index("Alpha Full-Duplex Voice") < result.stdout.index(
        "Beta Robot-Use Agent"
    )
    assert result.stdout.index("Beta Robot-Use Agent") < result.stdout.index(
        "Gamma Full-Duplex Interaction"
    )
    assert "Delta Streaming Notes" not in result.stdout


def test_cli_query_preserves_phrases_operators_and_hyphen_terms(tmp_path: Path) -> None:
    """Hyphenated terms, quoted phrases, and FTS5 operators all remain searchable.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts JSON search results for several legal FTS5 queries.

    Examples:
        ```python
        test_cli_query_preserves_phrases_operators_and_hyphen_terms(tmp_path)
        ```
    """
    root = _make_search_cli_repo(tmp_path)
    build = _run_cli(root, "build")
    assert build.returncode == 0, build.stderr

    plain = _run_cli(root, "query", "--search", "robot-use", "--json")
    assert plain.returncode == 0, plain.stderr
    assert [row["id"] for row in json.loads(plain.stdout)] == [
        "beta-robot-use",
        "epsilon-robot-use",
    ]

    quoted = _run_cli(root, "query", "--search", '"full-duplex"', "--json")
    assert quoted.returncode == 0, quoted.stderr
    assert [row["id"] for row in json.loads(quoted.stdout)] == [
        "alpha-full-duplex",
        "beta-robot-use",
        "gamma-duplex",
        "delta-streaming-notes",
    ]

    combined = _run_cli(
        root,
        "query",
        "--search",
        "robot-use OR full-duplex",
        "--sort",
        "title",
        "--json",
    )
    assert combined.returncode == 0, combined.stderr
    assert [row["id"] for row in json.loads(combined.stdout)] == [
        "alpha-full-duplex",
        "beta-robot-use",
        "delta-streaming-notes",
        "epsilon-robot-use",
        "gamma-duplex",
    ]

    column = _run_cli(root, "query", "--search", "title:full-duplex", "--json")
    assert column.returncode == 0, column.stderr
    assert [row["id"] for row in json.loads(column.stdout)] == [
        "alpha-full-duplex",
        "gamma-duplex",
    ]


def test_cli_query_filters_sort_limit_and_json(tmp_path: Path) -> None:
    """Ordinary filters, sorting, limits, and JSON output keep working.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts filtered, sorted, and limited JSON rows.

    Examples:
        ```python
        test_cli_query_filters_sort_limit_and_json(tmp_path)
        ```
    """
    root = _make_search_cli_repo(tmp_path)
    build = _run_cli(root, "build")
    assert build.returncode == 0, build.stderr

    filtered = _run_cli(
        root,
        "query",
        "--search",
        "full-duplex",
        "--source",
        "blog",
        "--tag",
        "media/full-duplex",
        "--venue-type",
        "blog",
        "--featured",
        "--sort",
        "citations",
        "--limit",
        "1",
        "--json",
    )
    assert filtered.returncode == 0, filtered.stderr
    rows = json.loads(filtered.stdout)
    assert len(rows) == 1
    assert rows[0]["id"] == "alpha-full-duplex"
    assert rows[0]["authors"] == ["Ada Lovelace"]
    assert rows[0]["tags"] == [
        "topic/voice-agents",
        "media/full-duplex",
        "artifact/article",
        "platform/official-blog",
    ]
    assert rows[0]["featured"] is True
    assert rows[0]["citation_count"] == 10
    assert rows[0]["heat_score"] == 2.1

    paged = _run_cli(
        root,
        "query",
        "--source",
        "blog",
        "--sort",
        "title",
        "--limit",
        "1",
        "--json",
    )
    assert paged.returncode == 0, paged.stderr
    assert [row["id"] for row in json.loads(paged.stdout)] == ["alpha-full-duplex"]

    expanded = _run_cli(
        root,
        "query",
        "--source",
        "blog",
        "--sort",
        "title",
        "--limit",
        "2",
        "--json",
    )
    assert expanded.returncode == 0, expanded.stderr
    assert [row["id"] for row in json.loads(expanded.stdout)] == [
        "alpha-full-duplex",
        "delta-streaming-notes",
    ]


@pytest.mark.parametrize(
    ("search", "fragment"),
    [
        ('"', "unterminated string"),
        ("full AND", "fts5: syntax error"),
        ("foo & bar", "fts5: syntax error"),
        ("missing-column:full-duplex", "no such column: missing-column"),
        ("(", "fts5: syntax error"),
        ("full-duplex OR", "fts5: syntax error"),
    ],
)
def test_cli_query_reports_malformed_search_as_error(
    tmp_path: Path, search: str, fragment: str
) -> None:
    """Malformed FTS5 input exits non-zero with a readable error and no traceback.

    Args:
        tmp_path: Pytest temporary directory.
        search: Malformed search expression passed to ``--search``.
        fragment: SQLite error detail expected in stderr.

    Returns:
        None: Asserts stable failure output and non-zero exit code.

    Examples:
        ```python
        test_cli_query_reports_malformed_search_as_error(tmp_path, '"', "unterminated string")
        ```
    """
    root = _make_search_cli_repo(tmp_path)
    build = _run_cli(root, "build")
    assert build.returncode == 0, build.stderr

    result = _run_cli(root, "query", "--search", search, "--json")

    assert result.returncode == 1
    assert result.stdout == ""
    assert "Traceback" not in result.stderr
    assert result.stderr.startswith("error: invalid search query: ")
    assert fragment in result.stderr


class _QueryTableParser(HTMLParser):
    """Parse rendered query output into table rows and link destinations."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self.hrefs: list[str | None] = []
        self.images: list[dict[str, str | None]] = []
        self._row: list[str] | None = None
        self._cell_parts: list[str] = []
        self._in_cell = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "tr":
            self._row = []
        elif tag in {"td", "th"}:
            self._in_cell = True
            self._cell_parts = []
        elif tag == "a":
            self.hrefs.append(attributes.get("href"))
        elif tag == "img":
            self.images.append(attributes)

    def handle_endtag(self, tag: str) -> None:
        if tag in {"td", "th"} and self._row is not None:
            self._row.append("".join(self._cell_parts).strip())
            self._in_cell = False
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell_parts.append(data)


def _parse_query_table(output: str) -> _QueryTableParser:
    """Render query Markdown with real Python-Markdown and parse table cells."""
    parser = _QueryTableParser()
    parser.feed(markdown.markdown(output, extensions=["tables"]))
    parser.close()
    return parser


@pytest.mark.parametrize(
    "entry_url",
    [
        "https://example.com/paper_(v2)",
        "https://example.com/a|b",
        "https://example.com/a(b|c)d",
        "https://example.com/a)[forged](https://evil.example/x",
        "https://example.com/a](https://evil.example/x",
    ],
    ids=["parens", "pipe", "parens-and-pipe", "forged-another-link", "bracket-link"],
)
def test_cli_query_escapes_markdown_table_url_targets(tmp_path: Path, entry_url: str) -> None:
    """Query Markdown keeps one safe link and seven columns for special URL targets."""
    root = make_cli_repo(tmp_path)
    entry_path = root / "data" / "entries" / "journal" / "cli-entry.yml"
    entry = yaml.safe_load(entry_path.read_text(encoding="utf-8"))
    entry["url"] = entry_url
    entry_path.write_text(
        yaml.safe_dump(entry, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    build = _run_cli(root, "build")
    assert build.returncode == 0, build.stderr

    result = _run_cli(root, "query")
    assert result.returncode == 0, result.stderr
    parser = _parse_query_table(result.stdout)

    assert len(parser.rows) == 2
    assert all(len(row) == 7 for row in parser.rows)
    assert parser.hrefs == [entry_url]
    assert parser.images == []
    assert parser.rows[1][1] == "A CLI Test Entry"

    filtered = _run_cli(root, "query", "--search", "CLI", "--sort", "title", "--limit", "1")
    assert filtered.returncode == 0, filtered.stderr
    assert _parse_query_table(filtered.stdout).hrefs == [entry_url]

    structured = _run_cli(root, "query", "--json")
    assert structured.returncode == 0, structured.stderr
    rows = json.loads(structured.stdout)
    assert [row["url"] for row in rows] == [entry_url]


def test_cli_query_keeps_plain_url_readable_and_json_structured(tmp_path: Path) -> None:
    """Ordinary URLs stay readable in Markdown and keep their JSON fields intact."""
    root = make_cli_repo(tmp_path)
    build = _run_cli(root, "build")
    assert build.returncode == 0, build.stderr

    result = _run_cli(root, "query")
    assert result.returncode == 0, result.stderr
    assert "[A CLI Test Entry](https://arxiv.org/abs/2612.00009)" in result.stdout
    parser = _parse_query_table(result.stdout)
    assert len(parser.rows) == 2
    assert all(len(row) == 7 for row in parser.rows)
    assert parser.hrefs == ["https://arxiv.org/abs/2612.00009"]

    structured = _run_cli(root, "query", "--json")
    assert structured.returncode == 0, structured.stderr
    rows = json.loads(structured.stdout)
    assert len(rows) == 1
    assert rows[0]["id"] == "cli-entry"
    assert rows[0]["url"] == "https://arxiv.org/abs/2612.00009"
    assert rows[0]["tags"] == ["topic/robot-use-agents", "artifact/paper", "platform/arxiv"]

@pytest.mark.parametrize(
    ("metrics_text", "expected_error"),
    [
        ("schema_version: [\n", "Metrics YAML is invalid:"),
        (
            "- schema_version: 1\n- generated_at: 2026-12-16T00:00:00Z\n",
            "Metrics file must contain a mapping.",
        ),
    ],
    ids=["malformed-yaml-syntax", "invalid-structure"],
)
@pytest.mark.parametrize("build_args", [[], ["--no-build"]], ids=["build", "no-build"])
def test_cli_refresh_rejects_invalid_metrics_without_writing(
    tmp_path: Path,
    metrics_text: str,
    expected_error: str,
    build_args: list[str],
) -> None:
    """Malformed or invalid metrics fail refresh cleanly and write no artifacts.

    Args:
        tmp_path: Pytest temporary directory.
        metrics_text: Invalid metrics YAML written to ``data/metrics.yml``.
        expected_error: Error fragment identifying the concrete failure.
        build_args: Refresh flags selecting the default build or ``--no-build`` path.

    Returns:
        None: Asserts exit code, stderr, and an unchanged repository tree.

    Examples:
        ```python
        test_cli_refresh_rejects_invalid_metrics_without_writing(
            tmp_path, "schema_version: [\n", "Metrics YAML is invalid:", []
        )
        ```
    """
    root = _make_search_cli_repo(tmp_path)
    (root / "data" / "metrics.yml").write_text(metrics_text, encoding="utf-8")
    before = _tree_hashes(root)

    result = _run_cli(root, "refresh", "--offline", *build_args)

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert "data/metrics.yml" in result.stderr
    assert expected_error in result.stderr
    assert _tree_hashes(root) == before

def test_cli_refresh_offline_success_output_unchanged(tmp_path: Path) -> None:
    """A normal offline refresh keeps its success output and rebuilds artifacts.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts exact offline status lines and build summary paths.

    Examples:
        ```python
        test_cli_refresh_offline_success_output_unchanged(tmp_path)
        ```
    """
    root = make_cli_repo(tmp_path)

    result = _run_cli(root, "refresh", "--offline")

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert result.stdout.splitlines() == [
        "Offline mode: skipped network fetches.",
        "Built 1 entries (journal=1, conference=0, blog=0, social=0, video=0).",
        f"SQLite: {root / 'data' / 'rua.sqlite'}",
        f"README: {root / 'README.md'}",
        f"Exports: {root / 'data' / 'exports'}",
    ]


def test_cli_build_neutralizes_csv_formula_prefixes(tmp_path: Path) -> None:
    """A real CLI build neutralizes formula prefixes in entries.csv only.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts CSV cells are neutralized while JSON and SQLite keep raw text.

    Examples:
        ```python
        test_cli_build_neutralizes_csv_formula_prefixes(tmp_path)
        ```
    """
    root = make_cli_repo(tmp_path)
    journal_dir = root / "data" / "entries" / "journal"
    (journal_dir / "cli-entry.yml").unlink()
    raw_entries = {
        "equals-entry": {
            "title": '=HYPERLINK("http://example.com","click") Formula Title',
            "authors": ["=A1", "Alice Example"],
            "venue": "=1+1 Venue",
            "tldr": "=SUM(1,2) formula summary that is long enough to validate.",
        },
        "plus-entry": {
            "title": "+1+1 Formula Title",
            "authors": ["+Alice Example"],
            "venue": "+Summit",
            "tldr": "Plain plus summary that is long enough to validate cleanly.",
        },
        "minus-entry": {
            "title": "-2-3 Formula Title",
            "authors": ["-Bob Example"],
            "venue": "-Workshop",
            "tldr": "Plain minus summary that is long enough to validate cleanly.",
        },
        "at-entry": {
            "title": '@SUM(1,2) Formula "Title"',
            "authors": ["@carol", "Carol Example"],
            "venue": "@Channel",
            "tldr": '-Summary, with a comma, "quotes", and enough length to pass.',
        },
        "plain-entry": {
            "title": 'Plain, "quoted" Title',
            "authors": ["Alice Example", "Bob Example"],
            "venue": "Normal, Venue",
            "tldr": 'Plain summary with a comma, "quotes", and enough length to pass.',
        },
    }
    for entry_id, fields in raw_entries.items():
        entry = {
            "id": entry_id,
            "source_type": "journal",
            "kind": "paper",
            "date": "2026-12-10",
            "venue_type": "preprint",
            "url": f"https://example.com/{entry_id}",
            "tags": ["topic/robot-use-agents", "artifact/paper"],
            **fields,
        }
        (journal_dir / f"{entry_id}.yml").write_text(
            yaml.safe_dump(entry, sort_keys=False, allow_unicode=True), encoding="utf-8"
        )

    validate = _run_cli(root, "validate", "--json")
    assert validate.returncode == 0, validate.stderr
    assert json.loads(validate.stdout)["ok"] is True

    build = _run_cli(root, "build")
    assert build.returncode == 0, build.stderr
    assert "Traceback" not in build.stderr

    with (root / "data" / "exports" / "entries.csv").open(encoding="utf-8", newline="") as handle:
        parsed_rows = list(csv.DictReader(handle))
    csv_rows = {row["id"]: row for row in parsed_rows}
    assert set(csv_rows) == set(raw_entries)

    assert csv_rows["equals-entry"]["title"] == (
        "'=HYPERLINK(\"http://example.com\",\"click\") Formula Title"
    )
    assert csv_rows["equals-entry"]["authors"] == "'=A1; Alice Example"
    assert csv_rows["equals-entry"]["venue"] == "'=1+1 Venue"
    assert csv_rows["equals-entry"]["tldr"] == (
        "'=SUM(1,2) formula summary that is long enough to validate."
    )
    assert csv_rows["plus-entry"]["title"] == "'+1+1 Formula Title"
    assert csv_rows["plus-entry"]["authors"] == "'+Alice Example"
    assert csv_rows["plus-entry"]["venue"] == "'+Summit"
    assert csv_rows["minus-entry"]["title"] == "'-2-3 Formula Title"
    assert csv_rows["minus-entry"]["authors"] == "'-Bob Example"
    assert csv_rows["minus-entry"]["venue"] == "'-Workshop"
    assert csv_rows["at-entry"]["title"] == '\'@SUM(1,2) Formula "Title"'
    assert csv_rows["at-entry"]["authors"] == "'@carol; Carol Example"
    assert csv_rows["at-entry"]["venue"] == "'@Channel"
    assert csv_rows["at-entry"]["tldr"] == (
        "\'-Summary, with a comma, \"quotes\", and enough length to pass."
    )

    assert csv_rows["plain-entry"]["title"] == 'Plain, "quoted" Title'
    assert csv_rows["plain-entry"]["authors"] == "Alice Example; Bob Example"
    assert csv_rows["plain-entry"]["venue"] == "Normal, Venue"
    assert csv_rows["plain-entry"]["tldr"] == (
        'Plain summary with a comma, "quotes", and enough length to pass.'
    )
    assert csv_rows["plus-entry"]["date"] == "2026-12-10"
    assert csv_rows["plus-entry"]["url"] == "https://example.com/plus-entry"
    assert csv_rows["plus-entry"]["tags"] == "topic/robot-use-agents;artifact/paper"

    for row in parsed_rows:
        for column, value in row.items():
            assert not value.startswith(("=", "+", "-", "@", "\t", "\r", "\n")), column

    exported = json.loads((root / "data" / "exports" / "entries.json").read_text(encoding="utf-8"))
    by_id = {item["id"]: item for item in exported}
    for entry_id, fields in raw_entries.items():
        assert by_id[entry_id]["title"] == fields["title"]
        assert by_id[entry_id]["venue"] == fields["venue"]
        assert by_id[entry_id]["tldr"] == fields["tldr"]
        assert by_id[entry_id]["authors"] == fields["authors"]

    connection = sqlite3.connect(root / "data" / "rua.sqlite")
    try:
        sqlite_rows = {
            row_id: (title, venue, tldr)
            for row_id, title, venue, tldr in connection.execute(
                "SELECT id, title, venue, tldr FROM entries"
            )
        }
    finally:
        connection.close()
    for entry_id, fields in raw_entries.items():
        assert sqlite_rows[entry_id] == (fields["title"], fields["venue"], fields["tldr"])
