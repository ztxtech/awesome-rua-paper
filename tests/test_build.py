"""End-to-end tests for building, validating, and exporting a temporary repository."""

from __future__ import annotations

import io
import json
import math
import posixpath
import re
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

import pytest
import yaml

from rua_awesome.build import build_all, load_repository
from rua_awesome.cli import main
from rua_awesome.config import WEBSITE_URL
from rua_awesome.heat import (
    MAX_CITATION_COUNT,
    MAX_HEAT_SCORE,
    MAX_SIGNAL_VALUE,
    compute_heat,
    heat_level_for,
)
from rua_awesome.models import ValidationError
from rua_awesome.render import render_tags_doc
from rua_awesome.site import (
    GENERATED_MARKER,
    _escape_nav_label,
    _md_text,
    render_summary,
    render_tag,
    render_topics,
)
from rua_awesome.store import query_database, write_database
from rua_awesome.taxonomy import Tag, Taxonomy, load_taxonomy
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


def reject_json_constant(constant: str) -> None:
    """Reject non-standard JSON numeric constants such as ``NaN``.

    Args:
        constant: Matched constant token passed by ``json.loads``.

    Returns:
        None: Never returns; raises ``ValueError``.

    Raises:
        ValueError: Always raised to mark the text as non-standard JSON.

    Examples:
        ```python
        reject_json_constant("Infinity")
        ```
    """
    raise ValueError(f"Non-standard JSON constant: {constant}")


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
    assert b"\r\n" not in (root / "data" / "exports" / "entries.csv").read_bytes()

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
    assert WEBSITE_URL in readme
    assert "Browse the interactive website" in readme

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


def test_build_rejects_non_finite_metrics_before_exporting(tmp_path: Path) -> None:
    """Non-finite signal or heat values block builds before JSON exports exist.

    The test writes YAML ``.nan``, ``.inf``, and ``-.inf`` scalars so the parsed
    Python values are non-finite floats.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts validation errors and no generated artifacts.

    Examples:
        ```python
        test_build_rejects_non_finite_metrics_before_exporting(tmp_path)
        ```
    """
    for label, value, token in (
        ("nan", float("nan"), ".nan"),
        ("pos-inf", float("inf"), ".inf"),
        ("neg-inf", float("-inf"), "-.inf"),
    ):
        root = make_repo(tmp_path / label)
        metrics_path = root / "data" / "metrics.yml"
        data = yaml.safe_load(metrics_path.read_text(encoding="utf-8"))
        entry = data["entries"]["journal-entry"]
        entry["signals"][0]["value"] = value
        entry["heat"]["score"] = value
        write_yaml(metrics_path, data)
        assert token in metrics_path.read_text(encoding="utf-8")

        with pytest.raises(ValidationError) as excinfo:
            build_all(root, generated_at="2026-12-16T12:00:00Z", today=TODAY)
        errors = "\n".join(excinfo.value.errors)
        assert (
            "journal-entry: signals[0]: Signal 'github/stars' "
            "value must be a finite non-negative number."
        ) in errors
        assert "journal-entry: heat.score must be a finite non-negative number." in errors
        assert not (root / "data" / "exports").exists()
        assert not (root / "data" / "rua.sqlite").exists()


def test_build_export_is_strict_json(tmp_path: Path) -> None:
    """A valid build writes JSON exports that reject non-standard constants.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts exports parse when ``NaN`` and infinity tokens are rejected.

    Examples:
        ```python
        test_build_export_is_strict_json(tmp_path)
        ```
    """
    root = make_repo(tmp_path)
    build_all(root, generated_at="2026-12-16T12:00:00Z", today=TODAY)
    entries_text = (root / "data" / "exports" / "entries.json").read_text(encoding="utf-8")
    stats_text = (root / "data" / "exports" / "stats.json").read_text(encoding="utf-8")
    assert len(json.loads(entries_text, parse_constant=reject_json_constant)) == 2
    assert json.loads(stats_text, parse_constant=reject_json_constant)["total_entries"] == 2


