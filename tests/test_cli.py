"""Tests for the command-line interface using a temporary repository."""

from __future__ import annotations

import io
import json
from contextlib import redirect_stdout
from pathlib import Path

import yaml

from rua_awesome.cli import main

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
    created = root / "data" / "entries" / "blog" / "a-new-blog-post.yml"
    assert created.exists()
    data = yaml.safe_load(created.read_text(encoding="utf-8"))
    assert data["source_type"] == "blog"
    assert data["kind"] == "blog"
    assert data["venue_type"] == "blog"
    assert data["tags"] == ["topic/robot-use-agents"]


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
