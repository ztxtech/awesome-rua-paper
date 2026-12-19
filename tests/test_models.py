"""Tests for entry schema validation and normalization helpers."""

from __future__ import annotations

from datetime import date
from typing import Any

from rua_awesome.models import (
    Entry,
    find_duplicate_errors,
    is_valid_http_url,
    normalize_url,
    parse_entry,
    slugify,
    split_sentences,
    validate_entry,
)

TAG_IDS = {
    "topic/robot-use-agents",
    "topic/full-duplex",
    "artifact/paper",
    "artifact/article",
    "platform/arxiv",
}


def make_entry(**overrides: Any) -> dict[str, Any]:
    """Build a valid entry mapping with optional overrides.

    Args:
        **overrides: Fields to replace or add in the base mapping.

    Returns:
        dict[str, Any]: Entry mapping ready for validation.

    Examples:
        ```python
        make_entry(source_type="blog", kind="blog", venue_type="blog")
        ```
    """
    base: dict[str, Any] = {
        "id": "sample-entry",
        "source_type": "journal",
        "kind": "paper",
        "title": "A Sample Robot-Use Agent Paper",
        "authors": ["Ada Lovelace", "Grace Hopper"],
        "date": "2026-12-01",
        "venue": "arXiv",
        "venue_type": "preprint",
        "url": "https://arxiv.org/abs/2612.00001",
        "tldr": "Presents a sample robot-use agent that composes tools and checks execution feedback.",
        "tags": ["topic/robot-use-agents", "artifact/paper", "platform/arxiv"],
        "links": {"code": "https://github.com/example/sample"},
        "arxiv": "2612.00001",
        "language": "en",
        "featured": False,
    }
    base.update(overrides)
    return base


def test_slugify_basic() -> None:
    """Titles become lowercase hyphenated ASCII slugs.

    Returns:
        None: Asserts slug output.

    Examples:
        ```python
        test_slugify_basic()
        ```
    """
    assert slugify("OpenRUA: Robot-Use Agents!") == "openrua-robot-use-agents"
    assert slugify("全双工模型 Full-Duplex") == "full-duplex"


def test_normalize_url_strips_tracking_and_slash() -> None:
    """URL normalization removes fragments, tracking params, and trailing slashes.

    Returns:
        None: Asserts normalized URL output.

    Examples:
        ```python
        test_normalize_url_strips_tracking_and_slash()
        ```
    """
    assert (
        normalize_url("https://Example.com/a/?utm_source=x&b=2&a=1#top")
        == "https://example.com/a?a=1&b=2"
    )


def test_parse_entry_accepts_valid_mapping() -> None:
    """A complete mapping parses into an Entry without errors.

    Returns:
        None: Asserts parsed fields.

    Examples:
        ```python
        test_parse_entry_accepts_valid_mapping()
        ```
    """
    entry, errors = parse_entry(
        make_entry(),
        tag_ids=TAG_IDS,
        today=date(2026, 12, 16),
        expected_id="sample-entry",
        expected_source_type="journal",
    )
    assert errors == []
    assert entry is not None
    assert entry.id == "sample-entry"
    assert entry.authors == ("Ada Lovelace", "Grace Hopper")
    assert entry.source_type == "journal"


def test_validate_entry_rejects_unknown_tag_and_bad_tldr() -> None:
    """Unknown tags, placeholders, and missing periods are reported.

    Returns:
        None: Asserts validation errors mention affected fields.

    Examples:
        ```python
        test_validate_entry_rejects_unknown_tag_and_bad_tldr()
        ```
    """
    errors = validate_entry(
        make_entry(tags=["topic/unknown"], tldr="TODO summary"),
        tag_ids=TAG_IDS,
        today=date(2026, 12, 16),
    )
    joined = "\n".join(errors)
    assert "Unknown tag 'topic/unknown'" in joined
    assert "placeholder" in joined
    assert "end with a period" in joined


