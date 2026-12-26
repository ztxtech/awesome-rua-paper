"""Regression tests for non-UTF-8 metrics and taxonomy files."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from rua_awesome.metrics import MetricsFile, load_metrics, save_metrics
from rua_awesome.models import ValidationError
from rua_awesome.taxonomy import load_taxonomy

REPO_ROOT = Path(__file__).resolve().parents[1]
CORRUPTED_BYTES = b"\xff\xfe\x00bad"


def _make_repo(tmp_path: Path) -> Path:
    """Create a one-entry temporary repository without a metrics snapshot.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        Path: Temporary repository root.

    Examples:
        ```python
        _make_repo(Path("/tmp/example"))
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
        "authors": ["Test Author"],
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
        _run_cli(Path("/tmp/example"), "validate", "--json")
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


def _tree_hashes(root: Path) -> dict[str, str]:
    """Record SHA-256 hashes for every file below a directory.

    Args:
        root: Directory to hash.

    Returns:
        dict[str, str]: Relative POSIX paths mapped to lowercase SHA-256 hex digests.

    Examples:
        ```python
        _tree_hashes(Path("/tmp/example"))
        ```
    """
    hashes: dict[str, str] = {}
    for item in sorted(root.rglob("*")):
        if item.is_file():
            relative = item.relative_to(root).as_posix()
            hashes[relative] = hashlib.sha256(item.read_bytes()).hexdigest()
    return hashes


@pytest.mark.parametrize(
    ("filename", "relative"),
    [("metrics.yml", "data/metrics.yml"), ("taxonomy.yml", "data/taxonomy.yml")],
    ids=["metrics", "taxonomy"],
)
def test_cli_validate_json_reports_non_utf8_data_files(
    tmp_path: Path, filename: str, relative: str
) -> None:
    """Non-UTF-8 metrics and taxonomy fail validate --json with structured errors.

    Args:
        tmp_path: Pytest temporary directory.
        filename: Data file name to corrupt.
        relative: Expected repository-relative path in the error message.

    Returns:
        None: Asserts exit code, JSON output, and error text.

    Examples:
        ```python
        test_cli_validate_json_reports_non_utf8_data_files(Path("/tmp"), "metrics.yml", "data/metrics.yml")
        ```
    """
    root = _make_repo(tmp_path)
    (root / "data" / filename).write_bytes(CORRUPTED_BYTES)

    result = _run_cli(root, "validate", "--json")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    errors = payload["errors"]
    assert any(
        relative in message and "not valid UTF-8" in message and "Re-save" in message
        for message in errors
    ), errors


@pytest.mark.parametrize(
    ("filename", "relative"),
    [("metrics.yml", "data/metrics.yml"), ("taxonomy.yml", "data/taxonomy.yml")],
    ids=["metrics", "taxonomy"],
)
def test_cli_build_rejects_non_utf8_data_files_without_writing(
    tmp_path: Path, filename: str, relative: str
) -> None:
    """Non-UTF-8 metrics and taxonomy fail build before replacing any artifact.

    Args:
        tmp_path: Pytest temporary directory.
        filename: Data file name to corrupt.
        relative: Expected repository-relative path in the error message.

    Returns:
        None: Asserts exit code, error text, and unchanged tree hashes.

    Examples:
        ```python
        test_cli_build_rejects_non_utf8_data_files_without_writing(Path("/tmp"), "metrics.yml", "data/metrics.yml")
        ```
    """
    root = _make_repo(tmp_path)
    baseline = _run_cli(root, "build")
    assert baseline.returncode == 0, baseline.stderr
    (root / "data" / filename).write_bytes(CORRUPTED_BYTES)
    before = _tree_hashes(root)

    result = _run_cli(root, "build")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert relative in result.stderr
    assert "not valid UTF-8" in result.stderr
    assert "Re-save" in result.stderr
    assert _tree_hashes(root) == before


@pytest.mark.parametrize(
    ("filename", "relative"),
    [("metrics.yml", "data/metrics.yml"), ("taxonomy.yml", "data/taxonomy.yml")],
    ids=["metrics", "taxonomy"],
)
def test_cli_refresh_rejects_non_utf8_data_files_without_writing(
    tmp_path: Path, filename: str, relative: str
) -> None:
    """Non-UTF-8 metrics and taxonomy fail offline refresh cleanly without writes.

    Args:
        tmp_path: Pytest temporary directory.
        filename: Data file name to corrupt.
        relative: Expected repository-relative path in the error message.

    Returns:
        None: Asserts exit code, single error line, and unchanged tree hashes.

    Examples:
        ```python
        test_cli_refresh_rejects_non_utf8_data_files_without_writing(Path("/tmp"), "metrics.yml", "data/metrics.yml")
        ```
    """
    root = _make_repo(tmp_path)
    (root / "data" / filename).write_bytes(CORRUPTED_BYTES)
    before = _tree_hashes(root)

    result = _run_cli(root, "refresh", "--offline", "--no-build")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert relative in result.stderr
    assert "not valid UTF-8" in result.stderr
    assert "Re-save" in result.stderr
    lines = result.stderr.strip().splitlines()
    assert len(lines) == 1 and lines[0].startswith("error:")
    assert _tree_hashes(root) == before


def test_cli_discover_dry_run_rejects_non_utf8_taxonomy_without_writing(
    tmp_path: Path,
) -> None:
    """Non-UTF-8 taxonomy fails discover --dry-run cleanly before any writes.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts exit code, single error line, and unchanged tree hashes.

    Examples:
        ```python
        test_cli_discover_dry_run_rejects_non_utf8_taxonomy_without_writing(Path("/tmp"))
        ```
    """
    root = _make_repo(tmp_path)
    (root / "data" / "taxonomy.yml").write_bytes(CORRUPTED_BYTES)
    before = _tree_hashes(root)

    result = _run_cli(root, "discover", "--dry-run")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert "data/taxonomy.yml" in result.stderr
    assert "not valid UTF-8" in result.stderr
    assert "Re-save" in result.stderr
    lines = result.stderr.strip().splitlines()
    assert len(lines) == 1 and lines[0].startswith("error:")
    assert _tree_hashes(root) == before


def test_loaders_reject_non_utf8_with_relative_path_and_hint(tmp_path: Path) -> None:
    """Direct loaders raise ValidationError naming the relative path and UTF-8 fix.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts both loader messages include path, cause, and fix hint.

    Examples:
        ```python
        test_loaders_reject_non_utf8_with_relative_path_and_hint(Path("/tmp"))
        ```
    """
    root = _make_repo(tmp_path)
    metrics_path = root / "data" / "metrics.yml"
    metrics_path.write_bytes(CORRUPTED_BYTES)
    with pytest.raises(ValidationError) as metrics_error:
        load_metrics(metrics_path)
    metrics_message = " ".join(metrics_error.value.errors)
    assert "data/metrics.yml" in metrics_message
    assert "not valid UTF-8" in metrics_message
    assert "Re-save the file with UTF-8 encoding." in metrics_message

    taxonomy_path = root / "data" / "taxonomy.yml"
    taxonomy_path.write_bytes(CORRUPTED_BYTES)
    with pytest.raises(ValidationError) as taxonomy_error:
        load_taxonomy(taxonomy_path)
    taxonomy_message = " ".join(taxonomy_error.value.errors)
    assert "data/taxonomy.yml" in taxonomy_message
    assert "not valid UTF-8" in taxonomy_message
    assert "Re-save the file with UTF-8 encoding." in taxonomy_message


def test_save_metrics_blocks_stale_save_when_disk_file_becomes_non_utf8(
    tmp_path: Path,
) -> None:
    """A non-UTF-8 metrics file causes a conflict instead of a decode traceback.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts conflict error and preserved corrupted bytes.

    Examples:
        ```python
        test_save_metrics_blocks_stale_save_when_disk_file_becomes_non_utf8(Path("/tmp"))
        ```
    """
    root = _make_repo(tmp_path)
    metrics_path = root / "data" / "metrics.yml"
    save_metrics(
        metrics_path,
        MetricsFile(schema_version=1, generated_at="2026-12-16T00:00:00Z", entries={}),
    )
    loaded = load_metrics(metrics_path, strict_heat=True)
    metrics_path.write_bytes(CORRUPTED_BYTES)

    with pytest.raises(ValidationError, match="Metrics conflict"):
        save_metrics(metrics_path, loaded)

    assert metrics_path.read_bytes() == CORRUPTED_BYTES