def test_cli_validate_json_and_build_reject_unrepresentable_metrics(tmp_path: Path) -> None:
    """Oversized numeric values return JSON errors and block every build artifact.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts stable exit codes, parseable JSON, and no traceback or outputs.

    Examples:
        ```python
        test_cli_validate_json_and_build_reject_unrepresentable_metrics(tmp_path)
        ```
    """
    cases = (
        (
            "float-range",
            "journal-entry: signals[0]: Signal 'github/stars' value must be a finite "
            f"non-negative number no greater than {MAX_SIGNAL_VALUE:.17g}.",
            "journal-entry: heat.score must be a finite non-negative number "
            f"no greater than {MAX_HEAT_SCORE:.17g}.",
        ),
        (
            "sqlite-integer",
            "journal-entry: citations.count",
            f"no greater than {MAX_CITATION_COUNT}",
        ),
    )
    for label, first_expected, second_expected in cases:
        root = make_repo(tmp_path / label)
        metrics_path = root / "data" / "metrics.yml"
        payload = yaml.safe_load(metrics_path.read_text(encoding="utf-8"))
        entry = payload["entries"]["journal-entry"]
        if label == "float-range":
            entry["signals"][0]["value"] = 10**400
            entry["heat"]["score"] = 10**400
        else:
            citation_count = MAX_CITATION_COUNT + 1
            score = round(2.0 * math.log10(1 + citation_count), 1)
            entry["signals"] = []
            entry["citations"]["count"] = citation_count
            entry["heat"]["score"] = score
            entry["heat"]["level"] = heat_level_for(score)
        write_yaml(metrics_path, payload)

        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            validate_code = main(["--root", str(root), "validate", "--json"])
        assert validate_code == 1, label
        assert stderr.getvalue() == "", (label, stderr.getvalue())
        report = json.loads(stdout.getvalue())
        assert report["ok"] is False, label
        assert any(first_expected in message for message in report["errors"]), (
            label,
            report["errors"],
        )
        assert any(second_expected in message for message in report["errors"]), (
            label,
            report["errors"],
        )

        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            build_code = main(["--root", str(root), "build"])
        assert build_code == 1, label
        assert first_expected in stderr.getvalue(), (label, stderr.getvalue())
        assert second_expected in stderr.getvalue(), (label, stderr.getvalue())
        assert "Traceback (most recent call last)" not in stderr.getvalue(), label
        assert not (root / "data" / "rua.sqlite").exists(), label
        assert not (root / "data" / "exports").exists(), label
        assert not (root / "README.md").exists(), label
        assert not (root / "docs").exists(), label


def test_cli_validate_json_handles_numbered_decimal_and_four_sentence_tldrs(
    tmp_path: Path,
) -> None:
    """The validate command accepts numbered decimal results but rejects four sentences.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts JSON report success and failure paths use the shared sentence
            boundary logic.

    Examples:
        ```python
        test_cli_validate_json_handles_numbered_decimal_and_four_sentence_tldrs(tmp_path)
        ```
    """
    root = make_repo(tmp_path)
    entry_path = root / "data" / "entries" / "journal" / "journal-entry.yml"
    payload = yaml.safe_load(entry_path.read_text(encoding="utf-8"))
    payload["tldr"] = (
        "Proposes RoboX, which reports No. 1, No. 2, No. 3, and No. 4 with "
        "73.6% to 85.3% accuracy and 78.9% to 96.7% recall."
    )
    write_yaml(entry_path, payload)

    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        validate_code = main(["--root", str(root), "validate", "--json"])
    assert validate_code == 0
    assert stderr.getvalue() == ""
    assert json.loads(stdout.getvalue())["ok"] is True

    payload["tldr"] = (
        "First sentence has enough detail. Second sentence has enough detail. "
        "Third sentence has enough detail. Fourth sentence has enough detail."
    )
    write_yaml(entry_path, payload)

    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        validate_code = main(["--root", str(root), "validate", "--json"])
    assert validate_code == 1
    assert stderr.getvalue() == ""
    report = json.loads(stdout.getvalue())
    assert report["ok"] is False
    assert any("at most three sentences" in error for error in report["errors"])


def test_write_database_rejects_unrepresentable_metrics_before_creation(
    tmp_path: Path,
) -> None:
    """Direct store calls reject unsafe metrics before creating a temporary DB.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts ``ValueError`` and no database or temporary sibling remains.

    Examples:
        ```python
        test_write_database_rejects_unrepresentable_metrics_before_creation(tmp_path)
        ```
    """
    for label in ("citation-count", "heat-score", "signal-value"):
        root = make_repo(tmp_path / label)
        state = load_repository(root, today=TODAY)
        record = state.records["journal-entry"]
        if label == "citation-count":
            record.citations = MAX_CITATION_COUNT + 1
            expected = "journal-entry: citations.count"
        elif label == "heat-score":
            record.heat_score = 10**400
            expected = "journal-entry: heat.score"
        else:
            record.signals[0]["value"] = 10**400
            expected = "journal-entry: signals[0]: Signal 'github/stars' value"

        db_path = state.paths.db_path
        with pytest.raises(ValueError, match=re.escape(expected)):
            write_database(
                db_path,
                state.entries,
                state.records,
                state.taxonomy,
                generated_at="2026-12-16T12:00:00Z",
            )
        assert not db_path.exists(), label
        assert list(db_path.parent.glob(".rua.sqlite.*.tmp")) == [], label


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