def test_validate_entry_rejects_future_date_and_bad_source_venue_pair() -> None:
    """Future dates and incompatible source/venue types are rejected.

    Returns:
        None: Asserts validation errors mention date and venue_type.

    Examples:
        ```python
        test_validate_entry_rejects_future_date_and_bad_source_venue_pair()
        ```
    """
    errors = validate_entry(
        make_entry(date="2030-01-01", venue_type="conference"),
        tag_ids=TAG_IDS,
        today=date(2026, 12, 16),
    )
    joined = "\n".join(errors)
    assert "future" in joined
    assert "venue_type" in joined


def test_validate_entry_requires_platform_tag_for_social() -> None:
    """Social entries must include at least one platform tag.

    Returns:
        None: Asserts the platform tag requirement is enforced.

    Examples:
        ```python
        test_validate_entry_requires_platform_tag_for_social()
        ```
    """
    errors = validate_entry(
        make_entry(
            source_type="social",
            kind="post",
            venue_type="social",
            tags=["topic/robot-use-agents"],
        ),
        tag_ids=TAG_IDS,
        today=date(2026, 12, 16),
    )
    assert any("platform/*" in message for message in errors)


def test_validate_entry_rejects_bad_links_and_id_mismatch() -> None:
    """Unknown link keys and filename mismatches are reported.

    Returns:
        None: Asserts validation errors mention links and filename.

    Examples:
        ```python
        test_validate_entry_rejects_bad_links_and_id_mismatch()
        ```
    """
    errors = validate_entry(
        make_entry(links={"unknown": "https://example.com"}),
        tag_ids=TAG_IDS,
        today=date(2026, 12, 16),
        expected_id="other-id",
    )
    joined = "\n".join(errors)
    assert "filename stem" in joined
    assert "Unknown link key" in joined


def test_validate_entry_rejects_unsafe_url_characters() -> None:
    """URLs cannot smuggle whitespace or angle brackets into Markdown.

    Returns:
        None: Asserts unsafe URLs fail validation.

    Examples:
        ```python
        test_validate_entry_rejects_unsafe_url_characters()
        ```
    """
    for url in (
        "https://example.com/a\n<script>alert(1)</script>",
        "https://example.com/a<b>",
        'https://example.com/a"onmouseover="x',
    ):
        assert is_valid_http_url(url) is False
        errors = validate_entry(
            make_entry(url=url),
            tag_ids=TAG_IDS,
            today=date(2026, 12, 16),
        )
        assert "Field 'url' must be an absolute http(s) URL." in errors


def test_validate_entry_rejects_multiline_fields_and_bad_dois() -> None:
    """Free-form metadata is single-line and DOIs use a strict pattern.

    Returns:
        None: Asserts multiline authors, venues, TLDRs, and malformed DOIs fail.

    Examples:
        ```python
        test_validate_entry_rejects_multiline_fields_and_bad_dois()
        ```
    """
    errors = validate_entry(
        make_entry(
            authors=["Ada\n```\n<img src=x onerror=alert(1)>"],
            venue="arXiv\n```",
            tldr="Describes a sample robot-use agent.\rWith an injected line.",
            doi="10.1234/bad\n```",
        ),
        tag_ids=TAG_IDS,
        today=date(2026, 12, 16),
    )
    joined = "\n".join(errors)
    assert "Every author must be a single-line non-empty string." in joined
    assert "Field 'venue' must be a single line." in joined
    assert "Field 'tldr' must be a single line." in joined
    assert "Field 'doi' must be a valid DOI" in joined
    assert "Field 'tldr' must end with a period." not in joined

    trailing_errors = validate_entry(
        make_entry(
            id="sample-entry\n",
            arxiv="2612.00001\n",
            doi="10.1234/example\n",
            language="en\n",
        ),
        tag_ids=TAG_IDS,
        today=date(2026, 12, 16),
    )
    trailing_joined = "\n".join(trailing_errors)
    assert "Field 'id' must be a lowercase slug" in trailing_joined
    assert "Field 'arxiv' must be an arXiv identifier" in trailing_joined
    assert "Field 'doi' must be a valid DOI" in trailing_joined
    assert "Field 'language' must be a language code" in trailing_joined


