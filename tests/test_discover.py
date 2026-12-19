"""Offline tests for arXiv discovery parsing, selection, and persistence."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from rua_awesome import build
from rua_awesome.config import RepoPaths
from rua_awesome.crawlers import discover as discover_module
from rua_awesome.crawlers.discover import (
    arxiv_id_from_url,
    discover,
    heuristic_tags,
    make_tldr,
    parse_arxiv_feed,
    select_discoveries,
)
from rua_awesome.crawlers.http import CrawlerError
from rua_awesome.metrics import load_metrics
from rua_awesome.models import Entry, validate_entry
from rua_awesome.taxonomy import load_taxonomy


def _taxonomy_payload() -> dict[str, Any]:
    """Build a small taxonomy covering discovery heuristics.

    Returns:
        dict[str, Any]: Parseable taxonomy YAML mapping.

    Examples:
        ```python
        payload = _taxonomy_payload()
        ```
    """
    dimensions = {
        "topic": [
            "robot-use-agents",
            "agentic-robotics",
            "voice-agents",
            "human-robot-interaction",
            "agent-harness",
            "cloud-edge",
            "safety-reliability",
            "vla",
            "manipulation",
            "navigation",
            "perception",
            "multi-robot",
            "memory",
        ],
        "interface": ["generated-code", "skill-orchestration"],
        "media": [
            "full-duplex",
            "real-time",
            "streaming",
            "turn-taking",
            "omni-model",
        ],
        "system": ["scheduling", "asynchronous", "routing"],
        "artifact": ["paper", "survey", "benchmark", "dataset", "open-source"],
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


def _write_taxonomy(root: Path) -> RepoPaths:
    """Create the temporary repository layout and taxonomy.

    Args:
        root: Temporary repository root.

    Returns:
        RepoPaths: Resolved paths for the fixture.

    Examples:
        ```python
        paths = _write_taxonomy(tmp_path)
        ```
    """
    paths = RepoPaths.from_root(root)
    (paths.entries_dir / "journal").mkdir(parents=True)
    paths.data_dir.mkdir(parents=True, exist_ok=True)
    paths.taxonomy_path.write_text(
        yaml.safe_dump(_taxonomy_payload(), sort_keys=False),
        encoding="utf-8",
    )
    return paths


def _atom_xml(published: str) -> str:
    """Build a one-paper Atom response with 21 authors.

    Args:
        published: Published timestamp in ISO-8601 form.

    Returns:
        str: Atom XML response body.

    Examples:
        ```python
        xml_text = _atom_xml("2026-12-15T10:00:00Z")
        ```
    """
    authors = "".join(
        f"<author><name>Author {index}</name></author>" for index in range(1, 22)
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2612.12345v2</id>
    <title>Robot-Use Agents with Full-Duplex Scheduling</title>
    <summary>We present a robot-use agent harness with full-duplex scheduling and generated code. The approach coordinates streaming interaction and asynchronous tasks.</summary>
    <published>{published}</published>
    <updated>{published}</updated>
    {authors}
    <category term="cs.RO"/>
    <category term="cs.AI"/>
  </entry>
</feed>"""


def _recent_date() -> date:
    """Return yesterday's UTC date for stable discover lookback tests.

    Returns:
        date: Yesterday's UTC calendar date.

    Examples:
        ```python
        yesterday = _recent_date()
        ```
    """
    return datetime.now(UTC).date() - timedelta(days=1)


def _fake_arxiv_fetch(query: str, *, session: Any = None) -> str:
    """Return one relevant sample feed for every arXiv query.

    Args:
        query: arXiv search expression.
        session: Unused injected HTTP session.

    Returns:
        str: Sample Atom response with a recent publication date.

    Examples:
        ```python
        xml_text = _fake_arxiv_fetch('all:"robot-use agents"')
        ```
    """
    return _atom_xml(f"{_recent_date().isoformat()}T10:00:00Z")


def _failing_arxiv_fetch(query: str, *, session: Any = None) -> str:
    """Raise a network-like failure for every arXiv query.

    Args:
        query: arXiv search expression.
        session: Unused injected HTTP session.

    Returns:
        str: Never returns because the request fails.

    Raises:
        CrawlerError: Always raised to exercise graceful degradation.

    Examples:
        ```python
        _failing_arxiv_fetch('all:"robot-use agents"')
        ```
    """
    raise CrawlerError(f"simulated failure for {query}")


