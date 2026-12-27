"""Tests for Markdown table rendering."""

from __future__ import annotations

from dataclasses import replace
from html.parser import HTMLParser
from pathlib import Path

import markdown
import pytest

from rua_awesome.metrics import MetricsRecord
from rua_awesome.models import Entry, is_valid_http_url
from rua_awesome.render import entry_table, render_readme, sort_entries_for_display
from rua_awesome.site import render_source
from rua_awesome.taxonomy import load_taxonomy

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_entry_table_has_explicit_official_resource_columns() -> None:
    """Official websites, repositories, and resources use dedicated columns.

    Returns:
        None: Asserts header labels, link destinations, and unavailable markers.

    Examples:
        ```python
        test_entry_table_has_explicit_official_resource_columns()
        ```
    """
    entry = Entry(
        id="sample",
        source_type="conference",
        kind="paper",
        title="Sample Paper",
        authors=("Example Author",),
        date="2026-11-06",
        venue="ECCV 2026 Workshops",
        venue_type="workshop",
        url="https://arxiv.org/abs/2611.09847",
        tldr="A sample paper with official resources.",
        tags=("topic/computer-use-agents",),
        links={
            "project": "https://example.com/project",
            "code": "https://github.com/example/project",
            "dataset": "https://example.com/dataset",
        },
    )
    table = "\n".join(entry_table([entry], {"sample": MetricsRecord()}))

    header, separator, _ = table.split("\n", 2)
    assert header.startswith(
        "| Date | Title | Official Website | Official Repo | Resources | Venue |"
    )
    assert separator.startswith("| --- | --- | --- | --- | --- | --- |")
    assert (
        "[Website](https://example.com/project) | "
        "[Repo](https://github.com/example/project) | "
        "[Dataset](https://example.com/dataset)"
        in table
    )


def test_entry_table_marks_missing_official_resources() -> None:
    """Entries without official links retain the columns and show em dashes.

    Returns:
        None: Asserts unavailable resource cells.

    Examples:
        ```python
        test_entry_table_marks_missing_official_resources()
        ```
    """
    entry = Entry(
        id="sample",
        source_type="journal",
        kind="paper",
        title="Sample Paper",
        authors=("Example Author",),
        date="2026-11-06",
        venue="arXiv",
        venue_type="preprint",
        url="https://arxiv.org/abs/2611.09847",
        tldr="A sample paper without official resources.",
        tags=("topic/computer-use-agents",),
    )
    table = "\n".join(entry_table([entry], {"sample": MetricsRecord()}))

    assert "| — | — | — | arXiv |" in table


