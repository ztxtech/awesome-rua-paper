"""Regression tests for backslash rejection in HTTP(S) URLs."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_cli_repo(tmp_path: Path) -> Path:
    """Create a one-entry temporary repository for CLI URL validation tests.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        Path: Temporary repository root.

    Examples:
        ```python
        _make_cli_repo(Path("/tmp/example"))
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
        "authors": ["Example Author"],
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


def _tree_hashes(path: Path) -> dict[str, str]:
    """Record SHA-256 hashes for every file below a directory.

    Args:
        path: Directory to hash.

    Returns:
        dict[str, str]: Relative POSIX paths mapped to SHA-256 hex digests.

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


@pytest.mark.parametrize(
    ("field", "bad_url", "expected_detail"),
    [
        ("url", "https://example.com/a\\", "Field 'url' must be an absolute http(s) URL."),
        ("url", "https://example.com/a\\b", "Field 'url' must be an absolute http(s) URL."),
        ("links", "https://example.com/a\\", "Link 'code' must be an absolute http(s) URL."),
        ("links", "https://example.com/a\\b", "Link 'code' must be an absolute http(s) URL."),
    ],
    ids=["url-trailing", "url-middle", "links-trailing", "links-middle"],
)
def test_cli_validate_json_and_build_reject_backslash_urls(
    tmp_path: Path, field: str, bad_url: str, expected_detail: str
) -> None:
    r"""Backslash URLs fail validation and block builds for entry and link fields.

    Args:
        tmp_path: Pytest temporary directory.
        field: Entry field receiving the invalid URL.
        bad_url: URL containing a trailing or embedded backslash.
        expected_detail: Validation error text expected in CLI output.

    Returns:
        None: Asserts stable exit codes, JSON errors, and an unchanged repository.

    Examples:
        ```python
        test_cli_validate_json_and_build_reject_backslash_urls(
            tmp_path, "url", "https://example.com/a\\", "Field 'url' must be an absolute http(s) URL."
        )
        ```
    """
    root = _make_cli_repo(tmp_path)
    entry_path = root / "data" / "entries" / "journal" / "cli-entry.yml"
    payload = yaml.safe_load(entry_path.read_text(encoding="utf-8"))
    if field == "url":
        payload["url"] = bad_url
    else:
        payload.setdefault("links", {})["code"] = bad_url
    entry_path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    expected_error = f"data/entries/journal/cli-entry.yml: {expected_detail}"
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