def test_parse_atom_xml() -> None:
    """Atom parsing extracts identifiers, dates, authors, and categories.

    Returns:
        None: Assertions cover normalized paper fields.

    Examples:
        ```python
        test_parse_atom_xml()
        ```
    """
    papers = parse_arxiv_feed(_atom_xml("2026-12-15T10:00:00Z"))

    assert len(papers) == 1
    paper = papers[0]
    assert paper["arxiv"] == "2612.12345"
    assert arxiv_id_from_url("http://arxiv.org/abs/cs/0601001v2") == "cs/0601001"
    assert paper["url"] == "https://arxiv.org/abs/2612.12345"
    assert paper["published"] == "2026-12-15"
    assert len(paper["authors"]) == 21
    assert paper["categories"] == ["cs.RO", "cs.AI"]


def test_dedupe_across_existing_and_candidates(tmp_path: Path) -> None:
    """Selection rejects existing and duplicate arXiv ids and titles.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Assertions cover existing, intra-batch, and title duplicates.

    Examples:
        ```python
        test_dedupe_across_existing_and_candidates(tmp_path)
        ```
    """
    paths = _write_taxonomy(tmp_path)
    taxonomy = load_taxonomy(paths.taxonomy_path)
    base = parse_arxiv_feed(_atom_xml("2026-12-15T10:00:00Z"))[0]
    existing = Entry(
        id="existing-entry",
        source_type="journal",
        kind="paper",
        title="A Different Existing Paper",
        authors=("Existing Author",),
        date="2026-12-01",
        venue="arXiv",
        venue_type="preprint",
        url="https://arxiv.org/abs/2612.99999",
        tldr="This paper studies robot-use agents for reliable manipulation.",
        tags=("topic/robot-use-agents", "artifact/paper"),
        arxiv="2612.99999",
    )
    papers = [
        {**base, "arxiv": "2612.11111"},
        {**base, "arxiv": "2612.11111"},
        {**base, "arxiv": "2612.22222"},
        {**base, "arxiv": "2612.99999", "title": "Another Unique Paper Title"},
    ]

    selected, skipped = select_discoveries(
        papers,
        existing_entries=[existing],
        taxonomy=taxonomy,
        days=14,
        limit=10,
        today=date(2026, 12, 16),
    )

    assert len(selected) == 1
    assert selected[0]["arxiv"] == "2612.11111"
    assert selected[0]["authors"][-1] == "et al."
    assert len(selected[0]["authors"]) == 21
    assert skipped == 3


def test_tldr_cleanup_and_length() -> None:
    """TLDR cleanup removes markup, collapses whitespace, and enforces limits.

    Returns:
        None: Assertions cover syntax, length, and terminal punctuation.

    Examples:
        ```python
        test_tldr_cleanup_and_length()
        ```
    """
    abstract = (
        "<b>We study</b> a \\textbf{robot-use agent} that learns $x^2$ control "
        "with &amp; streaming.\\n"
        "It coordinates tools and real-time feedback in a long experiment. "
        + "Additional detail " * 40
    )

    tldr = make_tldr(abstract, title="Robot-Use Agents")

    assert 30 <= len(tldr) <= 300
    assert tldr.endswith(".")
    assert "\n" not in tldr
    assert "\\" not in tldr
    assert "{" not in tldr and "}" not in tldr
    assert "&amp;" not in tldr


def test_tldr_prefers_contribution_sentence() -> None:
    """TLDR generation selects and rewrites the abstract's contribution sentence.

    Returns:
        None: Assertions cover the rewritten opening and preserved key term.

    Examples:
        ```python
        test_tldr_prefers_contribution_sentence()
        ```
    """
    abstract = (
        "Early failure detection for robot policies remains a key challenge. "
        "Existing monitors rely on monotonic thresholds that drift in new tasks. "
        "Motivated by this, we propose ReSET, a lightweight monitor for robot-use agents."
    )

    tldr = make_tldr(abstract, title="Smoke Before Fire")

    assert tldr.startswith("Proposes ReSET")
    assert "we propose" not in tldr.casefold()
    assert 30 <= len(tldr) <= 300
    assert tldr.endswith(".")


