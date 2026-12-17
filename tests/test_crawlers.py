"""Offline tests for metric parsing and refresh orchestration."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from rua_awesome.config import RepoPaths
from rua_awesome.crawlers import (
    bilibili,
    citations,
    github,
    hackernews,
    huggingface,
    reddit,
    x,
    youtube,
)
from rua_awesome.crawlers.http import CrawlerError
from rua_awesome.crawlers.metrics import refresh_metrics
from rua_awesome.heat import compute_heat
from rua_awesome.metrics import (
    MetricsFile,
    MetricsRecord,
    load_metrics,
    save_metrics,
    today_utc,
)
from rua_awesome.models import Entry


def _taxonomy_payload() -> dict[str, Any]:
    """Build a small taxonomy covering discovery and crawler tests.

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
        ],
        "interface": ["generated-code", "skill-orchestration"],
        "media": [
            "full-duplex",
            "real-time",
            "streaming",
            "turn-taking",
            "omni-model",
        ],
        "system": ["scheduling", "asynchronous"],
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


def _write_repo(root: Path, entry_ids: tuple[str, ...] = ("demo", "second")) -> RepoPaths:
    """Create a minimal repository with valid taxonomy and journal entries.

    Args:
        root: Temporary repository root.
        entry_ids: Entry ids to write under ``data/entries/journal``.

    Returns:
        RepoPaths: Resolved paths for the temporary repository.

    Examples:
        ```python
        paths = _write_repo(tmp_path, ("demo",))
        ```
    """
    paths = RepoPaths.from_root(root)
    (paths.entries_dir / "journal").mkdir(parents=True)
    paths.data_dir.mkdir(parents=True, exist_ok=True)
    paths.taxonomy_path.write_text(
        yaml.safe_dump(_taxonomy_payload(), sort_keys=False),
        encoding="utf-8",
    )
    for index, entry_id in enumerate(entry_ids):
        arxiv_id = f"2612.{10000 + index:05d}"
        raw = {
            "id": entry_id,
            "source_type": "journal",
            "kind": "paper",
            "title": f"Robot-use agents study {entry_id}",
            "authors": ["Test Author"],
            "date": "2026-01-10",
            "venue": "arXiv",
            "venue_type": "preprint",
            "url": f"https://arxiv.org/abs/{arxiv_id}",
            "tldr": "This paper studies robot-use agents for reliable manipulation.",
            "tags": [
                "topic/robot-use-agents",
                "artifact/paper",
                "platform/arxiv",
            ],
            "links": {},
            "arxiv": arxiv_id,
            "language": "en",
            "featured": False,
        }
        (paths.entries_dir / "journal" / f"{entry_id}.yml").write_text(
            yaml.safe_dump(raw, sort_keys=False),
            encoding="utf-8",
        )
    return paths


def _make_entry(
    *,
    entry_id: str = "parser-entry",
    url: str = "https://example.com/project",
    links: dict[str, str] | None = None,
    arxiv: str | None = None,
    doi: str | None = None,
    title: str = "Robot-use agents for reliable manipulation",
) -> Entry:
    """Construct an Entry directly for parser tests.

    Args:
        entry_id: Identifier assigned to the in-memory entry.
        url: Primary entry URL.
        links: Optional curated links; ``None`` uses an empty mapping.
        arxiv: Optional arXiv identifier.
        doi: Optional DOI.
        title: Entry title.

    Returns:
        Entry: In-memory entry suitable for source parser calls.

    Examples:
        ```python
        entry = _make_entry(url="https://github.com/acme/robot")
        ```
    """
    return Entry(
        id=entry_id,
        source_type="journal",
        kind="paper",
        title=title,
        authors=("Test Author",),
        date="2026-01-10",
        venue="arXiv",
        venue_type="preprint",
        url=url,
        tldr="This paper studies robot-use agents for reliable manipulation.",
        tags=("topic/robot-use-agents", "artifact/paper"),
        links=dict(links or {}),
        arxiv=arxiv,
        doi=doi,
    )