def test_cli_validation_json_and_build_reject_wrong_types(tmp_path: Path) -> None:
    """Wrong YAML types produce JSON errors and block all build artifacts.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts stable exit codes, field diagnostics, and no build outputs.

    Examples:
        ```python
        test_cli_validation_json_and_build_reject_wrong_types(tmp_path)
        ```
    """
    cases = (
        (
            "entry-source-list",
            "entry",
            ("source_type",),
            [],
            "Field 'source_type'",
        ),
        (
            "entry-kind-map",
            "entry",
            ("kind",),
            {},
            "Field 'kind'",
        ),
        (
            "entry-tags-list",
            "entry",
            ("tags",),
            [[]],
            "Field 'tags'",
        ),
        (
            "metrics-level-list",
            "metrics",
            ("entries", "journal-entry", "heat", "level"),
            [],
            "heat.level",
        ),
        (
            "metrics-signal-source-map",
            "metrics",
            ("entries", "journal-entry", "signals", 0, "source"),
            {},
            "Signal 'source'",
        ),
        (
            "metrics-schema-scalar",
            "metrics",
            ("schema_version",),
            True,
            "Metrics 'schema_version'",
        ),
        (
            "taxonomy-tags-list",
            "taxonomy",
            ("dimensions", "topic", "tags"),
            [],
            "Dimension 'topic' needs a non-empty 'tags' mapping.",
        ),
        (
            "taxonomy-schema-scalar",
            "taxonomy",
            ("schema_version",),
            True,
            "Taxonomy 'schema_version'",
        ),
    )
    for label, target, path, value, expected in cases:
        root = make_repo(tmp_path / label)
        if target == "entry":
            payload_path = root / "data" / "entries" / "journal" / "journal-entry.yml"
        elif target == "metrics":
            payload_path = root / "data" / "metrics.yml"
        else:
            payload_path = root / "data" / "taxonomy.yml"
        payload = yaml.safe_load(payload_path.read_text(encoding="utf-8"))
        parent = payload
        for key in path[:-1]:
            parent = parent[key]
        parent[path[-1]] = value
        write_yaml(payload_path, payload)

        stdout = io.StringIO()
        with redirect_stdout(stdout):
            validate_code = main(["--root", str(root), "validate", "--json"])
        assert validate_code == 1, label
        report = json.loads(stdout.getvalue())
        assert report["ok"] is False, label
        assert any(expected in message for message in report["errors"]), (
            label,
            expected,
            report["errors"],
        )

        stderr = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(stderr):
            build_code = main(["--root", str(root), "build"])
        assert build_code == 1, label
        assert expected in stderr.getvalue(), (label, expected, stderr.getvalue())
        assert not (root / "data" / "rua.sqlite").exists(), label
        assert not (root / "data" / "exports").exists(), label
        assert not (root / "README.md").exists(), label
        assert not (root / "docs").exists(), label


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


