"""Tests for entry schema validation and normalization helpers."""

from __future__ import annotations

from datetime import date
from typing import Any

from rua_awesome.metrics import validate_metrics_record
from rua_awesome.models import (
    Entry,
    find_duplicate_errors,
    is_valid_http_url,
    normalize_url,
    parse_entry,
    slugify,
    split_sentences,
    strip_arxiv_version,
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


def test_parse_entry_derives_arxiv_from_normalized_urls() -> None:
    """Derived arxiv ids strip URL noise and match the ARXIV_PATTERN contract.

    Returns:
        None: Asserts ordinary, versioned, query, fragment, trailing-slash, and PDF URLs.

    Examples:
        ```python
        test_parse_entry_derives_arxiv_from_normalized_urls()
        ```
    """
    cases = [
        ("https://arxiv.org/abs/2610.12345", "2610.12345"),
        ("https://arxiv.org/abs/2610.12345v1/#abstract", "2610.12345v1"),
        ("https://arxiv.org/abs/2610.12345?utm_source=feed#section", "2610.12345"),
        ("https://arxiv.org/abs/2610.12345/", "2610.12345"),
        ("https://arxiv.org/abs/2610.12345v2.pdf", "2610.12345v2"),
        ("https://arxiv.org/pdf/2610.12345v3.pdf?download=1#page=2", "2610.12345v3"),
        ("https://arxiv.org/abs/cs/0601001v2/", "cs/0601001v2"),
        ("https://arxiv.org/abs/cs%2F0601001v2", "cs/0601001v2"),
    ]
    for url, expected in cases:
        payload = make_entry(url=url)
        payload.pop("arxiv")
        entry, errors = parse_entry(payload, tag_ids=TAG_IDS, today=date(2026, 12, 16))
        assert errors == [], (url, errors)
        assert entry is not None
        assert entry.arxiv == expected, (url, entry.arxiv)

def test_parse_entry_drops_invalid_derived_arxiv_without_errors() -> None:
    """Invalid derived identifiers stay None instead of writing malformed values.

    Returns:
        None: Asserts non-arXiv and malformed URL paths derive no arxiv id.

    Examples:
        ```python
        test_parse_entry_drops_invalid_derived_arxiv_without_errors()
        ```
    """
    urls = [
        "https://example.com/abs/2610.12345",
        "https://notarxiv.org/abs/2610.12345",
        "https://arxiv.org/abs/not-an-arxiv-id",
        "https://arxiv.org/abs/2610.12345/extra",
        "https://arxiv.org/abs/2610.12345v1x",
        "https://arxiv.org/abs/",
    ]
    for url in urls:
        payload = make_entry(url=url)
        payload.pop("arxiv")
        entry, errors = parse_entry(payload, tag_ids=TAG_IDS, today=date(2026, 12, 16))
        assert errors == [], (url, errors)
        assert entry is not None
        assert entry.arxiv is None, (url, entry.arxiv)

def test_explicit_arxiv_keeps_contract_and_value() -> None:
    """Explicit arxiv ids share ARXIV_PATTERN and are preserved unchanged.

    Returns:
        None: Asserts malformed explicit ids fail while valid versioned ids pass through.

    Examples:
        ```python
        test_explicit_arxiv_keeps_contract_and_value()
        ```
    """
    errors = validate_entry(
        make_entry(arxiv="2610.12345v1/#abstract"),
        tag_ids=TAG_IDS,
        today=date(2026, 12, 16),
    )
    assert "Field 'arxiv' must be an arXiv identifier" in "\n".join(errors)

    entry, parse_errors = parse_entry(
        make_entry(url="https://arxiv.org/abs/2610.12345v1/#abstract", arxiv="2612.00001v2"),
        tag_ids=TAG_IDS,
        today=date(2026, 12, 16),
    )
    assert parse_errors == []
    assert entry is not None
    assert entry.arxiv == "2612.00001v2"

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


def test_validate_entry_accepts_single_sentence_with_decimal_points() -> None:
    """Decimal points do not count as sentence endings.

    Returns:
        None: Asserts that a single sentence with four decimal points is accepted.

    Examples:
        ```python
        test_validate_entry_accepts_single_sentence_with_decimal_points()
        ```
    """
    tldr = (
        "Proposes RoboX, which improves success from 73.6% to 85.3% "
        "and from 78.9% to 96.7%."
    )

    assert split_sentences(tldr) == [tldr]
    errors = validate_entry(
        make_entry(tldr=tldr),
        tag_ids=TAG_IDS,
        today=date(2026, 12, 16),
    )

    assert errors == []


def test_validate_entry_accepts_version_numbers_in_one_sentence() -> None:
    """Version separators and decimal points do not split a TLDR into sentences.

    Returns:
        None: Asserts that several version numbers remain within one sentence.

    Examples:
        ```python
        test_validate_entry_accepts_version_numbers_in_one_sentence()
        ```
    """
    tldr = (
        "Evaluates v1.2.3, v2.3.4, and v10.20.30 while retaining 97.6% "
        "accuracy on the benchmark."
    )

    assert split_sentences(tldr) == [tldr]
    errors = validate_entry(
        make_entry(tldr=tldr),
        tag_ids=TAG_IDS,
        today=date(2026, 12, 16),
    )

    assert errors == []


def test_validate_entry_accepts_common_abbreviations_in_one_sentence() -> None:
    """Common abbreviations do not count as sentence endings.

    Returns:
        None: Asserts that ``e.g.``, ``i.e.``, ``et al.``, ``Fig.``, and ``Eq.``
            remain inside one sentence.

    Examples:
        ```python
        test_validate_entry_accepts_common_abbreviations_in_one_sentence()
        ```
    """
    tldr = (
        "Compares Fig. 2 and Eq. (3) with U.S. baselines, e.g. GPS results, "
        "i.e. prior work, and results from Smith et al."
    )

    assert split_sentences(tldr) == [tldr]
    errors = validate_entry(
        make_entry(tldr=tldr),
        tag_ids=TAG_IDS,
        today=date(2026, 12, 16),
    )

    assert errors == []


def test_validate_entry_accepts_numbered_abbreviations_and_decimals() -> None:
    """Numbered ``No.`` abbreviations and decimal points stay in one sentence.

    Returns:
        None: Asserts that one sentence with numbered references and decimals is
            neither split nor rejected.

    Examples:
        ```python
        test_validate_entry_accepts_numbered_abbreviations_and_decimals()
        ```
    """
    tldr = (
        "Reports No. 1, No. 2, No. 3, and No. 4 with 73.6% accuracy and 85.3% "
        "recall in one benchmark evaluation."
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
        None: Asserts that four English, mixed-punctuation, or Chinese sentences
            are rejected.

    Examples:
        ```python
        test_validate_entry_rejects_four_real_sentences()
        ```
    """
    four_sentence_tldrs = (
        (
            "First sentence compares Fig. 2. Second sentence cites Eq. 3. "
            "Prior work follows Smith et al. Fourth sentence uses e.g. baselines."
        ),
        (
            "Does the agent check feedback? Yes! It retries failed actions. "
            "Does it finish with success."
        ),
        "该方法能完成任务。它还能处理新环境。系统会记录执行过程。结果支持这一结论。",
        (
            "We study deployment in the U.S. The system completes new tasks. "
            "Results stay stable across settings. The method is ready for release."
        ),
    )

    for tldr in four_sentence_tldrs:
        assert len(split_sentences(tldr)) == 4
        errors = validate_entry(
            make_entry(tldr=tldr),
            tag_ids=TAG_IDS,
            today=date(2026, 12, 16),
        )
        assert "Field 'tldr' should be a concise summary (at most three sentences)." in errors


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


def test_is_valid_http_url_rejects_malformed_ipv6_brackets() -> None:
    """Malformed IPv6 bracket URLs return False instead of raising ValueError.

    Returns:
        None: Asserts direct URL checks and entry validation reject bad URLs.

    Examples:
        ```python
        test_is_valid_http_url_rejects_malformed_ipv6_brackets()
        ```
    """
    bad_urls = (
        "http://[",
        "http://]",
        "http://[::1",
        "https://[2001:db8::1",
    )
    for url in bad_urls:
        assert is_valid_http_url(url) is False
        assert validate_entry(
            make_entry(url=url),
            tag_ids=TAG_IDS,
            today=date(2026, 12, 16),
        ) == ["Field 'url' must be an absolute http(s) URL."]
        assert validate_entry(
            make_entry(links={"code": url}),
            tag_ids=TAG_IDS,
            today=date(2026, 12, 16),
        ) == ["Link 'code' must be an absolute http(s) URL."]


def test_is_valid_http_url_accepts_http_and_ipv6_urls() -> None:
    """Valid HTTP(S) and IPv6 literal URLs remain acceptable.

    Returns:
        None: Asserts direct URL checks and entry validation accept valid URLs.

    Examples:
        ```python
        test_is_valid_http_url_accepts_http_and_ipv6_urls()
        ```
    """
    good_urls = (
        "http://example.com",
        "https://example.com/path?query=1#section",
        "http://[::1]/status",
        "https://[2001:db8::1]/path",
    )
    for url in good_urls:
        assert is_valid_http_url(url) is True
        assert validate_entry(
            make_entry(url=url),
            tag_ids=TAG_IDS,
            today=date(2026, 12, 16),
        ) == []


def test_validate_metrics_record_rejects_malformed_ipv6_citation_urls() -> None:
    """Malformed IPv6 bracket citation URLs fail metrics validation without raising.

    Returns:
        None: Asserts bad URLs produce a field error instead of ValueError.

    Examples:
        ```python
        test_validate_metrics_record_rejects_malformed_ipv6_citation_urls()
        ```
    """
    bad_urls = (
        "http://[",
        "http://]",
        "http://[::1",
        "https://[2001:db8::1",
    )
    for url in bad_urls:
        raw = {
            "updated_at": "2026-12-16",
            "citations": {
                "count": 0,
                "source": "none",
                "updated_at": "2026-12-16",
                "url": url,
            },
            "heat": {"score": 0, "level": "cold", "updated_at": "2026-12-16"},
            "signals": [],
        }
        record, errors = validate_metrics_record("sample-entry", raw)
        assert record is None
        assert errors == ["sample-entry: citations.url must be an http(s) URL when present."]

def test_validate_metrics_record_accepts_http_and_ipv6_citation_urls() -> None:
    """Valid HTTP(S) and IPv6 literal citation URLs remain acceptable.

    Returns:
        None: Asserts valid citation URLs are preserved with no errors.

    Examples:
        ```python
        test_validate_metrics_record_accepts_http_and_ipv6_citation_urls()
        ```
    """
    good_urls = (
        "http://example.com",
        "https://example.com/path?query=1#section",
        "http://[::1]/status",
        "https://[2001:db8::1]/path",
    )
    for url in good_urls:
        raw = {
            "updated_at": "2026-12-16",
            "citations": {
                "count": 0,
                "source": "none",
                "updated_at": "2026-12-16",
                "url": url,
            },
            "heat": {"score": 0, "level": "cold", "updated_at": "2026-12-16"},
            "signals": [],
        }
        record, errors = validate_metrics_record("sample-entry", raw)
        assert errors == []
        assert record is not None
        assert record.citation_url == url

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


def test_strip_arxiv_version_removes_only_trailing_marker() -> None:
    """Only a trailing v<digits> suffix is stripped from arXiv ids.

    Returns:
        None: Asserts new-style and legacy archive ids keep their base form.

    Examples:
        ```python
        test_strip_arxiv_version_removes_only_trailing_marker()
        ```
    """
    assert strip_arxiv_version("2610.12345v2") == "2610.12345"
    assert strip_arxiv_version("2610.12345") == "2610.12345"
    assert strip_arxiv_version("solv-int/0001001") == "solv-int/0001001"
    assert strip_arxiv_version("solv-int/0001001v3") == "solv-int/0001001"


def test_find_duplicate_errors_accepts_distinct_legacy_arxiv_ids() -> None:
    """Legacy archive ids sharing a prefix are not reported as duplicates.

    Returns:
        None: Asserts distinct solv-int identifiers pass duplicate detection.

    Examples:
        ```python
        test_find_duplicate_errors_accepts_distinct_legacy_arxiv_ids()
        ```
    """
    first = Entry(
        id="solv-paper-1",
        source_type="journal",
        kind="paper",
        title="First Legacy Archive Entry",
        authors=("A",),
        date="2000-01-01",
        venue="arXiv",
        venue_type="preprint",
        url="https://arxiv.org/abs/solv-int/0001001",
        tldr="A first legacy archive entry that ends with a period.",
        tags=("topic/robot-use-agents",),
        arxiv="solv-int/0001001",
    )
    second = Entry(
        id="solv-paper-2",
        source_type="journal",
        kind="paper",
        title="Second Legacy Archive Entry",
        authors=("B",),
        date="2000-01-02",
        venue="arXiv",
        venue_type="preprint",
        url="https://arxiv.org/abs/solv-int/0001002",
        tldr="A second legacy archive entry that ends with a period.",
        tags=("topic/robot-use-agents",),
        arxiv="solv-int/0001002",
    )
    assert find_duplicate_errors([first, second]) == []


def test_find_duplicate_errors_reports_version_only_arxiv_duplicates() -> None:
    """Ids differing only by a trailing version marker stay duplicates.

    Returns:
        None: Asserts new-style and legacy base ids collide after stripping.

    Examples:
        ```python
        test_find_duplicate_errors_reports_version_only_arxiv_duplicates()
        ```
    """
    for index, (base_id, versioned_id) in enumerate(
        (("2610.12345", "2610.12345v2"), ("solv-int/0001001", "solv-int/0001001v2"))
    ):
        first = Entry(
            id=f"first-{index}",
            source_type="journal",
            kind="paper",
            title="First Versioned Entry",
            authors=("A",),
            date="2026-12-01",
            venue="arXiv",
            venue_type="preprint",
            url="https://arxiv.org/abs/2612.00001",
            tldr="A first versioned entry that ends with a period.",
            tags=("topic/robot-use-agents",),
            arxiv=base_id,
        )
        second = Entry(
            id=f"second-{index}",
            source_type="journal",
            kind="paper",
            title="Second Versioned Entry",
            authors=("B",),
            date="2026-12-02",
            venue="arXiv",
            venue_type="preprint",
            url="https://arxiv.org/abs/2612.00002",
            tldr="A second versioned entry that ends with a period.",
            tags=("topic/robot-use-agents",),
            arxiv=versioned_id,
        )
        errors = find_duplicate_errors([first, second])
        assert f"Duplicate arXiv id {base_id}" in "\n".join(errors)


def test_validate_entry_rejects_unhashable_enum_and_tag_values() -> None:
    """Wrong mapping and list types return field errors instead of raising.

    Returns:
        None: Asserts enum, venue, and tag diagnostics identify their fields.

    Examples:
        ```python
        test_validate_entry_rejects_unhashable_enum_and_tag_values()
        ```
    """
    for field, value in (
        ("source_type", []),
        ("source_type", {}),
        ("kind", []),
        ("kind", {}),
        ("venue_type", []),
    ):
        errors = validate_entry(
            make_entry(**{field: value}),
            tag_ids=TAG_IDS,
            today=date(2026, 12, 16),
        )
        assert any(message.startswith(f"Field '{field}'") for message in errors), (
            field,
            value,
            errors,
        )

    for tags in (
        {"topic/robot-use-agents"},
        [[]],
        [{}],
        ["topic/robot-use-agents", []],
    ):
        errors = validate_entry(
            make_entry(tags=tags),
            tag_ids=TAG_IDS,
            today=date(2026, 12, 16),
        )
        assert any(message.startswith("Field 'tags'") for message in errors), (tags, errors)
