"""End-to-end tests for building, validating, and exporting a temporary repository."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from rua_awesome.build import build_all, load_repository
from rua_awesome.heat import compute_heat
from rua_awesome.models import ValidationError
from rua_awesome.store import query_database
from rua_awesome.validate import validate_repository

REPO_ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 16)


def write_yaml(path: Path, payload: object) -> None:
    """Write a YAML payload to a path, creating parents.

    Args:
        path: Destination file path.
        payload: JSON-serializable or YAML-serializable object.

    Returns:
        None: Writes the file.

    Examples:
        ```python
        write_yaml(Path("tmp/a.yml"), {"x": 1})
        ```
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")


def base_entry(entry_id: str, source_type: str, kind: str, venue_type: str, url: str) -> dict[str, object]:
    """Create a minimal valid entry mapping for tests.

    Args:
        entry_id: Entry slug.
        source_type: One of journal, conference, blog, social, video.
        kind: Compatible artifact kind.
        venue_type: Compatible venue type.
        url: Primary URL.

    Returns:
        dict[str, object]: Entry mapping.

    Examples:
        ```python
        base_entry("sample-entry", "journal", "paper", "preprint", "https://arxiv.org/abs/2612.00001")
        ```
    """
    tags = ["topic/robot-use-agents", "artifact/paper", "platform/arxiv"]
    if source_type in {"blog", "social", "video"}:
        tags = ["topic/voice-agents", "media/full-duplex", "artifact/article", "platform/official-blog"]
    return {
        "id": entry_id,
        "source_type": source_type,
        "kind": kind,
        "title": f"Sample {entry_id.replace('-', ' ').title()} Entry",
        "authors": ["Ada Lovelace"],
        "date": "2026-12-10",
        "venue": "arXiv" if source_type in {"journal", "conference"} else "Example Blog",
        "venue_type": venue_type,
        "url": url,
        "tldr": "Describes a sample robot-use agent that plans, acts, and checks execution feedback.",
        "tags": tags,
        "links": {"code": "https://github.com/example/sample"},
        "language": "en",
        "featured": entry_id == "journal-entry",
    }


def metrics_record(entry_id: str, citation_count: int, stars: int) -> dict[str, object]:
    """Build a valid metrics record mapping.

    Args:
        entry_id: Entry slug used only for readability.
        citation_count: Citation count.
        stars: GitHub star count.

    Returns:
        dict[str, object]: Metrics record mapping with correct heat fields.

    Examples:
        ```python
        metrics_record("journal-entry", 12, 50)
        ```
    """
    signals = [
        {
            "source": "github",
            "metric": "stars",
            "value": stars,
            "url": "https://github.com/example/sample",
            "collected_at": "2026-12-16T00:00:00Z",
        }
    ]
    heat = compute_heat(citation_count, signals)
    return {
        "updated_at": "2026-12-16",
        "citations": {
            "count": citation_count,
            "source": "semantic_scholar",
            "updated_at": "2026-12-16",
        },
        "heat": {
            "score": heat["score"],
            "level": heat["level"],
            "updated_at": "2026-12-16",
        },
        "signals": signals,
    }


def make_repo(tmp_path: Path, *, with_metrics: bool = True) -> Path:
    """Create a minimal three-entry repository in a temporary directory.

    Args:
        tmp_path: Pytest temporary directory.
        with_metrics: Whether to include metrics for the first two entries.
            ``True`` writes a complete metrics file; ``False`` omits it so the build
            synthesizes zeroed defaults. Defaults to ``True``.

    Returns:
        Path: Temporary repository root.

    Examples:
        ```python
        make_repo(Path("/tmp/example"))
        ```
    """
    root = tmp_path / "repo"
    taxonomy = (REPO_ROOT / "data" / "taxonomy.yml").read_text(encoding="utf-8")
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "taxonomy.yml").write_text(taxonomy, encoding="utf-8")
    write_yaml(
        root / "data" / "entries" / "journal" / "journal-entry.yml",
        base_entry(
            "journal-entry",
            "journal",
            "paper",
            "preprint",
            "https://arxiv.org/abs/2612.00001",
        ),
    )
    write_yaml(
        root / "data" / "entries" / "blog" / "blog-entry.yml",
        base_entry(
            "blog-entry",
            "blog",
            "blog",
            "blog",
            "https://example.com/blog/full-duplex",
        ),
    )
    if with_metrics:
        write_yaml(
            root / "data" / "metrics.yml",
            {
                "schema_version": 1,
                "generated_at": "2026-12-16T00:00:00Z",
                "entries": {
                    "journal-entry": metrics_record("journal-entry", 12, 50),
                    "blog-entry": metrics_record("blog-entry", 0, 0),
                },
            },
        )
    return root