def test_build_creates_linked_and_graph_ready_site_pages(tmp_path: Path) -> None:
    """The generated site links resolve and avoid Markdown suffixes for the graph.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts page content, graph-compatible links, and target existence.

    Examples:
        ```python
        test_build_creates_linked_and_graph_ready_site_pages(tmp_path)
        ```
    """
    root = make_repo(tmp_path)
    docs = root / "docs"
    docs.mkdir(exist_ok=True)
    (docs / "graph.md").write_text("# Knowledge graph\n", encoding="utf-8")
    (docs / "contributing.md").write_text("# Contribute\n", encoding="utf-8")
    blog_path = root / "data" / "entries" / "blog" / "blog-entry.yml"
    blog = yaml.safe_load(blog_path.read_text(encoding="utf-8"))
    blog["tags"].append("topic/robot-use-agents")
    write_yaml(blog_path, blog)

    build_all(root, generated_at="2026-12-16T12:00:00Z", today=TODAY)

    generated_pages = [
        docs / "index.md",
        docs / "explore.md",
        docs / "topics.md",
        docs / "data.md",
        docs / "entries" / "journal-entry.md",
        docs / "entries" / "blog-entry.md",
        docs / "sources" / "journal.md",
        docs / "sources" / "blog.md",
        docs / "tags" / "topic--robot-use-agents.md",
        docs / "tags" / "media--full-duplex.md",
    ]
    for page in generated_pages:
        assert page.exists(), page
        content = page.read_text(encoding="utf-8")
        assert content.startswith("---\n"), page
        assert GENERATED_MARKER in content[:16384], page
        assert content.count("\n---\n") == 1, page

    index = (docs / "index.md").read_text(encoding="utf-8")
    assert 'src="assets/logo.png"' in index
    assert "Robot-use research, mapped." in index
    assert "](explore)" in index
    assert '<div class="rua-card-grid" markdown>' in index
    assert 'class="rua-map"' in index and "](graph)" in index
    assert '<strong>2</strong><span>Entries</span>' in index
    assert '<strong>12</strong><span>Citations</span>' in index
    picks, remainder = index.split("## Recent additions")
    recent, cited = remainder.split("## Most cited")
    assert "entries/journal-entry" in picks and "entries/blog-entry" not in picks
    assert "entries/blog-entry" in recent and "entries/journal-entry" not in recent
    assert cited.index("entries/journal-entry") < cited.index("entries/blog-entry")

    explore = (docs / "explore.md").read_text(encoding="utf-8")
    assert '=== "Newest"' in explore
    assert '=== "Most cited"' in explore
    assert '=== "Highest heat"' in explore
    assert "## Change the lens { .rua-lens-heading }" in explore
    assert '<span class="rua-lens__meta">' in explore
    assert '<div class="rua-card-grid" markdown>' not in explore

    entry = (docs / "entries" / "journal-entry.md").read_text(encoding="utf-8")
    assert "## Related work" in entry
    assert "@article{rua_journal_entry," in entry
    assert "../../tags/topic--robot-use-agents" in entry
    assert "### [Sample Blog Entry Entry](../blog-entry)" in entry
    assert '<div class="rua-card-grid" markdown>' in entry
    assert '<p class="rua-tldr">' not in entry

    topics = (docs / "topics.md").read_text(encoding="utf-8")
    assert "Robot-use agents" in topics
    assert "../tags/topic--robot-use-agents" in topics

    summary = (docs / "SUMMARY.md").read_text(encoding="utf-8")
    assert "[Sample Journal Entry Entry](entries/journal-entry.md)" in summary
    assert "[Sample Blog Entry Entry](entries/blog-entry.md)" in summary
    assert "[Robot-use agents](tags/topic--robot-use-agents.md)" in summary

    link_pattern = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")
    html_link_pattern = re.compile(r'<a[^>]+href="([^"]+)"')
    for page in generated_pages:
        virtual_dir = (
            ""
            if page.name == "index.md"
            else page.relative_to(docs).with_suffix("").as_posix()
        )
        text = page.read_text(encoding="utf-8")
        targets = link_pattern.findall(text) + html_link_pattern.findall(text)
        for raw_target in targets:
            target = raw_target.strip("<>")
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            assert not target.endswith(".md"), (page, target)
            link_path = target.split("#", 1)[0]
            resolved = posixpath.normpath(posixpath.join(virtual_dir, link_path))
            assert (docs / f"{resolved}.md").exists(), (page, target, resolved)