def test_make_tldr_decimal_summary_passes_validation() -> None:
    """Generated TLDRs with decimal results pass sentence validation.

    Returns:
        None: Asserts that ``make_tldr`` output is accepted by the entry validator.

    Examples:
        ```python
        test_make_tldr_decimal_summary_passes_validation()
        ```
    """
    abstract = (
        "We trace the cost of binary success rewards to two limitations. "
        "To address both limitations, we propose PEAR-Go, an efficient post-training method. "
        "At inference, we propose Action-aware Context Dropping to keep the context short. "
        "On LIBERO, PEAR-Go reduces training costs by over 80%, while improving "
        "success rates from 73.4% to 76.5%."
    )

    tldr = make_tldr(abstract, title="PEAR-Go: Learning to Use Robots Efficiently")
    entry = Entry(
        id="pear-go-learning-to-use-robots-efficiently",
        source_type="journal",
        kind="paper",
        title="PEAR-Go: Learning to Use Robots Efficiently",
        authors=("Ada Lovelace",),
        date=_recent_date().isoformat(),
        venue="arXiv",
        venue_type="preprint",
        url="https://arxiv.org/abs/2612.29072",
        tldr=tldr,
        tags=("topic/robot-use-agents", "artifact/paper", "platform/arxiv"),
    )

    assert len(tldr) <= 450
    assert validate_entry(entry.to_dict(), today=_recent_date() + timedelta(days=1)) == []


def test_tag_heuristics_hit_required_topics(tmp_path: Path) -> None:
    """Heuristics add material, system, interface, and topic tags within limits.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Assertions cover required tags and taxonomy membership.

    Examples:
        ```python
        test_tag_heuristics_hit_required_topics(tmp_path)
        ```
    """
    paths = _write_taxonomy(tmp_path)
    taxonomy = load_taxonomy(paths.taxonomy_path)
    paper = {
        "title": "Robot-use agent harness for full-duplex control",
        "summary": "The harness coordinates full-duplex scheduling and generated code.",
    }

    tags = heuristic_tags(paper, valid_tags=taxonomy.tag_ids)

    assert 3 <= len(tags) <= 7
    assert set(tags).issubset(taxonomy.tag_ids)
    assert {
        "artifact/paper",
        "platform/arxiv",
        "topic/robot-use-agents",
        "media/full-duplex",
        "system/scheduling",
        "interface/generated-code",
        "topic/agent-harness",
    }.issubset(tags)


def test_tag_heuristics_add_cloud_edge_and_monitoring_topics(tmp_path: Path) -> None:
    """Heuristics tag cloud-edge routing and failure-monitoring work.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Assertions cover the added topic and system tags.

    Examples:
        ```python
        test_tag_heuristics_add_cloud_edge_and_monitoring_topics(tmp_path)
        ```
    """
    paths = _write_taxonomy(tmp_path)
    taxonomy = load_taxonomy(paths.taxonomy_path)
    paper = {
        "title": "Cloud-edge robot-use agent with routing",
        "summary": "The system uses failure detection to monitor VLA policies at runtime.",
    }

    tags = heuristic_tags(paper, valid_tags=taxonomy.tag_ids)

    assert 3 <= len(tags) <= 7
    assert {"topic/cloud-edge", "system/routing", "topic/safety-reliability"}.issubset(tags)


def test_discover_returns_errors_on_network_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Network failures produce an empty result with human-readable errors.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Assertions cover graceful failure behavior.

    Examples:
        ```python
        test_discover_returns_errors_on_network_failure(tmp_path, monkeypatch)
        ```
    """
    _write_taxonomy(tmp_path)
    monkeypatch.setattr(discover_module, "fetch_arxiv_query", _failing_arxiv_fetch)

    result = discover(tmp_path, dry_run=True)

    assert result["created"] == []
    assert result["skipped"] == 0
    assert len(result["errors"]) > 0


def test_discover_dry_run_and_metrics_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dry-run writes nothing, while a real run adds entries and zeroed metrics.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Assertions cover file creation, validation, and metrics completeness.

    Examples:
        ```python
        test_discover_dry_run_and_metrics_defaults(tmp_path, monkeypatch)
        ```
    """
    paths = _write_taxonomy(tmp_path)
    monkeypatch.setattr(discover_module, "fetch_arxiv_query", _fake_arxiv_fetch)

    preview = discover(tmp_path, days=14, limit=5, dry_run=True)
    assert len(preview["created"]) == 1
    assert not paths.metrics_path.exists()
    assert not list((paths.entries_dir / "journal").glob("*.yml"))

    result = discover(tmp_path, days=14, limit=5, dry_run=False)

    entry_id = result["created"][0]
    entry_path = paths.entries_dir / "journal" / f"{entry_id}.yml"
    assert entry_path.exists()
    entries, entry_errors, _ = build.load_entries(
        paths,
        load_taxonomy(paths.taxonomy_path),
    )
    assert entry_errors == []
    assert [entry.id for entry in entries] == [entry_id]
    loaded_metrics = load_metrics(paths.metrics_path, strict_heat=True)
    record = loaded_metrics.entries[entry_id]
    assert record.citations == 0
    assert record.citation_source == "none"
    assert record.signals == []
    assert record.heat_level == "cold"