def _empty_fetch(
    entry: Entry,
    *,
    session: Any = None,
    collected_at: str | None = None,
) -> list[dict[str, Any]]:
    """Return no signals for a monkeypatched social fetcher.

    Args:
        entry: Entry passed by the metrics orchestrator.
        session: Unused injected HTTP session.
        collected_at: Unused injected ISO collection time.

    Returns:
        list[dict[str, Any]]: Always empty.

    Examples:
        ```python
        signals = _empty_fetch(entry)
        ```
    """
    return []


def _fake_manual_citation_fetch(
    entries: list[Entry],
    *,
    session: Any = None,
    updated_at: str | None = None,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Return a competing citation value for the manual-citation test.

    Args:
        entries: Entries being queried.
        session: Unused injected HTTP session.
        updated_at: Unused injected result date.

    Returns:
        tuple[dict[str, dict[str, Any]], list[str]]: One fetched count and no errors.

    Examples:
        ```python
        results, errors = _fake_manual_citation_fetch(entries)
        ```
    """
    return (
        {
            "demo": {
                "count": 99,
                "source": "semantic_scholar",
                "updated_at": today_utc(),
                "url": "https://www.semanticscholar.org/",
            }
        },
        [],
    )


def _fake_priority_citation_fetch(
    entries: list[Entry],
    *,
    session: Any = None,
    updated_at: str | None = None,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Return lower-priority and higher-priority citation replacements.

    Args:
        entries: Entries being queried.
        session: Unused injected HTTP session.
        updated_at: Unused injected result date.

    Returns:
        tuple[dict[str, dict[str, Any]], list[str]]: Citation results keyed by id.

    Examples:
        ```python
        results, errors = _fake_priority_citation_fetch(entries)
        ```
    """
    return (
        {
            "demo": {
                "count": 42,
                "source": "crossref",
                "updated_at": today_utc(),
                "url": "https://api.crossref.org/",
            },
            "second": {
                "count": 52,
                "source": "semantic_scholar",
                "updated_at": today_utc(),
                "url": "https://www.semanticscholar.org/",
            },
        },
        [],
    )


def _fake_citation_request(
    url: str,
    *,
    method: str = "GET",
    payload: Any = None,
    session: Any = None,
    headers: Any = None,
) -> Any:
    """Serve a Semantic Scholar result and a Crossref fallback result.

    Args:
        url: Request URL.
        method: HTTP method; ``GET`` and ``POST`` are handled.
        payload: JSON request body.
        session: Injected session placeholder.
        headers: Injected headers placeholder.

    Returns:
        Any: Decoded response fixture.

    Raises:
        AssertionError: If an unexpected URL is requested.

    Examples:
        ```python
        payload = _fake_citation_request("https://api.crossref.org/works/10.1/a")
        ```
    """
    if "semanticscholar.org" in url and method == "POST":
        return [
            {
                "paperId": "paper-1",
                "title": "Robot-use agents",
                "citationCount": 12,
            },
            None,
        ]
    if "api.crossref.org" in url:
        return {"message": {"is-referenced-by-count": 7, "title": ["DOI paper"]}}
    raise AssertionError(f"Unexpected request: {method} {url}")


def _fake_failed_s2_request(
    url: str,
    *,
    method: str = "GET",
    payload: Any = None,
    session: Any = None,
    headers: Any = None,
) -> Any:
    """Fail Semantic Scholar and serve a Crossref response.

    Args:
        url: Request URL.
        method: HTTP method; ``GET`` and ``POST`` are handled.
        payload: JSON request body.
        session: Injected session placeholder.
        headers: Injected headers placeholder.

    Returns:
        Any: Crossref response fixture.

    Raises:
        CrawlerError: For Semantic Scholar requests.

    Examples:
        ```python
        payload = _fake_failed_s2_request("https://api.crossref.org/works/10.1/a")
        ```
    """
    if "semanticscholar.org" in url:
        raise CrawlerError("HTTP 503 for Semantic Scholar")
    if "api.crossref.org" in url:
        return {"message": {"is-referenced-by-count": 9}}
    raise AssertionError(f"Unexpected request: {method} {url}")


def test_heat_integration_and_offline_refresh(tmp_path: Path) -> None:
    """Offline refresh preserves signals, fills missing records, and fixes heat.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Assertions cover saved metrics.

    Examples:
        ```python
        test_heat_integration_and_offline_refresh(tmp_path)
        ```
    """
    paths = _write_repo(tmp_path)
    input_signals = [
        {
            "source": "github",
            "metric": "stars",
            "value": 50,
            "url": "https://github.com/acme/robot",
            "collected_at": "2026-01-01T00:00:00Z",
        }
    ]
    record = MetricsRecord(
        citations=10,
        citation_source="semantic_scholar",
        citation_updated_at="2026-01-01",
        signals=input_signals,
        heat_score=0.0,
        heat_level="cold",
        heat_updated_at="2026-01-01",
        updated_at="2026-01-01",
    )
    save_metrics(
        paths.metrics_path,
        MetricsFile(schema_version=1, generated_at="2026-01-01T00:00:00Z", entries={"demo": record}),
    )

    summary = refresh_metrics(tmp_path, offline=True)

    assert summary["updated"] == 2
    assert summary["failed"] == 0
    assert summary["errors"] == []
    loaded = load_metrics(paths.metrics_path, strict_heat=True)
    assert loaded.generated_at.endswith("Z")
    assert loaded.entries["demo"].citations == 10
    assert loaded.entries["demo"].signals == input_signals
    assert loaded.entries["demo"].heat_score == compute_heat(10, input_signals)["score"]
    assert loaded.entries["demo"].updated_at == today_utc()
    assert loaded.entries["second"].citation_source == "none"
    assert loaded.entries["second"].signals == []


def test_manual_citations_and_non_targets_are_preserved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Manual citations stay fixed and non-target records remain unchanged.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Assertions cover selective online refresh behavior.

    Examples:
        ```python
        test_manual_citations_and_non_targets_are_preserved(tmp_path, monkeypatch)
        ```
    """
    paths = _write_repo(tmp_path)
    manual = MetricsRecord(
        citations=7,
        citation_source="manual",
        citation_updated_at="2026-01-01",
        updated_at="2026-01-01",
        heat_updated_at="2026-01-01",
    )
    other = MetricsRecord(
        citations=3,
        citation_source="semantic_scholar",
        citation_updated_at="2026-01-01",
        updated_at="2026-01-01",
        heat_updated_at="2026-01-01",
    )
    manual.heat_score = compute_heat(7, [])["score"]
    other.heat_score = compute_heat(3, [])["score"]
    save_metrics(
        paths.metrics_path,
        MetricsFile(
            schema_version=1,
            generated_at="2026-01-01T00:00:00Z",
            entries={"demo": manual, "second": other},
        ),
    )
    monkeypatch.setattr(
        citations,
        "fetch_citations",
        _fake_manual_citation_fetch,
    )
    monkeypatch.setattr(hackernews, "fetch_hackernews", _empty_fetch)

    summary = refresh_metrics(tmp_path, only=["demo", "missing"], offline=False)

    loaded = load_metrics(paths.metrics_path, strict_heat=True)
    assert loaded.entries["demo"].citations == 7
    assert loaded.entries["demo"].citation_source == "manual"
    assert loaded.entries["second"].citations == 3
    assert loaded.entries["second"].updated_at == "2026-01-01"
    assert summary["updated"] == 1
    assert summary["failed"] == 0
    assert any("missing" in error for error in summary["errors"])


def test_citation_refresh_upgrades_but_never_downgrades_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A weaker fallback keeps stored high-quality citation values.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Assertions cover both downgrade prevention and source upgrades.

    Examples:
        ```python
        test_citation_refresh_upgrades_but_never_downgrades_source(
            tmp_path, monkeypatch
        )
        ```
    """
    paths = _write_repo(tmp_path)
    semantic = MetricsRecord(
        citations=80,
        citation_source="semantic_scholar",
        citation_updated_at="2026-01-01",
        updated_at="2026-01-01",
        heat_updated_at="2026-01-01",
    )
    crossref = MetricsRecord(
        citations=20,
        citation_source="crossref",
        citation_updated_at="2026-01-01",
        updated_at="2026-01-01",
        heat_updated_at="2026-01-01",
    )
    semantic.heat_score = compute_heat(80, [])["score"]
    crossref.heat_score = compute_heat(20, [])["score"]
    save_metrics(
        paths.metrics_path,
        MetricsFile(
            schema_version=1,
            generated_at="2026-01-01T00:00:00Z",
            entries={"demo": semantic, "second": crossref},
        ),
    )
    monkeypatch.setattr(
        citations,
        "fetch_citations",
        _fake_priority_citation_fetch,
    )

    refresh_metrics(tmp_path, offline=False)

    loaded = load_metrics(paths.metrics_path, strict_heat=True)
    assert loaded.entries["demo"].citations == 80
    assert loaded.entries["demo"].citation_source == "semantic_scholar"
    assert loaded.entries["demo"].citation_updated_at == "2026-01-01"
    assert loaded.entries["second"].citations == 52
    assert loaded.entries["second"].citation_source == "semantic_scholar"
    assert loaded.entries["second"].citation_updated_at == today_utc()


def test_github_url_extraction() -> None:
    """GitHub extraction ignores issues and reserved paths and prefers code links.

    Returns:
        None: Assertions cover repository discovery order.

    Examples:
        ```python
        test_github_url_extraction()
        ```
    """
    entry = _make_entry(
        url="https://example.com/project",
        links={
            "code": "https://github.com/acme/robot/issues/1",
            "project": "https://github.com/other/project",
            "blog": "https://github.com/acme/robot",
            "news": "https://github.com/actions/checkout",
        },
    )

    assert github.extract_github_repositories(entry) == [
        ("acme", "robot"),
        ("other", "project"),
    ]


def test_hn_matching_and_parsing() -> None:
    """Hacker News search chooses the highest-point qualified match.

    Returns:
        None: Assertions cover matching and children-to-comments fallback.

    Examples:
        ```python
        test_hn_matching_and_parsing()
        ```
    """
    hits = [
        {
            "objectID": "1",
            "title": "Robot-use agents",
            "url": "https://example.com/other",
            "points": 10,
        },
        {
            "objectID": "2",
            "title": "Unrelated paper",
            "url": "https://example.com/project?utm_source=hn",
            "points": 30,
        },
        {
            "objectID": "3",
            "title": "Robot use agents in practice",
            "url": "https://other.example/item",
            "points": 40,
        },
    ]
    selected = hackernews.select_hn_story(
        hits,
        entry_url="https://example.com/project",
        entry_title="Robot-use agents",
    )

    assert selected is not None
    assert selected["objectID"] == "3"
    signals = hackernews.parse_hn_payload(
        {"points": 40, "children": [{"id": 1}, {"id": 2}]},
        item_url="https://news.ycombinator.com/item?id=3",
    )
    assert {(item["metric"], item["value"]) for item in signals} == {
        ("points", 40),
        ("comments", 2),
    }


def test_fxtwitter_mapping() -> None:
    """FxTwitter counts map to the five supported X signal metrics.

    Returns:
        None: Assertions cover fields and canonical URL.

    Examples:
        ```python
        test_fxtwitter_mapping()
        ```
    """
    signals = x.parse_fxtwitter_payload(
        {
            "tweet": {
                "likes": 10,
                "retweets": 2,
                "replies": 3,
                "bookmarks": 4,
                "views": "1,200",
            }
        },
        status_url="https://x.com/user/status/1",
    )

    assert {(item["metric"], item["value"]) for item in signals} == {
        ("likes", 10),
        ("reposts", 2),
        ("replies", 3),
        ("bookmarks", 4),
        ("views", 1200),
    }
    assert all(item["url"] == "https://x.com/user/status/1" for item in signals)


def test_youtube_html_parsing() -> None:
    """YouTube parsing handles player JSON, regex fallback, and playlist URLs.

    Returns:
        None: Assertions cover both HTML forms and playlist skipping.

    Examples:
        ```python
        test_youtube_html_parsing()
        ```
    """
    player_html = (
        '<script>var ytInitialPlayerResponse = {"videoDetails":'
        '{"viewCount":"12345"}};</script>'
    )
    assert youtube.parse_youtube_html(player_html) == 12345
    assert youtube.parse_youtube_html('var x = {"viewCount":"77"};') == 77
    playlist = _make_entry(url="https://www.youtube.com/playlist?list=PL123")
    assert youtube.extract_youtube_video_id(playlist) is None


def test_bilibili_json_parsing() -> None:
    """Bilibili statistics map to views, likes, and comments.

    Returns:
        None: Assertions cover signal pairs.

    Examples:
        ```python
        test_bilibili_json_parsing()
        ```
    """
    signals = bilibili.parse_bilibili_payload(
        {"code": 0, "data": {"stat": {"view": 100, "like": 20, "reply": 5}}},
        video_url="https://www.bilibili.com/video/BV1xx411c7mD",
    )

    assert {(item["metric"], item["value"]) for item in signals} == {
        ("views", 100),
        ("likes", 20),
        ("comments", 5),
    }


def test_huggingface_json_parsing() -> None:
    """Hugging Face response fields become likes and downloads signals.

    Returns:
        None: Assertions cover optional fields.

    Examples:
        ```python
        test_huggingface_json_parsing()
        ```
    """
    signals = huggingface.parse_huggingface_payload(
        {"likes": 4, "downloads": 20},
        repo_url="https://huggingface.co/models/acme/robot",
    )
    assert {(item["metric"], item["value"]) for item in signals} == {
        ("likes", 4),
        ("downloads", 20),
    }
    assert huggingface.parse_huggingface_payload(
        {"likes": 4}, repo_url="https://huggingface.co/models/acme/robot"
    )[0]["metric"] == "likes"


def test_reddit_json_parsing() -> None:
    """Reddit listing JSON maps score and comment count.

    Returns:
        None: Assertions cover the nested post data.

    Examples:
        ```python
        test_reddit_json_parsing()
        ```
    """
    payload = [
        {
            "data": {
                "children": [
                    {"data": {"score": 42, "num_comments": 6}},
                ]
            }
        }
    ]
    signals = reddit.parse_reddit_payload(
        payload,
        thread_url="https://www.reddit.com/comments/abc",
    )

    assert {(item["metric"], item["value"]) for item in signals} == {
        ("score", 42),
        ("comments", 6),
    }


def test_citation_batch_mapping_and_crossref_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Batch mapping uses Semantic Scholar and falls back to Crossref on no match.

    Args:
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Assertions cover both citation sources.

    Examples:
        ```python
        test_citation_batch_mapping_and_crossref_fallback(monkeypatch)
        ```
    """
    entries = [
        _make_entry(entry_id="arxiv-paper", arxiv="2612.12345v2", title="arXiv paper"),
        _make_entry(entry_id="doi-paper", doi="10.1000/example", title="DOI paper"),
    ]
    monkeypatch.setattr(citations, "request_json", _fake_citation_request)

    results, errors = citations.fetch_citations(entries, updated_at="2026-12-16")

    assert errors == []
    assert results["arxiv-paper"]["count"] == 12
    assert results["arxiv-paper"]["source"] == "semantic_scholar"
    assert results["doi-paper"]["count"] == 7
    assert results["doi-paper"]["source"] == "crossref"


def test_semantic_scholar_mapping_uses_batch_ids() -> None:
    """Semantic Scholar batch results map to their original query ids.

    Returns:
        None: Assertions cover aligned mapping and missing entries.

    Examples:
        ```python
        test_semantic_scholar_mapping_uses_batch_ids()
        ```
    """
    query_ids = ["ARXIV:2612.12345", "DOI:10.1000/missing"]
    results = citations.parse_semantic_scholar_batch(
        [{"paperId": "p1", "citationCount": 12, "title": "Paper"}, None],
        query_ids,
        updated_at="2026-12-16",
    )

    assert results["ARXIV:2612.12345"]["count"] == 12
    assert results["ARXIV:2612.12345"]["source"] == "semantic_scholar"
    assert "DOI:10.1000/missing" not in results


def test_crossref_when_semantic_scholar_batch_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed Semantic Scholar batch still yields a Crossref citation count.

    Args:
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        None: Assertions cover failure recording and fallback.

    Examples:
        ```python
        test_crossref_when_semantic_scholar_batch_fails(monkeypatch)
        ```
    """
    entry = _make_entry(doi="10.1000/example", title="DOI paper")
    monkeypatch.setattr(citations, "request_json", _fake_failed_s2_request)

    results, errors = citations.fetch_citations([entry], updated_at="2026-12-16")

    assert results["parser-entry"]["count"] == 9
    assert results["parser-entry"]["source"] == "crossref"
    assert any("Semantic Scholar" in error for error in errors)