class _TableParser(HTMLParser):
    """Collect rendered table cell text and link destinations."""

    def __init__(self) -> None:
        """Initialize the parser state.

        Returns:
            None: Initializes an empty table result.

        Examples:
            ```python
            _TableParser()
            ```
        """
        super().__init__()
        self.rows: list[list[tuple[str, list[str]]]] = []
        self.tags: list[str] = []
        self.images: list[dict[str, str | None]] = []
        self._row: list[tuple[str, list[str]]] | None = None
        self._text: list[str] | None = None
        self._links: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Start collecting a row, cell, or link.

        Args:
            tag: HTML element name.
            attrs: Element attributes as name-value pairs.

        Returns:
            None: Updates the parser state.

        Examples:
            ```python
            parser.handle_starttag("tr", [])
            ```
        """
        self.tags.append(tag)
        if tag == "img":
            self.images.append(dict(attrs))
        if tag == "tr":
            self._row = []
        elif tag in {"th", "td"}:
            self._text = []
            self._links = []
        elif tag == "a" and self._links is not None:
            href = dict(attrs).get("href")
            if href is not None:
                self._links.append(href)

    def handle_data(self, data: str) -> None:
        """Append visible text while inside a table cell.

        Args:
            data: Character data emitted by the HTML parser.

        Returns:
            None: Updates the current cell text.

        Examples:
            ```python
            parser.handle_data("Venue")
            ```
        """
        if self._text is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        """Finish collecting a row or cell.

        Args:
            tag: Closing HTML element name.

        Returns:
            None: Stores completed cells and rows.

        Examples:
            ```python
            parser.handle_endtag("tr")
            ```
        """
        if tag in {"th", "td"} and self._row is not None:
            assert self._text is not None
            assert self._links is not None
            self._row.append(("".join(self._text), self._links))
            self._text = None
            self._links = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None


def _render_entry(title: str, venue: str) -> Entry:
    """Build an entry for a Markdown table regression test.

    Args:
        title: Raw title text.
        venue: Raw venue text.

    Returns:
        Entry: Entry with the supplied text and stable URLs.

    Examples:
        ```python
        _render_entry("Title", "Venue")
        ```
    """
    return Entry(
        id="sample",
        source_type="journal",
        kind="paper",
        title=title,
        authors=("Example Author",),
        date="2026-11-06",
        venue=venue,
        venue_type="preprint",
        url="https://example.com/paper",
        tldr="Summary text",
        tags=("topic/computer-use-agents",),
    )


def _dated_entry(entry_id: str, title: str, date: str) -> Entry:
    """Build an entry with a chosen title and date for sorting tests.

    Args:
        entry_id: Stable entry identifier.
        title: Raw title text.
        date: Publication date in YYYY-MM-DD form.

    Returns:
        Entry: Entry with a unique URL.

    Examples:
        ```python
        _dated_entry("alpha", "Alpha Paper", "2026-11-06")
        ```
    """
    return replace(
        _render_entry(title, "Venue"),
        id=entry_id,
        date=date,
        url=f"https://example.com/{entry_id}",
    )


def test_sort_entries_for_display_orders_date_desc_then_title_asc() -> None:
    """Same-day entries sort by case-insensitive title ascending.

    Returns:
        None: Asserts mixed date and title ordering without mutating the input.

    Examples:
        ```python
        test_sort_entries_for_display_orders_date_desc_then_title_asc()
        ```
    """
    entries = [
        _dated_entry("older-z", "Zulu older", "2026-11-05"),
        _dated_entry("same-beta", "Beta paper", "2026-11-06"),
        _dated_entry("newer", "Alpha newer", "2026-11-07"),
        _dated_entry("same-alpha", "alpha paper", "2026-11-06"),
        _dated_entry("same-gamma", "Gamma paper", "2026-11-06"),
    ]
    original = [entry.id for entry in entries]

    ordered = sort_entries_for_display(entries)

    assert [entry.id for entry in ordered] == [
        "newer",
        "same-alpha",
        "same-beta",
        "same-gamma",
        "older-z",
    ]
    assert [entry.id for entry in entries] == original


def test_readme_and_source_page_order_same_day_titles_ascending() -> None:
    """README and site source pages share date descending, title ascending order.

    Returns:
        None: Asserts generated README and site page list entries in the same order.

    Examples:
        ```python
        test_readme_and_source_page_order_same_day_titles_ascending()
        ```
    """
    entries = [
        _dated_entry("same-beta", "Beta paper", "2026-12-10"),
        _dated_entry("newer", "Zulu newer", "2026-12-11"),
        _dated_entry("same-alpha", "alpha paper", "2026-12-10"),
    ]
    records = {entry.id: MetricsRecord() for entry in entries}
    taxonomy = load_taxonomy(REPO_ROOT / "data" / "taxonomy.yml")
    readme = render_readme(
        entries,
        records,
        taxonomy,
        stats={"total_entries": len(entries)},
        generated_at="2026-12-16T12:00:00Z",
    )
    site = render_source("journal", entries, records, taxonomy)

    for rendered in (readme, site):
        positions = [
            rendered.index("Zulu newer"),
            rendered.index("alpha paper"),
            rendered.index("Beta paper"),
        ]
        assert positions == sorted(positions)


def _parse_table(table: str) -> list[list[tuple[str, list[str]]]]:
    r"""Parse a Markdown table into rendered cells and link destinations.

    Args:
        table: Markdown table source.

    Returns:
        list[list[tuple[str, list[str]]]]: Rendered rows and their cells.

    Examples:
        ```python
        _parse_table("| A |\n| --- |\n| B |")
        ```
    """
    parser = _TableParser()
    parser.feed(markdown.markdown(table, extensions=["tables"]))
    parser.close()
    return parser.rows


def _parse_table_document(table: str) -> _TableParser:
    r"""Parse a Markdown table and return the complete HTML parser state.

    Args:
        table: Markdown table source.

    Returns:
        _TableParser: Parser with rendered rows, tags, and images collected.

    Examples:
        ```python
        _parse_table_document("| A |\n| --- |\n| B |")
        ```
    """
    parser = _TableParser()
    parser.feed(markdown.markdown(table, extensions=["tables"]))
    parser.close()
    return parser


def _assert_safe_table_markup(parser: _TableParser, link_count: int) -> None:
    """Assert parsed markup contains only expected table, link, and tag elements.

    Args:
        parser: Parsed table state.
        link_count: Expected number of anchor elements in the table.

    Returns:
        None: Asserts table geometry, allowed elements, and no images.

    Examples:
        ```python
        _assert_safe_table_markup(parser, link_count=1)
        ```
    """
    assert parser.images == []
    assert set(parser.tags) <= {
        "table",
        "thead",
        "tbody",
        "tr",
        "th",
        "td",
        "a",
        "code",
    }
    assert parser.tags.count("table") == 1
    assert parser.tags.count("thead") == 1
    assert parser.tags.count("tbody") == 1
    assert parser.tags.count("tr") == 2
    assert parser.tags.count("th") == 10
    assert parser.tags.count("td") == 10
    assert parser.tags.count("a") == link_count
    assert parser.tags.count("code") == 1


@pytest.mark.parametrize(
    "venue",
    ["Conf A|B", r"Conf A\|B", r"Conf A\\|B"],
    ids=["plain-pipe", "backslash-pipe", "double-backslash-pipe"],
)
def test_entry_table_keeps_escaped_venue_text_in_one_cell(venue: str) -> None:
    r"""Venue backslashes must not cancel pipe escaping or drop the Tags column.

    Args:
        venue: Raw venue text containing pipes and optional backslashes.

    Returns:
        None: Asserts rendered table geometry and visible text.

    Examples:
        ```python
        test_entry_table_keeps_escaped_venue_text_in_one_cell(r"Conf A\\|B")
        ```
    """
    entry = _render_entry("Sample Paper", venue)
    table = "\n".join(entry_table([entry], {"sample": MetricsRecord()}))
    rows = _parse_table(table)

    assert len(rows) == 2
    assert len(rows[0]) == 10
    assert len(rows[1]) == 10
    assert rows[1][5][0] == venue
    assert rows[1][-1][0] == "computer-use-agents"


@pytest.mark.parametrize(
    "title",
    [
        "[Draft] Paper",
        r"[Draft\] Paper",
        r"bad\](https://evil.example)",
        r"bad\[evil](https://evil.example)",
        r"bad\\](https://evil.example)",
        r"bad\\[evil](https://evil.example)",
    ],
    ids=[
        "plain-brackets",
        "backslash-closing-bracket",
        "closing-bracket-link",
        "opening-bracket-link",
        "double-backslash-closing-bracket",
        "double-backslash-opening-bracket",
    ],
)
def test_entry_table_keeps_title_text_and_links_contained(title: str) -> None:
    r"""Title backslashes must not cancel bracket escaping or inject links and cells.

    Args:
        title: Raw title text containing Markdown-significant characters.

    Returns:
        None: Asserts the title stays in one cell and only the primary link remains.

    Examples:
        ```python
        test_entry_table_keeps_title_text_and_links_contained(
            r"bad\\](https://evil.example)"
        )
        ```
    """
    entry = _render_entry(title, "arXiv")
    table = "\n".join(entry_table([entry], {"sample": MetricsRecord()}))
    rows = _parse_table(table)

    assert len(rows) == 2
    assert len(rows[0]) == 10
    assert len(rows[1]) == 10
    assert rows[1][1][0] == title
    assert rows[1][1][1] == [entry.url]
    assert [href for cell in rows[1] for href in cell[1]] == [entry.url]
    assert rows[1][-1][0] == "computer-use-agents"


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/a)[forged](https://evil.example/",
        "https://example.com/p)![poster](https://evil.example/x.png",
        "https://example.com/a|b",
    ],
    ids=["forged-link", "remote-image", "table-pipe"],
)
def test_entry_table_contains_primary_link_url_target(url: str) -> None:
    """Primary URL targets stay inside one link and one table cell.

    Args:
        url: Validated HTTP(S) URL containing Markdown-significant characters.

    Returns:
        None: Asserts only the expected primary link is produced.

    Examples:
        ```python
        test_entry_table_contains_primary_link_url_target(
            "https://example.com/a)[forged](https://evil.example/"
        )
        ```
    """
    assert is_valid_http_url(url)
    entry = replace(_render_entry("Sample Paper", "arXiv"), url=url)
    table = "\n".join(entry_table([entry], {"sample": MetricsRecord()}))
    parser = _parse_table_document(table)
    rows = parser.rows

    assert len(rows) == 2
    assert len(rows[0]) == 10
    assert len(rows[1]) == 10
    assert rows[1][1][0] == "Sample Paper"
    assert rows[1][1][1] == [url]
    assert [href for cell in rows[1] for href in cell[1]] == [url]
    _assert_safe_table_markup(parser, link_count=1)


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/a)[forged](https://evil.example/",
        "https://example.com/p)![poster](https://evil.example/x.png",
    ],
    ids=["forged-link", "remote-image"],
)
def test_entry_table_contains_secondary_media_link_url_target(url: str) -> None:
    """Secondary media URL targets stay inside their expected title-cell link.

    Args:
        url: Validated HTTP(S) URL containing Markdown-significant characters.

    Returns:
        None: Asserts the primary and media links render without extra markup.

    Examples:
        ```python
        test_entry_table_contains_secondary_media_link_url_target(
            "https://example.com/p)![poster](https://evil.example/x.png"
        )
        ```
    """
    assert is_valid_http_url(url)
    entry = replace(_render_entry("Sample Paper", "arXiv"), links={"video": url})
    table = "\n".join(entry_table([entry], {"sample": MetricsRecord()}))
    parser = _parse_table_document(table)
    rows = parser.rows

    assert len(rows) == 2
    assert len(rows[0]) == 10
    assert len(rows[1]) == 10
    assert rows[1][1][1] == [entry.url, url]
    assert [href for cell in rows[1] for href in cell[1]] == [entry.url, url]
    _assert_safe_table_markup(parser, link_count=2)


@pytest.mark.parametrize(
    ("key", "label", "column"),
    [
        ("project", "Website", 2),
        ("code", "Repo", 3),
        ("dataset", "Dataset", 4),
    ],
)
@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/a)[forged](https://evil.example/",
        "https://example.com/p)![poster](https://evil.example/x.png",
        "https://example.com/a|b",
    ],
    ids=["forged-link", "remote-image", "table-pipe"],
)
def test_entry_table_contains_resource_link_url_target(
    key: str, label: str, column: int, url: str
) -> None:
    """Official resource URL targets stay inside their expected table cell.

    Args:
        key: Entry link key rendered in the resource column.
        label: Visible link label for that resource column.
        column: Zero-based table column index for the resource cell.
        url: Validated HTTP(S) URL containing Markdown-significant characters.

    Returns:
        None: Asserts only the expected resource link is produced.

    Examples:
        ```python
        test_entry_table_contains_resource_link_url_target(
            "code", "Repo", 3, "https://example.com/a)[forged](https://evil.example/"
        )
        ```
    """
    assert is_valid_http_url(url)
    entry = replace(_render_entry("Sample Paper", "arXiv"), links={key: url})
    table = "\n".join(entry_table([entry], {"sample": MetricsRecord()}))
    parser = _parse_table_document(table)
    rows = parser.rows

    assert len(rows) == 2
    assert len(rows[0]) == 10
    assert len(rows[1]) == 10
    assert rows[1][column] == (label, [url])
    assert [href for cell in rows[1] for href in cell[1]] == [entry.url, url]
    _assert_safe_table_markup(parser, link_count=2)


def test_entry_table_preserves_parenthesized_and_bracketed_link_targets() -> None:
    """Legal parentheses and square brackets remain part of rendered URLs.

    Returns:
        None: Asserts exact parsed destinations and table geometry.

    Examples:
        ```python
        test_entry_table_preserves_parenthesized_and_bracketed_link_targets()
        ```
    """
    entry = replace(
        _render_entry("Sample Paper", "arXiv"),
        url="https://example.com/paper(v1)",
        links={
            "video": "https://example.com/video[1](full)",
            "project": "https://example.com/project(a)",
            "code": "https://example.com/code[b]",
            "dataset": "https://example.com/dataset(c)[d]",
        },
    )
    for url in (entry.url, *entry.links.values()):
        assert is_valid_http_url(url)
    table = "\n".join(entry_table([entry], {"sample": MetricsRecord()}))
    parser = _parse_table_document(table)
    rows = parser.rows

    assert len(rows) == 2
    assert len(rows[0]) == 10
    assert len(rows[1]) == 10
    assert rows[1][1][1] == [entry.url, entry.links["video"]]
    assert rows[1][2] == ("Website", [entry.links["project"]])
    assert rows[1][3] == ("Repo", [entry.links["code"]])
    assert rows[1][4] == ("Dataset", [entry.links["dataset"]])
    assert [href for cell in rows[1] for href in cell[1]] == [
        entry.url,
        entry.links["video"],
        entry.links["project"],
        entry.links["code"],
        entry.links["dataset"],
    ]
    _assert_safe_table_markup(parser, link_count=5)


@pytest.mark.parametrize(
    "free_text",
    [
        "[misleading](https://evil.example/link)",
        "![poster](https://evil.example/pixel.png)",
        '<img src="https://evil.example/pixel.png">',
        "A & B &lt;script&gt; *em* _under_ `code` { .x }",
        r"A\|B [misleading](https://evil.example/link) ![poster](https://evil.example/pixel.png) <img src=x>",
        r"A\\|B [misleading](https://evil.example/link) ![poster](https://evil.example/pixel.png) <img src=x>",
    ],
    ids=[
        "markdown-link",
        "markdown-image",
        "raw-html",
        "markdown-and-html-entities",
        "backslash-pipe-combination",
        "double-backslash-pipe-combination",
    ],
)
def test_entry_table_renders_free_text_literally(free_text: str) -> None:
    r"""Venue and TLDR free text stays literal after Python-Markdown parsing.

    Args:
        free_text: Hostile venue and TLDR value with Markdown, HTML, or table syntax.

    Returns:
        None: Asserts exact visible text, table geometry, and only the trusted primary link.

    Examples:
        ```python
        test_entry_table_renders_free_text_literally(
            "[misleading](https://evil.example/link)"
        )
        ```
    """
    entry = replace(_render_entry("Sample Paper", free_text), tldr=free_text)
    table = "\n".join(entry_table([entry], {"sample": MetricsRecord()}))
    parser = _parse_table_document(table)
    rows = parser.rows

    assert len(rows) == 2
    assert len(rows[0]) == 10
    assert len(rows[1]) == 10
    assert rows[1][5][0] == free_text
    assert rows[1][8][0] == free_text
    assert rows[1][1][1] == [entry.url]
    assert [href for cell in rows[1] for href in cell[1]] == [entry.url]
    assert rows[1][-1][0] == "computer-use-agents"
    _assert_safe_table_markup(parser, link_count=1)


@pytest.mark.parametrize(
    "title",
    [
        "[misleading](https://evil.example/link)",
        "![poster](https://evil.example/pixel.png)",
        '<img src="https://evil.example/pixel.png">',
    ],
    ids=["markdown-link", "markdown-image", "raw-html"],
)
def test_entry_table_keeps_title_label_literal(title: str) -> None:
    """Title labels display Markdown and HTML literally while preserving the link.

    Args:
        title: Raw title containing Markdown or HTML syntax.

    Returns:
        None: Asserts the title text is literal and only the primary link is rendered.

    Examples:
        ```python
        test_entry_table_keeps_title_label_literal("<img src=x>")
        ```
    """
    entry = _render_entry(title, "arXiv")
    table = "\n".join(entry_table([entry], {"sample": MetricsRecord()}))
    parser = _parse_table_document(table)
    rows = parser.rows

    assert len(rows) == 2
    assert len(rows[1]) == 10
    assert rows[1][1][0] == title
    assert rows[1][1][1] == [entry.url]
    assert [href for cell in rows[1] for href in cell[1]] == [entry.url]
    _assert_safe_table_markup(parser, link_count=1)


def test_entry_table_preserves_trusted_links_with_hostile_free_text() -> None:
    """Trusted title and resource links remain when free text contains markup.

    Returns:
        None: Asserts exact link destinations, visible text, and table geometry.

    Examples:
        ```python
        test_entry_table_preserves_trusted_links_with_hostile_free_text()
        ```
    """
    hostile = (
        "[misleading](https://evil.example/link) "
        "![poster](https://evil.example/pixel.png) "
        '<img src="https://evil.example/pixel.png"> A\\|B'
    )
    entry = replace(
        _render_entry("Sample Paper", hostile),
        tldr=hostile,
        links={
            "video": "https://example.com/video",
            "project": "https://example.com/project",
            "code": "https://example.com/code",
            "dataset": "https://example.com/dataset",
        },
    )
    table = "\n".join(entry_table([entry], {"sample": MetricsRecord()}))
    parser = _parse_table_document(table)
    rows = parser.rows

    assert rows[1][5][0] == hostile
    assert rows[1][8][0] == hostile
    assert rows[1][1][1] == [entry.url, entry.links["video"]]
    assert rows[1][2] == ("Website", [entry.links["project"]])
    assert rows[1][3] == ("Repo", [entry.links["code"]])
    assert rows[1][4] == ("Dataset", [entry.links["dataset"]])
    assert [href for cell in rows[1] for href in cell[1]] == [
        entry.url,
        entry.links["video"],
        entry.links["project"],
        entry.links["code"],
        entry.links["dataset"],
    ]
    _assert_safe_table_markup(parser, link_count=5)


def test_entry_table_preserves_ordinary_legal_text_in_markdown_source() -> None:
    """Ordinary punctuation in valid entries is not rewritten in README source.

    Returns:
        None: Asserts plain ampersands and exclamation marks stay unchanged.

    Examples:
        ```python
        test_entry_table_preserves_ordinary_legal_text_in_markdown_source()
        ```
    """
    entry = replace(
        _render_entry("Skydive is a robot foundation model!", "NeurIPS D&B 2024"),
        tldr="Uses AT&T telemetry.",
    )
    table = "\n".join(entry_table([entry], {"sample": MetricsRecord()}))
    rows = _parse_table(table)

    assert "NeurIPS D&B 2024" in table
    assert "Skydive is a robot foundation model!" in table
    assert "Uses AT&T telemetry." in table
    assert rows[1][1][0] == entry.title
    assert rows[1][5][0] == entry.venue
    assert rows[1][8][0] == entry.tldr
