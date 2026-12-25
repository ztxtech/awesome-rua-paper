"""Offline tests for arXiv discovery parsing, selection, and persistence."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from rua_awesome import build
from rua_awesome.cli import main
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
from rua_awesome.heat import compute_heat
from rua_awesome.metrics import MetricsFile, MetricsRecord, load_metrics, save_metrics
from rua_awesome.models import Entry, ValidationError, slugify, validate_entry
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


def _atom_feed(*entries: str) -> str:
    """Wrap one or more Atom entry elements in an arXiv feed.

    Args:
        *entries: Complete ``<entry>`` XML fragments.

    Returns:
        str: Atom XML response containing the supplied entries.

    Examples:
        ```python
        xml_text = _atom_feed("<entry>...</entry>")
        ```
    """
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
{"".join(entries)}
</feed>"""


def _discovery_entry_xml(title: str, arxiv_id: str) -> str:
    """Build one recent, relevant arXiv entry with a unique title and id.

    Args:
        title: Paper title used to derive the curated entry id.
        arxiv_id: Base arXiv identifier without a version suffix.

    Returns:
        str: Atom ``<entry>`` fragment accepted by the discovery parser.

    Examples:
        ```python
        entry_xml = _discovery_entry_xml("Robot-Use Agents", "2612.51001")
        ```
    """
    published = f"{_recent_date().isoformat()}T10:00:00Z"
    return f"""
  <entry>
    <id>http://arxiv.org/abs/{arxiv_id}v1</id>
    <title>{title}</title>
    <summary>We present a robot-use agent harness with full-duplex scheduling and generated code that coordinates streaming interaction.</summary>
    <published>{published}</published>
    <updated>{published}</updated>
    <author><name>Test Author</name></author>
    <category term="cs.RO"/>
  </entry>"""


def _metrics_record(citations: int = 0) -> MetricsRecord:
    """Build a strictly valid metrics record for a known citation count.

    Args:
        citations: Stored citation count. Defaults to ``0``.

    Returns:
        MetricsRecord: Record with matching heat and non-empty snapshot dates.

    Examples:
        ```python
        record = _metrics_record(12)
        ```
    """
    heat = compute_heat(citations, [])
    return MetricsRecord(
        citations=citations,
        citation_source="manual" if citations else "none",
        citation_updated_at="2026-01-01",
        heat_score=heat["score"],
        heat_level=heat["level"],
        heat_updated_at="2026-01-01",
        updated_at="2026-01-01",
    )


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


def test_make_tldr_numbered_decimal_summary_passes_validation() -> None:
    """Generated TLDRs retain numbered references and decimals as one sentence.

    Returns:
        None: Asserts that ``make_tldr`` output passes the shared entry validator.

    Examples:
        ```python
        test_make_tldr_numbered_decimal_summary_passes_validation()
        ```
    """
    abstract = (
        "We propose RoboX, which reports No. 1, No. 2, No. 3, and No. 4 with "
        "73.6% accuracy and 85.3% recall in one benchmark evaluation."
    )

    tldr = make_tldr(abstract, title="RoboX")
    entry = Entry(
        id="robox-numbered-results",
        source_type="journal",
        kind="paper",
        title="RoboX for Robot-Use Agents",
        authors=("Ada Lovelace",),
        date=_recent_date().isoformat(),
        venue="arXiv",
        venue_type="preprint",
        url="https://arxiv.org/abs/2612.54321",
        tldr=tldr,
        tags=("topic/robot-use-agents", "artifact/paper", "platform/arxiv"),
    )

    assert tldr.startswith("Proposes RoboX")
    assert "No. 1, No. 2, No. 3, and No. 4" in tldr
    assert "73.6%" in tldr and "85.3%" in tldr
    assert validate_entry(
        entry.to_dict(),
        today=_recent_date() + timedelta(days=1),
    ) == []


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