def test_build_all_creates_sqlite_exports_readme_and_tags(tmp_path: Path) -> None:
    """A full build writes every generated artifact and queryable SQLite data.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts artifacts and database contents.

    Examples:
        ```python
        test_build_all_creates_sqlite_exports_readme_and_tags(tmp_path)
        ```
    """
    root = make_repo(tmp_path)
    result = build_all(root, generated_at="2026-12-16T12:00:00Z", today=TODAY)
    assert result.stats["total_entries"] == 2
    assert result.stats["by_source_type"]["journal"] == 1
    assert (root / "data" / "rua.sqlite").exists()
    assert (root / "README.md").exists()
    assert (root / "docs" / "TAGS.md").exists()
    assert (root / "data" / "exports" / "entries.json").exists()
    assert (root / "data" / "exports" / "entries.csv").exists()

    rows = query_database(
        root / "data" / "rua.sqlite",
        "SELECT id, citation_count, heat_score, heat_level FROM entries ORDER BY id",
    )
    assert [row["id"] for row in rows] == ["blog-entry", "journal-entry"]
    journal = next(row for row in rows if row["id"] == "journal-entry")
    assert journal["citation_count"] == 12
    assert journal["heat_level"] == compute_heat(
        12,
        [{"source": "github", "metric": "stars", "value": 50}],
    )["level"]

    fts_rows = query_database(
        root / "data" / "rua.sqlite",
        "SELECT id FROM entries_fts WHERE entries_fts MATCH ? ORDER BY id",
        ('"full-duplex"',),
    )
    assert fts_rows == [{"id": "blog-entry"}]

    exported = json.loads((root / "data" / "exports" / "entries.json").read_text(encoding="utf-8"))
    assert len(exported) == 2
    assert exported[0]["signals"][0]["metric"] == "stars"

    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "# Awesome RUA Papers" in readme
    assert "## Journal" in readme
    assert "## Conference" in readme
    assert "## Blog" in readme
    assert "## Social Media" in readme
    assert "## Video Platform" in readme
    assert "Sample Journal Entry Entry" in readme

    tags_doc = (root / "docs" / "TAGS.md").read_text(encoding="utf-8")
    assert "`media/full-duplex`" in tags_doc


def test_build_synthesizes_zero_metrics_with_warning(tmp_path: Path) -> None:
    """Entries without metrics build with zeroed defaults and a pending warning.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts default metrics and warnings.

    Examples:
        ```python
        test_build_synthesizes_zero_metrics_with_warning(tmp_path)
        ```
    """
    root = make_repo(tmp_path, with_metrics=False)
    result = build_all(root, generated_at="2026-12-16T12:00:00Z", today=TODAY)
    assert set(result.missing_metrics) == {"journal-entry", "blog-entry"}
    assert any("metrics pending" in warning for warning in result.warnings)
    row = query_database(
        root / "data" / "rua.sqlite",
        "SELECT citation_count, heat_score, heat_level FROM entries WHERE id = ?",
        ("journal-entry",),
    )[0]
    assert row == {"citation_count": 0, "heat_score": 0.0, "heat_level": "cold"}


def test_build_rejects_stale_heat_snapshot(tmp_path: Path) -> None:
    """A mismatched heat snapshot raises ValidationError.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts ValidationError is raised.

    Examples:
        ```python
        test_build_rejects_stale_heat_snapshot(tmp_path)
        ```
    """
    root = make_repo(tmp_path)
    metrics_path = root / "data" / "metrics.yml"
    data = yaml.safe_load(metrics_path.read_text(encoding="utf-8"))
    data["entries"]["journal-entry"]["heat"]["score"] = 99.9
    write_yaml(metrics_path, data)
    with pytest.raises(ValidationError) as excinfo:
        build_all(root, generated_at="2026-12-16T12:00:00Z", today=TODAY)
    assert any("heat snapshot mismatch" in message for message in excinfo.value.errors)


def test_validate_repository_reports_changed_labels_and_errors(tmp_path: Path) -> None:
    """Validation returns changed summaries, labels, and blocking errors.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts report fields.

    Examples:
        ```python
        test_validate_repository_reports_changed_labels_and_errors(tmp_path)
        ```
    """
    root = make_repo(tmp_path, with_metrics=False)
    report = validate_repository(
        root,
        changed_files=["data/entries/journal/journal-entry.yml"],
        today=TODAY,
    )
    assert report.errors == []
    assert report.checked_entries == 2
    assert report.changed[0]["status"] == "✅ valid"
    assert "source:journal" in report.labels
    assert "needs:review" in report.labels
    assert "needs:metrics" in report.labels

    invalid_path = root / "data" / "entries" / "social" / "bad.yml"
    write_yaml(
        invalid_path,
        base_entry("bad", "social", "post", "social", "not-a-url"),
    )
    bad_report = validate_repository(
        root,
        changed_files=["data/entries/social/bad.yml"],
        today=TODAY,
    )
    assert any("bad.yml" in message for message in bad_report.errors)
    assert any(item["status"] == "❌ invalid" for item in bad_report.changed)


def test_load_repository_ignores_non_yaml_files(tmp_path: Path) -> None:
    """README or .gitkeep files under entries are ignored with warnings only.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts loader warnings and no blocking errors.

    Examples:
        ```python
        test_load_repository_ignores_non_yaml_files(tmp_path)
        ```
    """
    root = make_repo(tmp_path)
    (root / "data" / "entries" / "journal" / "README.md").write_text("# notes\n", encoding="utf-8")
    state = load_repository(root, today=TODAY)
    assert state.errors == []
    assert any("Ignoring non-YAML file" in warning for warning in state.warnings)