def test_summary_nav_preserves_literal_pipes(tmp_path: Path) -> None:
    """Navigation labels escape markup while preserving literal pipes.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts the generated literate-navigation label.

    Examples:
        ```python
        test_summary_nav_preserves_literal_pipes(Path("/tmp/example"))
        ```
    """
    root = make_repo(tmp_path)
    entry_path = root / "data" / "entries" / "journal" / "journal-entry.yml"
    payload = yaml.safe_load(entry_path.read_text(encoding="utf-8"))
    payload["title"] = (
        'Sample | <script>alert(1)</script> "quoted" & [Draft] '
        '[click](javascript:alert(3)) { onclick="alert(4)" } Entry'
    )
    payload["tldr"] = (
        'A "quoted" <safe> [summary](javascript:alert(5)) '
        '{ onclick="alert(6)" } about a sample robot-use agent.'
    )
    payload["venue"] = (
        'Venue [page](javascript:alert(14)) { onclick="alert(15)" }'
    )
    write_yaml(entry_path, payload)
    taxonomy_path = root / "data" / "taxonomy.yml"
    taxonomy_payload = yaml.safe_load(taxonomy_path.read_text(encoding="utf-8"))
    taxonomy_payload["dimensions"]["topic"]["name"] = (
        'People "quoted" <img src=x onerror=alert(2)> & '
        '[group](javascript:alert(7)) { onclick="alert(8)" }'
    )
    tag_payload = taxonomy_payload["dimensions"]["topic"]["tags"]["robot-use-agents"]
    tag_payload["name"] = (
        'Tag "quoted" <img src=x onerror=alert(9)> & '
        "[open](javascript:alert(10)) { onclick=\"alert(11)\" }"
    )
    tag_payload["description"] = (
        "Tag [description](javascript:alert(12)) "
        '{ onclick="alert(13)" } about a sample.'
    )
    write_yaml(taxonomy_path, taxonomy_payload)
    build_all(root, generated_at="2026-12-16T12:00:00Z", today=TODAY)
    summary = (root / "docs" / "SUMMARY.md").read_text(encoding="utf-8")
    assert (
        "[Sample | &lt;script&gt;alert(1)&lt;/script&gt; &quot;quoted&quot; "
        "&amp; &#91;Draft&#93; &#91;click&#93;(javascript:alert(3)) "
        "&#123; onclick=&quot;alert(4)&quot; &#125; Entry]"
        "(entries/journal-entry.md)"
    ) in summary
    assert (
        '* People &quot;quoted&quot; &lt;img src=x onerror=alert(2)&gt; '
        "&amp; &#91;group&#93;(javascript:alert(7)) "
        "&#123; onclick=&quot;alert(8)&quot; &#125;"
    ) in summary
    assert (
        "[Tag &quot;quoted&quot; &lt;img src=x onerror=alert(9)&gt; &amp; "
        "&#91;open&#93;(javascript:alert(10)) "
        "&#123; onclick=&quot;alert(11)&quot; &#125;]"
        "(tags/topic--robot-use-agents.md)"
    ) in summary
    assert "\\|" not in summary
    entry_page = (root / "docs" / "entries" / "journal-entry.md").read_text(
        encoding="utf-8"
    )
    assert (
        '# Sample | &lt;script&gt;alert(1)&lt;/script&gt; "quoted" &amp; '
        "\\[Draft\\] \\[click\\](javascript:alert(3)) "
        '\\{ onclick="alert(4)" \\} Entry'
    ) in entry_page
    assert (
        '    A "quoted" &lt;safe&gt; '
        "\\[summary\\](javascript:alert(5)) "
        '\\{ onclick="alert(6)" \\} about a sample robot-use agent.'
    ) in entry_page
    front_matter = yaml.safe_load(entry_page.split("---", 2)[1])
    assert (
        front_matter["title"]
        == "Sample | &lt;script&gt;alert(1)&lt;/script&gt; &quot;quoted&quot; "
        "&amp; [Draft] [click](javascript:alert(3)) "
        "{ onclick=&quot;alert(4)&quot; } Entry"
    )
    assert (
        front_matter["description"]
        == "A &quot;quoted&quot; &lt;safe&gt; "
        "[summary](javascript:alert(5)) "
        "{ onclick=&quot;alert(6)&quot; } about a sample robot-use agent."
    )
    topics_page = (root / "docs" / "topics.md").read_text(encoding="utf-8")
    assert (
        '## People "quoted" &lt;img src=x onerror=alert(2)&gt; &amp; '
        "\\[group\\](javascript:alert(7)) "
        '\\{ onclick="alert(8)" \\}'
    ) in topics_page
    assert (
        '    Tag \\[description\\](javascript:alert(12)) '
        '\\{ onclick="alert(13)" \\} about a sample.'
    ) in topics_page
    explore_page = (root / "docs" / "explore.md").read_text(encoding="utf-8")
    assert (
        "Venue \\[page\\](javascript:alert(14)) "
        '\\{ onclick="alert(15)" \\} · Journal'
    ) in explore_page
    assert (
        "\\[summary\\](javascript:alert(5)) "
        '\\{ onclick="alert(6)" \\} about a sample robot-use agent.'
    ) in explore_page
    source_page = (root / "docs" / "sources" / "journal.md").read_text(
        encoding="utf-8"
    )
    assert (
        '>Tag "quoted" &lt;img src=x onerror=alert(9)&gt; &amp; '
        "\\[open\\](javascript:alert(10)) "
        '\\{ onclick="alert(11)" \\}</a>'
    ) in source_page
    tag_page = (
        root / "docs" / "tags" / "topic--robot-use-agents.md"
    ).read_text(encoding="utf-8")
    assert (
        '# Tag "quoted" &lt;img src=x onerror=alert(9)&gt; &amp; '
        "\\[open\\](javascript:alert(10)) "
        '\\{ onclick="alert(11)" \\}'
    ) in tag_page
    assert (
        "Tag \\[description\\](javascript:alert(12)) "
        '\\{ onclick="alert(13)" \\} about a sample.'
    ) in tag_page


def test_markdown_literal_text_neutralises_parser_syntax() -> None:
    """Data-derived text cannot create links, attributes, or block markers.

    Returns:
        None: Asserts inline and block-leading Markdown syntax is escaped.

    Examples:
        ```python
        test_markdown_literal_text_neutralises_parser_syntax()
        ```
    """
    raw = (
        "\\ `code` *em* _under_ [link](javascript:alert(1)) "
        '{ onclick="alert(2)" }'
    )
    assert (
        _md_text(raw)
        == "\\\\ \\`code\\` \\*em\\* \\_under\\_ "
        "\\[link\\](javascript:alert(1)) \\{ onclick=\"alert(2)\" \\}"
    )
    assert _md_text("# heading") == "\\# heading"
    assert _md_text("- list") == "\\- list"
    assert _md_text("+ list") == "\\+ list"
    assert _md_text("1. ordered") == "1\\. ordered"
    assert _md_text("1) ordered") == "1\\) ordered"
    assert (
        _escape_nav_label('Agent "A" <B> & [Draft] { .x } | RUA')
        == "Agent &quot;A&quot; &lt;B&gt; &amp; "
        "&#91;Draft&#93; &#123; .x &#125; | RUA"
    )