def test_discover_writes_numbered_decimal_tldr_that_passes_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A discovered entry with numbered results is valid after being written.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Asserts that ``make_tldr`` output survives discovery persistence and
            the final entry validator.

    Examples:
        ```python
        test_discover_writes_numbered_decimal_tldr_that_passes_validation(
            tmp_path, monkeypatch
        )
        ```
    """
    paths = _write_taxonomy(tmp_path)
    taxonomy = load_taxonomy(paths.taxonomy_path)
    published = f"{_recent_date().isoformat()}T10:00:00Z"
    xml_text = f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2612.54321v1</id>
    <title>RoboX for Robot-Use Agents</title>
    <summary>We propose RoboX, which reports No. 1, No. 2, No. 3, and No. 4 with 73.6% to 85.3% accuracy and 78.9% to 96.7% recall.</summary>
    <published>{published}</published>
    <updated>{published}</updated>
    <author><name>Ada Lovelace</name></author>
    <category term="cs.RO"/>
  </entry>
</feed>"""
    monkeypatch.setattr(
        discover_module,
        "fetch_arxiv_query",
        lambda query, **kwargs: xml_text,
    )

    result = discover(tmp_path, days=14, limit=5, dry_run=False)

    assert len(result["created"]) == 1
    entry_path = paths.entries_dir / "journal" / f"{result['created'][0]}.yml"
    raw = yaml.safe_load(entry_path.read_text(encoding="utf-8"))
    assert raw["tldr"] == (
        "Proposes RoboX, which reports No. 1, No. 2, No. 3, and No. 4 with "
        "73.6% to 85.3% accuracy and 78.9% to 96.7% recall."
    )
    assert (
        validate_entry(
            raw,
            tag_ids=taxonomy.tag_ids,
            today=_recent_date() + timedelta(days=1),
        )
        == []
    )