def test_find_duplicate_errors() -> None:
    """Duplicate ids, URLs, and arXiv identifiers are detected.

    Returns:
        None: Asserts duplicate diagnostics are returned.

    Examples:
        ```python
        test_find_duplicate_errors()
        ```
    """
    first = Entry(
        id="first-entry",
        source_type="journal",
        kind="paper",
        title="First Entry",
        authors=("A",),
        date="2026-12-01",
        venue="arXiv",
        venue_type="preprint",
        url="https://arxiv.org/abs/2612.00001/",
        tldr="A first entry that ends with a period and is long enough.",
        tags=("topic/robot-use-agents",),
        arxiv="2612.00001",
    )
    second = Entry(
        id="first-entry",
        source_type="journal",
        kind="paper",
        title="Second Entry",
        authors=("B",),
        date="2026-12-01",
        venue="arXiv",
        venue_type="preprint",
        url="https://arxiv.org/abs/2612.00001",
        tldr="A second entry that ends with a period and is long enough.",
        tags=("topic/robot-use-agents",),
        arxiv="2612.00001v2",
    )
    errors = find_duplicate_errors([first, second])
    joined = "\n".join(errors)
    assert "Duplicate entry id" in joined
    assert "Duplicate URL" in joined
    assert "Duplicate arXiv id" in joined


def test_validate_entry_accepts_decimal_results_in_two_sentences() -> None:
    """Decimal points inside percentages do not count as sentence endings.

    Returns:
        None: Asserts that a two-sentence TLDR with four periods is accepted.

    Examples:
        ```python
        test_validate_entry_accepts_decimal_results_in_two_sentences()
        ```
    """
    tldr = (
        "Proposes Action-aware Context Dropping to keep the context short. "
        "On LIBERO, the method improves success rates from 73.4% to 76.5%."
    )

    assert len(split_sentences(tldr)) == 2
    errors = validate_entry(
        make_entry(tldr=tldr),
        tag_ids=TAG_IDS,
        today=date(2026, 12, 16),
    )
    assert errors == []


def test_validate_entry_accepts_numbered_abbreviations_and_decimals() -> None:
    """Numbered references and abbreviations stay inside one sentence.

    Returns:
        None: Asserts that ``No.``, ``Fig.``, ``Eq.``, and decimals are not split.

    Examples:
        ```python
        test_validate_entry_accepts_numbered_abbreviations_and_decimals()
        ```
    """
    tldr = (
        "Reports No. 1 and No. 2 in Fig. 2 and Eq. 3, e.g. at 73.6% accuracy "
        "and 85.3% recall on the benchmark."
    )

    assert split_sentences(tldr) == [tldr]
    errors = validate_entry(
        make_entry(tldr=tldr),
        tag_ids=TAG_IDS,
        today=date(2026, 12, 16),
    )
    assert errors == []


def test_validate_entry_rejects_four_real_sentences() -> None:
    """Real sentence boundaries still fail while abbreviations remain internal.

    Returns:
        None: Asserts that four sentences are rejected even with abbreviations.

    Examples:
        ```python
        test_validate_entry_rejects_four_real_sentences()
        ```
    """
    tldr = (
        "First sentence compares Fig. 2. Second sentence cites Eq. 3. "
        "Prior work follows Smith et al. Fourth sentence uses e.g. baselines."
    )

    assert len(split_sentences(tldr)) == 4
    errors = validate_entry(
        make_entry(tldr=tldr),
        tag_ids=TAG_IDS,
        today=date(2026, 12, 16),
    )
    assert "Field 'tldr' should be a concise summary (at most three sentences)." in errors