def test_markdown_literal_text_collapses_line_breaks() -> None:
    """Line breaks cannot start new Markdown blocks or inject headings.

    Returns:
        None: Asserts multiline text collapses into one escaped line.

    Examples:
        ```python
        test_markdown_literal_text_collapses_line_breaks()
        ```
    """
    assert _md_text("one\ntwo") == "one two"
    assert _md_text("one\n# two") == "one \\# two"
    assert _md_text("one\r\n- two") == "one \\- two"
    assert _md_text("one\n2. two") == "one 2\\. two"
    assert _md_text("\n  # two") == "   \\# two"
    assert _md_text("  # indented heading") == "  \\# indented heading"


def test_load_taxonomy_rejects_multiline_metadata(tmp_path: Path) -> None:
    """Taxonomy dimensions and tags reject line breaks in names and descriptions.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts validation errors and that builds write no artifacts.

    Examples:
        ```python
        test_load_taxonomy_rejects_multiline_metadata(Path("/tmp/example"))
        ```
    """
    root = make_repo(tmp_path)
    taxonomy_path = root / "data" / "taxonomy.yml"
    base_text = taxonomy_path.read_text(encoding="utf-8")
    cases = (
        (
            "dimension-name",
            ("dimensions", "topic", "name"),
            "Technical\ntopic",
            "Dimension 'topic' 'name' must be a single line.",
        ),
        (
            "dimension-description",
            ("dimensions", "topic", "description"),
            "Research area.\r\n# Injected heading",
            "Dimension 'topic' 'description' must be a single line.",
        ),
        (
            "dimension-name-unicode-break",
            ("dimensions", "topic", "name"),
            "Technical\u2028topic",
            "Dimension 'topic' 'name' must be a single line.",
        ),
        (
            "tag-name",
            ("dimensions", "topic", "tags", "robot-use-agents", "name"),
            "Robot\nuse",
            "Tag 'topic/robot-use-agents' 'name' must be a single line.",
        ),
        (
            "tag-description",
            ("dimensions", "topic", "tags", "robot-use-agents", "description"),
            "Line one.\u2029Line two.",
            "Tag 'topic/robot-use-agents' 'description' must be a single line.",
        ),
    )
    for label, path, value, expected in cases:
        payload = yaml.safe_load(base_text)
        parent = payload
        for key in path[:-1]:
            parent = parent[key]
        parent[path[-1]] = value
        write_yaml(taxonomy_path, payload)
        with pytest.raises(ValidationError) as excinfo:
            load_taxonomy(taxonomy_path)
        assert expected in str(excinfo.value), (label, str(excinfo.value))

    payload = yaml.safe_load(base_text)
    payload["dimensions"]["topic"]["name"] = "Technical\ntopic"
    write_yaml(taxonomy_path, payload)
    with pytest.raises(ValidationError):
        build_all(root, generated_at="2026-12-16T12:00:00Z", today=TODAY)
    assert not (root / "docs").exists()
    assert not (root / "README.md").exists()