def test_concurrent_discovers_preserve_both_entries_and_metrics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Discoveries that share one metrics snapshot both retain their records.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Asserts both entry files and newly created metric records survive.

    Examples:
        ```python
        test_concurrent_discovers_preserve_both_entries_and_metrics(tmp_path, monkeypatch)
        ```
    """
    paths = _write_taxonomy(tmp_path)
    alpha_title = "Robot-Use Agents Alpha Scheduler"
    beta_title = "Robot-Use Agents Beta Scheduler"
    responses = threading.local()
    load_calls = threading.local()
    snapshot_barrier = threading.Barrier(2)
    real_load = discover_module.metrics.load_metrics

    def synchronized_load(
        path: Path | str, *, strict_heat: bool = True
    ) -> MetricsFile:
        """Pause both discoveries after they capture the same initial snapshot.

        Args:
            path: Metrics path passed by discovery.
            strict_heat: ``True`` validates stored heat against recomputation;
                ``False`` accepts the stored snapshot. Defaults to ``True``.

        Returns:
            MetricsFile: The normally loaded metrics snapshot.

        Examples:
            ```python
            snapshot = synchronized_load(paths.metrics_path, strict_heat=False)
            ```
        """
        loaded = real_load(path, strict_heat=strict_heat)
        calls = getattr(load_calls, "count", 0)
        load_calls.count = calls + 1
        if calls == 0:
            snapshot_barrier.wait(timeout=10)
        return loaded

    def fetch(query: str, *, session: Any = None) -> str:
        """Return the feed assigned to the current worker thread.

        Args:
            query: arXiv query string; unused by the deterministic stub.
            session: Unused injected HTTP session.

        Returns:
            str: Atom feed containing this worker's unique paper.

        Examples:
            ```python
            xml_text = fetch("all:robot", session=None)
            ```
        """
        return str(responses.xml)

    def run_discovery(xml_text: str) -> dict[str, Any]:
        """Run discovery with one worker-specific arXiv response.

        Args:
            xml_text: Atom feed returned to this worker.

        Returns:
            dict[str, Any]: Discovery summary.

        Examples:
            ```python
            result = run_discovery(feed_xml)
            ```
        """
        responses.xml = xml_text
        return discover(tmp_path, days=14, limit=1, dry_run=False)

    monkeypatch.setattr(discover_module.metrics, "load_metrics", synchronized_load)
    monkeypatch.setattr(discover_module, "fetch_arxiv_query", fetch)

    feeds = [
        _atom_feed(_discovery_entry_xml(alpha_title, "2612.51001")),
        _atom_feed(_discovery_entry_xml(beta_title, "2612.51002")),
    ]
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(run_discovery, feed) for feed in feeds]
        summaries = [future.result(timeout=15) for future in futures]

    expected_ids = {slugify(alpha_title), slugify(beta_title)}
    assert {summary["created"][0] for summary in summaries} == expected_ids
    for entry_id in expected_ids:
        assert (paths.entries_dir / "journal" / f"{entry_id}.yml").exists()
    loaded = load_metrics(paths.metrics_path, strict_heat=True)
    assert expected_ids.issubset(loaded.entries)
    for entry_id in expected_ids:
        record = loaded.entries[entry_id]
        assert record.citations == 0
        assert record.signals == []
        assert record.heat_level == "cold"


def test_discover_preserves_non_target_metrics_change_after_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A non-target whole-file edit made after discovery loaded survives its commit.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Asserts the external record and discovered default both remain.

    Examples:
        ```python
        test_discover_preserves_non_target_metrics_change_after_snapshot(
            tmp_path, monkeypatch
        )
        ```
    """
    paths = _write_taxonomy(tmp_path)
    title = "Robot-Use Agents External Edit"
    baseline_loaded = threading.Event()
    continue_commit = threading.Event()
    call_state = {"count": 0}
    real_load = discover_module.metrics.load_metrics

    def paused_load(path: Path | str, *, strict_heat: bool = True) -> MetricsFile:
        """Pause discovery after its first load so another writer can commit.

        Args:
            path: Metrics path passed by discovery.
            strict_heat: ``True`` validates stored heat against recomputation;
                ``False`` accepts the stored snapshot. Defaults to ``True``.

        Returns:
            MetricsFile: Snapshot captured before the external write.

        Examples:
            ```python
            snapshot = paused_load(paths.metrics_path, strict_heat=False)
            ```
        """
        loaded = real_load(path, strict_heat=strict_heat)
        call_state["count"] += 1
        if call_state["count"] == 1:
            baseline_loaded.set()
            assert continue_commit.wait(timeout=10)
        return loaded

    def fetch(query: str, *, session: Any = None) -> str:
        """Return one relevant paper without network access.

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
        return _atom_feed(_discovery_entry_xml(title, "2612.51003"))

    monkeypatch.setattr(discover_module.metrics, "load_metrics", paused_load)
    monkeypatch.setattr(discover_module, "fetch_arxiv_query", fetch)

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(discover, tmp_path, days=14, limit=1)
        try:
            assert baseline_loaded.wait(timeout=10)
            current = real_load(paths.metrics_path, strict_heat=False)
            current.entries["external-record"] = _metrics_record(303)
            current.generated_at = "2026-02-01T00:00:00Z"
            save_metrics(paths.metrics_path, current)
        finally:
            continue_commit.set()
        summary = future.result(timeout=15)

    entry_id = summary["created"][0]
    loaded = load_metrics(paths.metrics_path, strict_heat=True)
    assert loaded.entries["external-record"].citations == 303
    assert loaded.entries[entry_id].citations == 0


def test_discover_conflicts_when_target_metrics_change_after_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A concurrent target record rejects discovery without writing its entry.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Asserts the conflict error and preservation of external metrics.

    Examples:
        ```python
        test_discover_conflicts_when_target_metrics_change_after_snapshot(
            tmp_path, monkeypatch
        )
        ```
    """
    paths = _write_taxonomy(tmp_path)
    title = "Robot-Use Agents Target Conflict"
    target_id = slugify(title)
    baseline_loaded = threading.Event()
    continue_commit = threading.Event()
    call_state = {"count": 0}
    real_load = discover_module.metrics.load_metrics

    def paused_load(path: Path | str, *, strict_heat: bool = True) -> MetricsFile:
        """Pause discovery after its first snapshot is captured.

        Args:
            path: Metrics path passed by discovery.
            strict_heat: ``True`` validates stored heat against recomputation;
                ``False`` accepts the stored snapshot. Defaults to ``True``.

        Returns:
            MetricsFile: Snapshot captured before the conflicting update.

        Examples:
            ```python
            snapshot = paused_load(paths.metrics_path, strict_heat=False)
            ```
        """
        loaded = real_load(path, strict_heat=strict_heat)
        call_state["count"] += 1
        if call_state["count"] == 1:
            baseline_loaded.set()
            assert continue_commit.wait(timeout=10)
        return loaded

    def fetch(query: str, *, session: Any = None) -> str:
        """Return the paper whose metrics another writer will update.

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
        return _atom_feed(_discovery_entry_xml(title, "2612.51004"))

    monkeypatch.setattr(discover_module.metrics, "load_metrics", paused_load)
    monkeypatch.setattr(discover_module, "fetch_arxiv_query", fetch)

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(discover, tmp_path, days=14, limit=1)
        try:
            assert baseline_loaded.wait(timeout=10)
            current = real_load(paths.metrics_path, strict_heat=False)
            current.entries[target_id] = _metrics_record(404)
            save_metrics(paths.metrics_path, current)
        finally:
            continue_commit.set()
        with pytest.raises(ValidationError) as exc_info:
            future.result(timeout=15)

    message = str(exc_info.value)
    assert "Discover conflict" in message
    assert target_id in message
    assert not (paths.entries_dir / "journal" / f"{target_id}.yml").exists()
    loaded = load_metrics(paths.metrics_path, strict_heat=True)
    assert loaded.entries[target_id].citations == 404


def test_discover_rolls_back_entries_when_metrics_save_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A late commit failure removes every new entry and leaves metrics untouched.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Asserts no partial YAML or metrics snapshot remains.

    Examples:
        ```python
        test_discover_rolls_back_entries_when_metrics_save_fails(tmp_path, monkeypatch)
        ```
    """
    paths = _write_taxonomy(tmp_path)
    original_metrics = MetricsFile(
        schema_version=1,
        generated_at="2026-01-01T00:00:00Z",
        entries={"existing-record": _metrics_record(17)},
    )
    save_metrics(paths.metrics_path, original_metrics)
    original_bytes = paths.metrics_path.read_bytes()
    feed = _atom_feed(
        _discovery_entry_xml("Robot-Use Agents Rollback Alpha", "2612.51005"),
        _discovery_entry_xml("Robot-Use Agents Rollback Beta", "2612.51006"),
    )

    def fetch(query: str, *, session: Any = None) -> str:
        """Return two relevant papers without network access.

        Args:
            query: arXiv query string; unused by the stub.
            session: Unused injected HTTP session.

        Returns:
            str: Two-entry Atom feed.

        Examples:
            ```python
            xml_text = fetch("all:robot", session=None)
            ```
        """
        return feed

    failure = {"called": False}

    def fail_save(path: Path | str, loaded: MetricsFile) -> None:
        """Fail only after discovery has written all entry YAML files.

        Args:
            path: Metrics path that would be replaced.
            loaded: Merged metrics snapshot that would be serialized.

        Returns:
            None: Always raises before modifying metrics.

        Examples:
            ```python
            fail_save(paths.metrics_path, loaded)
            ```
        """
        failure["called"] = True
        raise OSError("simulated metrics save failure")

    monkeypatch.setattr(discover_module, "fetch_arxiv_query", fetch)
    preview = discover(tmp_path, days=14, limit=2, dry_run=True)
    assert len(preview["created"]) == 2
    monkeypatch.setattr(discover_module.metrics, "save_metrics", fail_save)

    with pytest.raises(OSError, match="simulated metrics save failure"):
        discover(tmp_path, days=14, limit=2, dry_run=False)

    assert failure["called"]
    assert list((paths.entries_dir / "journal").glob("*.yml")) == []
    assert paths.metrics_path.read_bytes() == original_bytes
    assert list(paths.root.rglob("*.tmp")) == []


