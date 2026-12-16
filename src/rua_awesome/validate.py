"""Validation reports, changed-file labels, and optional URL checks."""

from __future__ import annotations

import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import requests

from .build import RepositoryState, load_repository
from .config import USER_AGENT
from .models import SOURCE_TYPES, ValidationError

ENTRY_PATH_PATTERN = re.compile(
    "^data/entries/({})/[^/]+\\.ya?ml$".format("|".join(SOURCE_TYPES))
)
URL_OK_STATUSES = {401, 403, 405, 429}
URL_TIMEOUT_SECONDS = 10.0
URL_MAX_WORKERS = 8


@dataclass
class ValidationReport:
    """Result of validating the repository.

    Attributes:
        errors: Blocking validation errors.
        warnings: Non-blocking warnings.
        checked_entries: Number of parsed entries checked.
        changed: Changed entry summaries with path, status, and message.
        labels: Suggested pull-request labels.
        missing_metrics: Entry ids that will receive default metrics.
        base_ref: Base ref used for changed-file detection, if any.
    """

    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checked_entries: int = 0
    changed: list[dict[str, str]] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    missing_metrics: list[str] = field(default_factory=list)
    base_ref: str | None = None


def detect_changed_files(root: Path | str, base_ref: str | None) -> list[str]:
    """List files changed against a git ref and untracked entry files.

    Args:
        root: Repository root directory.
        base_ref: Base branch or commit such as ``origin/main``; ``None`` compares
            against ``HEAD``.

    Returns:
        list[str]: Repository-relative POSIX paths, empty when git is unavailable.

    Examples:
        ```python
        detect_changed_files(".", "origin/main")
        ```
    """
    repo_root = Path(root)
    commands: list[list[str]] = []
    if base_ref:
        commands.append(["git", "diff", "--name-only", "--diff-filter=ACMR", f"{base_ref}...HEAD"])
    else:
        commands.append(["git", "diff", "--name-only", "--diff-filter=ACMR", "HEAD"])
    commands.append(["git", "ls-files", "--others", "--exclude-standard"])
    changed: set[str] = set()
    for command in commands:
        try:
            completed = subprocess.run(
                command,
                cwd=repo_root,
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if completed.returncode != 0:
            continue
        for line in completed.stdout.splitlines():
            cleaned = line.strip().replace("\\", "/")
            if cleaned:
                changed.add(cleaned)
    return sorted(changed)


def check_entry_urls(
    entries: list[Any],
    *,
    timeout: float = URL_TIMEOUT_SECONDS,
    max_workers: int = URL_MAX_WORKERS,
) -> list[str]:
    """Check entry URLs with HTTP requests and report unreachable links as warnings.

    Args:
        entries: Entries with ``id`` and ``url`` attributes.
        timeout: Per-request timeout in seconds.
        max_workers: Maximum concurrent HTTP checks; must be at least 1.

    Returns:
        list[str]: Warning messages for URLs that failed the check.

    Examples:
        ```python
        check_entry_urls(entries, timeout=5.0, max_workers=4)
        ```
    """
    if not entries:
        return []

    def probe(entry: Any) -> str | None:
        """Request one entry URL and return a warning when it looks unreachable.

        Args:
            entry: Entry with ``id`` and ``url`` attributes.

        Returns:
            str | None: Warning text, or ``None`` when reachable or bot-blocked.

        Examples:
            ```python
            probe(entry)
            ```
        """
        try:
            response = requests.get(
                entry.url,
                timeout=timeout,
                allow_redirects=True,
                stream=True,
                headers={"User-Agent": USER_AGENT},
            )
            status = response.status_code
            response.close()
            if status >= 400 and status not in URL_OK_STATUSES:
                return f"URL check for '{entry.id}' returned HTTP {status}: {entry.url}"
        except requests.RequestException as exc:
            return f"URL check for '{entry.id}' failed ({type(exc).__name__}): {entry.url}"
        return None

    warnings: list[str] = []
    workers = max(1, min(int(max_workers), URL_MAX_WORKERS))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        for result in executor.map(probe, entries):
            if result:
                warnings.append(result)
    return warnings


def collect_changed_summaries(
    state: RepositoryState,
    changed_files: list[str],
) -> list[dict[str, str]]:
    """Describe how changed entry files relate to validated entries and errors.

    Args:
        state: Loaded repository state.
        changed_files: Repository-relative changed file paths.

    Returns:
        list[dict[str, str]]: Summaries with ``path``, ``status``, and ``message``.

    Examples:
        ```python
        collect_changed_summaries(state, ["data/entries/journal/openrua.yml"])
        ```
    """
    entries_by_stem = {entry.id: entry for entry in state.entries}
    summaries: list[dict[str, str]] = []
    for path in changed_files:
        if not ENTRY_PATH_PATTERN.match(path):
            continue
        stem = Path(path).stem
        matching_errors = [error for error in state.errors if error.startswith(f"{path}:")]
        if matching_errors:
            summaries.append(
                {
                    "path": path,
                    "status": "❌ invalid",
                    "message": "; ".join(matching_errors[:3]),
                }
            )
            continue
        entry = entries_by_stem.get(stem)
        if entry is None:
            summaries.append(
                {"path": path, "status": "⚠️ not loaded", "message": "File did not parse into an entry."}
            )
            continue
        metrics_note = (
            "metrics pending (bot fills after merge)"
            if entry.id in state.missing_metrics
            else "metrics present"
        )
        summaries.append(
            {
                "path": path,
                "status": "✅ valid",
                "message": (
                    f"{entry.source_type}/{entry.kind} · {len(entry.tags)} tags · {metrics_note}"
                ),
            }
        )
    return summaries


def labels_for_changes(
    state: RepositoryState,
    changed_files: list[str],
) -> list[str]:
    """Suggest pull-request labels from changed entry files.

    Args:
        state: Loaded repository state.
        changed_files: Repository-relative changed file paths.

    Returns:
        list[str]: Sorted label names such as ``source:journal`` or ``needs:metrics``.

    Examples:
        ```python
        labels_for_changes(state, changed_files)
        ```
    """
    entries_by_stem = {entry.id: entry for entry in state.entries}
    labels: set[str] = set()
    changed_entry_ids: set[str] = set()
    for path in changed_files:
        if not ENTRY_PATH_PATTERN.match(path):
            if path == "data/taxonomy.yml":
                labels.add("area:taxonomy")
            elif path.startswith("docs/") or path.endswith(".md"):
                labels.add("area:docs")
            elif path.startswith("src/") or path.startswith("tests/"):
                labels.add("area:code")
            elif path.startswith(".github/"):
                labels.add("area:automation")
            continue
        stem = Path(path).stem
        entry = entries_by_stem.get(stem)
        if entry is not None:
            labels.add(f"source:{entry.source_type}")
            labels.add(f"kind:{entry.kind}")
            changed_entry_ids.add(entry.id)
        else:
            match = ENTRY_PATH_PATTERN.match(path)
            if match:
                labels.add(f"source:{match.group(1)}")
        labels.add("needs:review")
    if changed_entry_ids & set(state.missing_metrics):
        labels.add("needs:metrics")
    return sorted(labels)


def validate_repository(
    root: Path | str,
    *,
    check_urls: bool = False,
    timeout: float = URL_TIMEOUT_SECONDS,
    max_workers: int = URL_MAX_WORKERS,
    changed_files: list[str] | None = None,
    base_ref: str | None = None,
    today: date | None = None,
    strict_heat: bool = True,
) -> ValidationReport:
    """Validate the repository and optionally check URLs and changed entries.

    Args:
        root: Repository root directory.
        check_urls: Whether to issue HTTP requests for every entry URL.
            ``True`` adds unreachable-link warnings; ``False`` skips network checks.
            Defaults to ``False``.
        timeout: Per-request URL timeout in seconds.
        max_workers: Maximum concurrent URL checks; must be at least 1.
        changed_files: Explicit changed file list; ``None`` detects changes from git.
        base_ref: Base git ref for change detection when ``changed_files`` is ``None``.
        today: Reference date for future-date checks; defaults to UTC today.
        strict_heat: Whether stored heat must match recomputation.
            ``True`` rejects stale snapshots; ``False`` accepts them. Defaults to ``True``.

    Returns:
        ValidationReport: Errors, warnings, changed-entry summaries, and labels.

    Examples:
        ```python
        report = validate_repository(".")
        report.errors
        ```
    """
    try:
        state = load_repository(root, today=today, strict_heat=strict_heat)
    except ValidationError as exc:
        return ValidationReport(errors=list(exc.errors), base_ref=base_ref)

    report = ValidationReport(
        errors=list(state.errors),
        warnings=list(state.warnings),
        checked_entries=len(state.entries),
        missing_metrics=list(state.missing_metrics),
        base_ref=base_ref,
    )
    files = changed_files if changed_files is not None else detect_changed_files(root, base_ref)
    report.changed = collect_changed_summaries(state, files)
    report.labels = labels_for_changes(state, files)
    if check_urls:
        report.warnings.extend(check_entry_urls(state.entries, timeout=timeout, max_workers=max_workers))
    return report


def report_to_dict(report: ValidationReport) -> dict[str, Any]:
    """Convert a validation report to a JSON-serializable mapping.

    Args:
        report: Validation report.

    Returns:
        dict[str, Any]: Serializable report fields.

    Examples:
        ```python
        report_to_dict(validate_repository("."))
        ```
    """
    return {
        "ok": not report.errors,
        "errors": report.errors,
        "warnings": report.warnings,
        "checked_entries": report.checked_entries,
        "changed": report.changed,
        "labels": report.labels,
        "missing_metrics": report.missing_metrics,
        "base_ref": report.base_ref,
    }