def test_tags_doc_and_site_pages_escape_taxonomy_metadata(tmp_path: Path) -> None:
    """Taxonomy metadata cannot inject HTML, links, or headings into generated Markdown.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts Markdown, site pages, and navigation escape hostile taxonomy text.

    Examples:
        ```python
        test_tags_doc_and_site_pages_escape_taxonomy_metadata(Path("/tmp/example"))
        ```
    """
    root = make_repo(tmp_path)
    state = load_repository(root, today=TODAY)
    dimension = {
        "name": (
            "Technical <img src=x onerror=alert(1)> "
            "[guide](https://evil.example)\n# Injected heading"
        ),
        "description": (
            "# Heading <script>alert(2)</script> and "
            "[link](https://evil.example)\r\nSecond line"
        ),
    }
    tag = Tag(
        id="topic/robot-use-agents",
        dimension="topic",
        slug="robot-use-agents",
        name=(
            "Robot <b>agents</b> [tag](https://evil.example)"
            "\n## Injected tag heading"
        ),
        description=(
            "Tag [description](https://evil.example) <img src=x>"
            "\n# Injected tag description"
        ),
    )
    taxonomy = Taxonomy(
        schema_version=1,
        dimensions={"topic": dimension},
        tags={tag.id: tag},
    )

    tags_doc = render_tags_doc(
        taxonomy, state.entries, generated_at="2026-12-16T12:00:00Z"
    )
    assert [line for line in tags_doc.splitlines() if line.startswith("#")] == [
        "# Tag Reference",
        "## Technical &lt;img src=x onerror=alert(1)&gt; "
        "\\[guide\\](https://evil.example) # Injected heading (`topic/*`)",
        "## Adding a tag",
    ]
    assert "\\# Heading &lt;script&gt;alert(2)&lt;/script&gt; and " in tags_doc
    assert "Robot &lt;b&gt;agents&lt;/b&gt; \\[tag\\](https://evil.example)" in tags_doc
    assert "Tag \\[description\\](https://evil.example) &lt;img src=x&gt;" in tags_doc

    topics = render_topics(state.entries, taxonomy)
    assert [line for line in topics.splitlines() if line.startswith("#")] == [
        "# Topic atlas",
        "## Technical &lt;img src=x onerror=alert(1)&gt; "
        "\\[guide\\](https://evil.example) \\# Injected heading",
    ]
    assert "\\# Heading &lt;script&gt;alert(2)&lt;/script&gt; and " in topics
    assert (
        "-   [Robot &lt;b&gt;agents&lt;/b&gt; \\[tag\\](https://evil.example) "
        "\\## Injected tag heading]"
    ) in topics

    tag_page = render_tag(tag, state.entries, state.records, taxonomy)
    headings = [line for line in tag_page.splitlines() if line.startswith("#")]
    assert headings[:3] == [
        "# Robot &lt;b&gt;agents&lt;/b&gt; \\[tag\\](https://evil.example) "
        "\\## Injected tag heading",
        "## Entries",
        "### [Sample Journal Entry Entry](../../entries/journal-entry)",
    ]
    assert (
        '<span class="rua-pill">Technical &lt;img src=x onerror=alert(1)&gt; '
        "\\[guide\\](https://evil.example) \\# Injected heading</span>"
    ) in tag_page
    assert (
        "Tag \\[description\\](https://evil.example) &lt;img src=x&gt; "
        "\\# Injected tag description"
    ) in tag_page

    summary = render_summary(state.entries, taxonomy)
    assert "\n# Injected" not in summary
    assert (
        "    * Technical &lt;img src=x onerror=alert(1)&gt; "
        "&#91;guide&#93;(https://evil.example) # Injected heading\n"
    ) in summary
    assert (
        "[Robot &lt;b&gt;agents&lt;/b&gt; "
        "&#91;tag&#93;(https://evil.example) ## Injected tag heading]"
        "(tags/topic--robot-use-agents.md)"
    ) in summary

    for text in (tags_doc, topics, tag_page, summary):
        assert "<img" not in text
        assert "<script" not in text
        assert "<b>" not in text
        for marker in ("[guide](", "[link](", "[tag](", "[description]("):
            assert marker not in text


def test_valid_taxonomy_output_is_unchanged(tmp_path: Path) -> None:
    """Escaping preserves ordinary taxonomy text in generated Markdown.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts normal dimension and tag metadata render literally.

    Examples:
        ```python
        test_valid_taxonomy_output_is_unchanged(Path("/tmp/example"))
        ```
    """
    root = make_repo(tmp_path)
    build_all(root, generated_at="2026-12-16T12:00:00Z", today=TODAY)
    tags_doc = (root / "docs" / "TAGS.md").read_text(encoding="utf-8")
    assert "## Technical topic (`topic/*`)\n" in tags_doc
    assert "\nResearch area, problem setting, or subfield.\n" in tags_doc
    assert (
        "| `topic/robot-use-agents` | Robot-use agents | "
        "Foundation-model agents that operate robots through tools, code, or learned skills."
        in tags_doc
    )
    dimension_line = next(
        line for line in tags_doc.splitlines() if line.startswith("## Technical topic")
    )
    assert "\\" not in dimension_line
    topics = (root / "docs" / "topics.md").read_text(encoding="utf-8")
    assert "## Technical topic\n" in topics
    assert "\nResearch area, problem setting, or subfield.\n" in topics
    tag_page = (
        root / "docs" / "tags" / "topic--robot-use-agents.md"
    ).read_text(encoding="utf-8")
    assert "# Robot-use agents\n" in tag_page
    assert (
        "Foundation-model agents that operate robots through tools, code, or learned skills."
        in tag_page
    )


def test_site_sync_removes_only_stale_generated_pages(tmp_path: Path) -> None:
    """Site generation deletes obsolete marked pages and keeps manual notes.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts the generated-directory cleanup contract.

    Examples:
        ```python
        test_site_sync_removes_only_stale_generated_pages(tmp_path)
        ```
    """
    root = make_repo(tmp_path)
    entries_dir = root / "docs" / "entries"
    entries_dir.mkdir(parents=True)
    stale = entries_dir / "removed-paper.md"
    stale.write_text(
        f"---\ntitle: Removed\n---\n\n{GENERATED_MARKER}\n",
        encoding="utf-8",
    )
    manual = entries_dir / "manual-note.md"
    manual.write_text("# Keep me\n", encoding="utf-8")

    build_all(root, generated_at="2026-12-16T12:00:00Z", today=TODAY)

    assert not stale.exists()
    assert manual.read_text(encoding="utf-8") == "# Keep me\n"
    assert (entries_dir / "journal-entry.md").exists()
    assert (entries_dir / "blog-entry.md").exists()