def _discovery_entry_with_summary_xml(
    title: str,
    arxiv_id: str,
    summary: str,
) -> str:
    """Build one recent arXiv entry with a custom title and abstract.

    Args:
        title: Paper title used to derive the curated entry id.
        arxiv_id: Base arXiv identifier without a version suffix.
        summary: Abstract text used for relevance and TLDR generation.

    Returns:
        str: Atom ``<entry>`` fragment accepted by the discovery parser.

    Examples:
        ```python
        entry_xml = _discovery_entry_with_summary_xml(
            "Robot-Use Agents", "2612.61001", "We present a robot-use agent."
        )
        ```
    """
    published = f"{_recent_date().isoformat()}T10:00:00Z"
    return f"""
  <entry>
    <id>http://arxiv.org/abs/{arxiv_id}v1</id>
    <title>{title}</title>
    <summary>{summary}</summary>
    <published>{published}</published>
    <updated>{published}</updated>
    <author><name>Test Author</name></author>
    <category term="cs.RO"/>
  </entry>"""


def test_select_discoveries_skips_invalid_schema_candidates(tmp_path: Path) -> None:
    """Selection rejects candidates that fail entry schema or taxonomy validation.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts invalid candidates are skipped with actionable diagnostics while
            a valid candidate remains selected.

    Examples:
        ```python
        test_select_discoveries_skips_invalid_schema_candidates(tmp_path)
        ```
    """
    paths = _write_taxonomy(tmp_path)
    taxonomy = load_taxonomy(paths.taxonomy_path)
    base = parse_arxiv_feed(_atom_xml("2026-12-15T10:00:00Z"))[0]
    papers = [
        {**base, "arxiv": "2612.61001", "title": "RUA"},
        {
            **base,
            "arxiv": "2612.61002",
            "title": "TODO Robot-Use Agents",
            "summary": (
                "We propose TODO for robot-use agents that coordinate tools and "
                "streaming interaction."
            ),
        },
        {**base, "arxiv": "2612.61003", "title": "Robot-Use Agents Valid Candidate"},
    ]
    errors: list[str] = []

    selected, skipped = select_discoveries(
        papers,
        existing_entries=[],
        taxonomy=taxonomy,
        days=14,
        limit=10,
        today=date(2026, 12, 16),
        errors=errors,
    )

    assert [entry["arxiv"] for entry in selected] == ["2612.61003"]
    assert skipped == 2
    assert len(errors) == 2
    assert any("2612.61001" in error and "title" in error for error in errors)
    assert any("2612.61002" in error and "placeholder" in error for error in errors)
    valid = selected[0]
    assert (
        validate_entry(
            valid,
            tag_ids=taxonomy.tag_ids,
            today=date(2026, 12, 16),
            expected_id=valid["id"],
            expected_source_type="journal",
        )
        == []
    )


def test_discover_skips_invalid_schema_candidates_without_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Invalid discovered candidates never leave YAML or metrics behind.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Asserts rejected candidates are reported without writes, while a later
            valid candidate is written and passes a full build.

    Examples:
        ```python
        test_discover_skips_invalid_schema_candidates_without_writing(tmp_path, monkeypatch)
        ```
    """
    paths = _write_taxonomy(tmp_path)
    invalid_feed = _atom_feed(
        _discovery_entry_with_summary_xml(
            "RUA",
            "2612.61004",
            "We present a robot-use agent harness with full-duplex scheduling and "
            "generated code.",
        ),
        _discovery_entry_with_summary_xml(
            "TODO Robot-Use Agents Draft",
            "2612.61005",
            "We propose TODO for robot-use agents that coordinate tools and "
            "streaming interaction.",
        ),
    )
    monkeypatch.setattr(
        discover_module, "fetch_arxiv_query", lambda query, **kwargs: invalid_feed
    )

    preview = discover(tmp_path, days=14, limit=5, dry_run=True)
    assert preview["created"] == []
    assert len(preview["errors"]) == 2
    assert list((paths.entries_dir / "journal").glob("*.yml")) == []
    assert not paths.metrics_path.exists()

    result = discover(tmp_path, days=14, limit=5, dry_run=False)
    assert result["created"] == []
    assert len(result["errors"]) == 2
    joined_errors = "\n".join(result["errors"])
    assert "2612.61004" in joined_errors and "title" in joined_errors
    assert "2612.61005" in joined_errors and "placeholder" in joined_errors
    assert list((paths.entries_dir / "journal").glob("*.yml")) == []
    assert not paths.metrics_path.exists()

    valid_feed = _atom_feed(
        _discovery_entry_xml("Robot-Use Agents Valid Discovery", "2612.61006")
    )
    monkeypatch.setattr(
        discover_module, "fetch_arxiv_query", lambda query, **kwargs: valid_feed
    )
    result = discover(tmp_path, days=14, limit=5, dry_run=False)

    assert len(result["created"]) == 1
    assert result["errors"] == []
    entry_id = result["created"][0]
    entry_path = paths.entries_dir / "journal" / f"{entry_id}.yml"
    taxonomy = load_taxonomy(paths.taxonomy_path)
    raw = yaml.safe_load(entry_path.read_text(encoding="utf-8"))
    assert (
        validate_entry(
            raw,
            tag_ids=taxonomy.tag_ids,
            today=datetime.now(UTC).date(),
        )
        == []
    )
    loaded_metrics = load_metrics(paths.metrics_path, strict_heat=True)
    assert set(loaded_metrics.entries) == {entry_id}
    built = build.build_all(tmp_path)
    assert built.stats["total_entries"] == 1


def test_cli_discover_reports_invalid_candidates_and_builds_valid(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The CLI reports skipped invalid candidates and builds a later valid entry.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.
        capsys: Pytest capture fixture.

    Returns:
        None: Asserts warning output, unchanged files for invalid candidates, and a
            successful build for a valid candidate.

    Examples:
        ```python
        test_cli_discover_reports_invalid_candidates_and_builds_valid(
            tmp_path, monkeypatch, capsys
        )
        ```
    """
    paths = _write_taxonomy(tmp_path)
    invalid_feed = _atom_feed(
        _discovery_entry_with_summary_xml(
            "RUA",
            "2612.61007",
            "We present a robot-use agent harness with full-duplex scheduling and "
            "generated code.",
        ),
        _discovery_entry_with_summary_xml(
            "TODO Robot-Use Agents Draft",
            "2612.61008",
            "We propose TODO for robot-use agents that coordinate tools and "
            "streaming interaction.",
        ),
    )
    monkeypatch.setattr(
        discover_module, "fetch_arxiv_query", lambda query, **kwargs: invalid_feed
    )

    assert main(["--root", str(tmp_path), "discover", "--days", "14", "--limit", "5"]) == 0
    captured = capsys.readouterr()
    assert "Discovered 0 new candidate entries." in captured.out
    assert "warning:" in captured.err
    assert "2612.61007" in captured.err and "title" in captured.err
    assert "2612.61008" in captured.err and "placeholder" in captured.err
    assert list((paths.entries_dir / "journal").glob("*.yml")) == []
    assert not paths.metrics_path.exists()

    valid_feed = _atom_feed(
        _discovery_entry_xml("Robot-Use Agents Valid CLI", "2612.61009")
    )
    monkeypatch.setattr(
        discover_module, "fetch_arxiv_query", lambda query, **kwargs: valid_feed
    )

    assert main(["--root", str(tmp_path), "discover", "--days", "14", "--limit", "5"]) == 0
    captured = capsys.readouterr()
    entry_id = "robot-use-agents-valid-cli"
    assert f"+ {entry_id}" in captured.out
    assert "Built 1 entries" in captured.out
    assert paths.db_path.exists()
    entry_path = paths.entries_dir / "journal" / f"{entry_id}.yml"
    raw = yaml.safe_load(entry_path.read_text(encoding="utf-8"))
    taxonomy = load_taxonomy(paths.taxonomy_path)
    assert (
        validate_entry(
            raw,
            tag_ids=taxonomy.tag_ids,
            today=datetime.now(UTC).date(),
        )
        == []
    )
    loaded_metrics = load_metrics(paths.metrics_path, strict_heat=True)
    assert set(loaded_metrics.entries) == {entry_id}