def test_material_404_uses_a_project_template_override() -> None:
    """GitHub Pages serves the branded 404 template, not a page at ``/404/``.

    Args:
        None.

    Returns:
        None: Asserts the theme override and the stable recovery links.

    Examples:
        ```python
        test_material_404_uses_a_project_template_override()
        ```
    """
    root = Path(__file__).resolve().parents[1]
    config = (root / "mkdocs.yml").read_text(encoding="utf-8")
    template = (
        root / "docs" / "templates" / "site" / "404.html"
    ).read_text(encoding="utf-8")

    assert "  custom_dir: docs/templates/site\n" in config
    assert "  templates/\n" in config
    assert "That page is not in the atlas" in template
    assert "{{ config.site_url }}explore/" in template
    assert not (root / "docs" / "404.md").exists()


def test_resource_columns_and_benchmark_attribution(tmp_path: Path) -> None:
    """核对官网、代码、模型与评测数据在 README 和站点的呈现及归属。

    Args:
        tmp_path: pytest 为此测试创建的临时仓库目录。

    Returns:
        None: 断言列顺序、资源分组、站内直达链接和热度归属。

    Examples:
        ```python
        test_resource_columns_and_benchmark_attribution(Path("/tmp/example"))
        ```
    """
    from rua_awesome.crawlers.github import extract_github_repositories
    from rua_awesome.crawlers.huggingface import extract_huggingface_repositories

    root = make_repo(tmp_path)
    path = root / "data/entries/journal/journal-entry.yml"
    paper = yaml.safe_load(path.read_text(encoding="utf-8"))
    paper["links"] = {
        "project": "https://example.org/project",
        "code": "https://github.com/example-lab/policy",
        "dataset": "https://huggingface.co/datasets/team/training",
        "weights": "https://huggingface.co/team/weights",
        "model": "https://huggingface.co/team/weights/",
        "benchmark/LIBERO": "https://huggingface.co/datasets/other/evaluation",
        "benchmark/External": "https://github.com/other/benchmark",
    }
    write_yaml(path, paper)
    build_all(root, generated_at="2026-12-16T12:00:00Z", today=TODAY)
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "| Date | Title | Official Website | Official Repo | Resources | Venue |" in readme
    row = next(line for line in readme.splitlines() if "[Sample Journal Entry Entry]" in line)
    cells = row.strip("| ").split(" | ")
    assert len(cells) == 10
    assert cells[2:4] == [
        "[Website](https://example.org/project)",
        "[Repo](https://github.com/example-lab/policy)",
    ]
    assert "HF Dataset" in cells[4] and "HF Model" in cells[4]
    assert cells[4].count("team/weights") == 1
    assert "LIBERO" in cells[4] and "External" in cells[4]
    for name in ("index", "explore", "sources/journal", "entries/journal-entry"):
        page = (root / f"docs/{name}.md").read_text(encoding="utf-8")
        assert "Official Website" in page and "Official Repo" in page
        assert "https://huggingface.co/datasets/other/evaluation" in page
    entry = next(
        item for item in load_repository(root, today=TODAY).entries if item.id == "journal-entry"
    )
    assert extract_github_repositories(entry) == [("example-lab", "policy")]
    assert [repo for _, repo, _ in extract_huggingface_repositories(entry)] == ["team/training"]


def test_project_primary_resource_and_benchmark_validation() -> None:
    """检查项目主链接的分类，避免把普通论文网址或非法基准名当作资源。

    Returns:
        None: 验证官网与仓库的分类和基准名约束。

    Examples:
        ```python
        test_project_primary_resource_and_benchmark_validation()
        ```
    """
    from rua_awesome.models import parse_entry
    from rua_awesome.render import resource_groups

    data = base_entry("sample", "blog", "project", "project", "https://github.com/example-lab/project")
    data["links"] = {}
    entry, errors = parse_entry(data, today=TODAY)
    assert entry and not errors
    assert resource_groups(entry) == ([], [("Repo", entry.url)], [])
    data["url"] = "https://team.github.io/project/"
    entry, errors = parse_entry(data, today=TODAY)
    assert entry and not errors
    assert resource_groups(entry) == ([("Website", entry.url)], [], [])
    data["links"] = {"benchmark/bad|label": "https://example.com/bad"}
    entry, errors = parse_entry(data, today=TODAY)
    assert entry is None and any("Unknown link key" in error for error in errors)
