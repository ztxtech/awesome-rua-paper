"""Markdown rendering for README, tag reference, and validation reports."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from .config import REPO_URL, WEBSITE_URL
from .heat import HEAT_DESCRIPTIONS, HEAT_THRESHOLDS
from .metrics import MetricsRecord
from .models import SOURCE_SECTIONS, SOURCE_TYPES, Entry
from .taxonomy import Taxonomy, tag_slug

LINK_LABELS: dict[str, str] = {
    "paper": "Paper",
    "code": "Official Repo",
    "project": "Official Website",
    "video": "Video",
    "demo": "Demo",
    "dataset": "Dataset",
    "weights": "Weights",
    "social": "Post",
    "blog": "Blog",
    "model": "Model",
    "leaderboard": "Leaderboard",
    "news": "News",
    "talk": "Talk",
    "slides": "Slides",
}
RESOURCE_COLUMNS = ("Official Website", "Official Repo", "Resources")
RESOURCE_KEYS = ("dataset", "model", "weights", "demo", "leaderboard")
TITLE_LINK_ORDER = ("video", "slides")
VISIBLE_TAGS = 4
LINK_TARGET_SPECIAL_CHARS = frozenset("()[]\\|`'\"")
MARKDOWN_LITERAL_CHARACTERS = ("`", "*", "_", "{", "}", "[", "]")
HTML_ENTITY_START = re.compile(r"&(?=(?:#[0-9]+|#x[0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]+);)")


def escape_cell(text: str) -> str:
    r"""Escape literal text for use inside a Markdown table cell.

    Markdown links, images, emphasis, code spans, attribute lists, and raw HTML
    are neutralized so the rendered cell shows the original text. Table pipes
    are escaped for cell geometry, while ordinary punctuation such as ``&``
    and ``!`` stays untouched.

    Args:
        text: Raw text that may contain Markdown, HTML, pipe, or newline syntax.

    Returns:
        str: Single-line literal text safe inside a Markdown table cell.

    Examples:
        ```python
        escape_cell(r"[demo](https://example.com) A\|B")
        # '\\[demo\\](https://example.com) A\\\\\\|B'
        ```
    """
    collapsed = re.sub(r"\s+", " ", str(text)).strip()
    protected = HTML_ENTITY_START.sub("&amp;", collapsed)
    protected = protected.replace("\\", "\\\\").replace("|", "\\|")
    protected = protected.replace("<", "&lt;").replace(">", "&gt;")
    for character in MARKDOWN_LITERAL_CHARACTERS:
        protected = protected.replace(character, f"\\{character}")
    return protected


def _escape_block_line(text: str) -> str:
    r"""Escape literal text that occupies its own Markdown line.

    ``escape_cell`` neutralizes inline Markdown, raw HTML, table pipes, and
    line breaks; this helper additionally protects block-leading markers so a
    standalone paragraph cannot become a heading, list item, or ordered list.

    Args:
        text: Raw text to render on its own line.

    Returns:
        str: Single-line literal text safe at the start of a Markdown block.

    Examples:
        ```python
        _escape_block_line("# heading")
        # '\\# heading'
        _escape_block_line("1. item")
        # '1\\. item'
        ```
    """
    escaped = escape_cell(text)
    if escaped.startswith(("#", "-", "+")):
        return f"\\{escaped}"
    digit_end = 0
    while digit_end < len(escaped) and escaped[digit_end].isdigit():
        digit_end += 1
    if (
        digit_end
        and digit_end + 1 < len(escaped)
        and escaped[digit_end] in ".)"
        and escaped[digit_end + 1].isspace()
    ):
        escaped = escaped[:digit_end] + "\\" + escaped[digit_end:]
    return escaped


def escape_link_text(text: str) -> str:
    r"""Escape literal Markdown link labels inside table cells.

    Args:
        text: Raw title or label text that may contain backslashes, pipes, or brackets.

    Returns:
        str: Single-line text with original backslashes, pipes, and brackets escaped.

    Examples:
        ```python
        escape_link_text("[Draft] RUA")
        # '\\[Draft\\] RUA'
        ```
    """
    return escape_cell(text)


def escape_link_target(url: str) -> str:
    r"""Escape a URL for use as a Markdown link destination inside a table cell.

    Args:
        url: Validated absolute HTTP(S) URL that may include Markdown-significant
            or table-delimiting characters such as parentheses, brackets, quotes,
            pipes, backticks, or backslashes.

    Returns:
        str: Original URL when it needs no escaping, otherwise a pointy-bracketed
        destination whose parsed ``href`` equals the original URL.

    Examples:
        ```python
        escape_link_target("https://example.com/paper")
        # 'https://example.com/paper'
        escape_link_target("https://example.com/a)b")
        # '<https://example.com/a)b>'
        escape_link_target("https://example.com/a|b")
        # '<https://example.com/a\\|b>'
        ```
    """
    if not any(char in LINK_TARGET_SPECIAL_CHARS for char in url):
        return url
    escaped = (
        url.replace("\\", "\\\\")
        .replace("|", "\\|")
        .replace("`", "\\`")
        .replace("[", "\\[")
        .replace("]", "\\]")
    )
    return f"<{escaped}>"


def format_authors(authors: tuple[str, ...], limit: int = 3) -> str:
    """Format an author list for compact display.

    Args:
        authors: Author names in publication order.
        limit: Maximum names shown before adding ``et al.``.

    Returns:
        str: Comma-separated names, with ``et al.`` when truncated.

    Examples:
        ```python
        format_authors(("A", "B", "C", "D"), 2)
        # 'A, B, et al.'
        ```
    """
    shown = list(authors[:limit])
    suffix = " et al." if len(authors) > limit else ""
    return ", ".join(shown) + suffix


def format_title_cell(entry: Entry) -> str:
    """Render the title cell with the primary link and secondary media links.

    Args:
        entry: Entry being rendered.

    Returns:
        str: Markdown for the title cell.

    Examples:
        ```python
        format_title_cell(entry)
        ```
    """
    title = escape_link_text(entry.title)
    parts = [f"[{title}]({escape_link_target(entry.url)})"]
    extra: list[str] = []
    for key in TITLE_LINK_ORDER:
        url = entry.links.get(key)
        if url and url.rstrip("/") != entry.url.rstrip("/"):
            extra.append(f"[{LINK_LABELS[key]}]({escape_link_target(url)})")
        if len(extra) == 3:
            break
    if extra:
        parts.append(" · ".join(extra))
    return " ".join(parts)


def resource_groups(entry: Entry) -> tuple[list[tuple[str, str]], ...]:
    """将官网、仓库和资源按表格列顺序分组，供 README 和网站共用。

    Args:
        entry: 已验证的条目，链接由作者或维护者提供。

    Returns:
        tuple[list[tuple[str, str]], ...]: 三列的链接，每个链接包含标签和原始 URL。
            项目主链接指向 GitHub 仓库或 GitHub Pages 时也在相应列显示。

    Examples:
        ```python
        website, repo, resources = resource_groups(entry)
        ```
    """
    website = entry.links.get("project")
    repo = entry.links.get("code")
    if entry.kind == "project":
        primary = urlsplit(entry.url)
        if primary.hostname == "github.com" and re.fullmatch(r"/[^/]+/[^/]+/?", primary.path):
            repo = repo or entry.url
        elif (primary.hostname or "").endswith(".github.io"):
            website = website or entry.url

    resources = []
    seen = set()
    for key in RESOURCE_KEYS:
        url = entry.links.get(key)
        if not url or url.rstrip("/") in seen:
            continue
        seen.add(url.rstrip("/"))
        label = LINK_LABELS[key]
        parsed = urlsplit(url)
        if parsed.hostname == "huggingface.co":
            if parsed.path.startswith("/collections/"):
                label = "Collection"
            elif parsed.path.startswith("/spaces/"):
                label = "Space"
            elif "/" not in parsed.path.strip("/") and key == "weights":
                label = "Models"
            label = f"HF {label}"
        resources.append((label, url))
    for key, url in entry.links.items():
        if key.startswith("benchmark/"):
            resources.append((key.removeprefix("benchmark/") + " benchmark", url))
    return (
        [("Website", website)] if website else [],
        [("Repo", repo)] if repo else [],
        resources,
    )


def format_resource_cell(links: list[tuple[str, str]]) -> str:
    """将一组资源链接写入同一个 Markdown 单元格。

    Args:
        links: 标签和 URL 对，顺序与资源列一致。

    Returns:
        str: 用间隔号分隔的链接，空单元格显示长破折号。

    Examples:
        ```python
        format_resource_cell([("Repo", "https://github.com/example/project")])
        ```
    """
    return " · ".join(
        f"[{escape_link_text(label)}]({escape_link_target(url)})" for label, url in links
    ) or "—"


def format_tags_cell(entry: Entry, visible: int = VISIBLE_TAGS) -> str:
    """Render the first visible tags as code spans with an overflow counter.

    Args:
        entry: Entry being rendered.
        visible: Maximum number of tags displayed.

    Returns:
        str: Markdown tag cell.

    Examples:
        ```python
        format_tags_cell(entry)
        ```
    """
    shown = [f"`{tag_slug(tag)}`" for tag in entry.tags[:visible]]
    hidden = len(entry.tags) - len(shown)
    suffix = f" +{hidden}" if hidden > 0 else ""
    return " ".join(shown) + suffix


def format_citations(citations: int) -> str:
    """Format a citation count for the README table.

    Args:
        citations: Non-negative citation count.

    Returns:
        str: Number with thousands separators.

    Examples:
        ```python
        format_citations(1234)
        # '1,234'
        ```
    """
    return f"{max(int(citations), 0):,}"


def format_heat(record: MetricsRecord) -> str:
    """Format a heat score for the README table.

    Args:
        record: Metrics record containing the stored heat score.

    Returns:
        str: One-decimal heat score.

    Examples:
        ```python
        format_heat(record)
        ```
    """
    return f"{record.heat_score:.1f}"


def entry_table(entries: list[Entry], records: dict[str, MetricsRecord]) -> list[str]:
    """Render a Markdown table for a list of entries.

    Args:
        entries: Entries to render, already sorted.
        records: Metrics records keyed by entry id.

    Returns:
        list[str]: Markdown table lines, empty when there are no entries.

    Examples:
        ```python
        entry_table(entries, records)
        ```
    """
    if not entries:
        return ["_No entries yet._"]
    lines = [
        "| Date | Title | " + " | ".join(RESOURCE_COLUMNS) + " | Venue | Citations | Heat | TLDR | Tags |",
        "| --- | --- | --- | --- | --- | --- | ---: | ---: | --- | --- |",
    ]
    for entry in entries:
        record = records[entry.id]
        lines.append(
            "| "
            + " | ".join(
                [
                    entry.date,
                    format_title_cell(entry),
                    *(format_resource_cell(group) for group in resource_groups(entry)),
                    escape_cell(entry.venue),
                    format_citations(record.citations),
                    format_heat(record),
                    escape_cell(entry.tldr),
                    format_tags_cell(entry),
                ]
            )
            + " |"
        )
    return lines


def sort_entries_for_display(entries: list[Entry]) -> list[Entry]:
    """Sort entries by date descending, then title ascending.

    Args:
        entries: Entries to sort.

    Returns:
        list[Entry]: New sorted list without mutating the input.

    Examples:
        ```python
        sort_entries_for_display(entries)
        ```
    """
    return sorted(entries, key=lambda item: (item.date, item.title.lower()), reverse=True)


def render_readme(
    entries: list[Entry],
    records: dict[str, MetricsRecord],
    taxonomy: Taxonomy,
    *,
    stats: dict[str, Any],
    generated_at: str,
) -> str:
    """Render the complete generated README.

    Args:
        entries: All validated entries.
        records: Complete metrics records keyed by entry id.
        taxonomy: Tag vocabulary for counts and links.
        stats: Statistics mapping produced by ``build.build_stats``.
        generated_at: ISO timestamp shown in the footer.

    Returns:
        str: README Markdown text ending with a newline.

    Examples:
        ```python
        render_readme(entries, records, taxonomy, stats=stats, generated_at=now)
        ```
    """
    generated_date = generated_at[:10]
    by_source: dict[str, list[Entry]] = {source: [] for source in SOURCE_TYPES}
    for entry in entries:
        by_source[entry.source_type].append(entry)
    for source in SOURCE_TYPES:
        by_source[source] = sort_entries_for_display(by_source[source])
    featured = sort_entries_for_display([entry for entry in entries if entry.featured])

    lines: list[str] = [
        "<!-- Generated by `rua-awesome build` from data/entries, data/taxonomy.yml, "
        "and data/metrics.yml. Do not edit this file directly. -->",
        "",
        "# Awesome RUA Papers [![Awesome](https://awesome.re/badge.svg)](https://awesome.re)",
        "",
        "[![Code: MIT](https://img.shields.io/badge/code-MIT-blue.svg)](LICENSE) "
        "[![Data: CC0-1.0](https://img.shields.io/badge/data-CC0--1.0-lightgrey.svg)](LICENSES/CC0-1.0.txt) "
        "[![SQLite](https://img.shields.io/badge/storage-SQLite-003B57.svg?logo=sqlite&logoColor=white)](data/rua.sqlite) "
        f"[![Website](https://img.shields.io/badge/website-live-4f46e5.svg)]({WEBSITE_URL}) "
        "[![Auto-updated](https://img.shields.io/badge/metrics-auto--updated-brightgreen.svg)](docs/AUTOMATION.md) "
        "[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)",
        "",
        '<p align="center"><img src="assets/banner.svg" alt="Awesome RUA Papers: robot-use agents across journals, conferences, blogs, social media, and video platforms" width="900"></p>',
        "",
        "A curated, continuously updated index of **Robot-Use Agents (RUA)** — foundation-model "
        "agents that use tools, code, skills, and execution feedback to operate robots — plus the "
        "full-duplex models and real-time scheduling systems that make robot-use practical. "
        "Entries are grouped by where they appear: **Journal**, **Conference**, **Blog**, "
        "**Social Media**, and **Video Platform**. Every entry carries a publication date, "
        "citation count, social-heat score, detailed tags, and a one-line TLDR, and the whole "
        "dataset is stored in SQLite.",
        "",
        f"[Browse the interactive website]({WEBSITE_URL}) for search, topic navigation, "
        "entry pages, citation-ready BibTeX, and the knowledge graph.",
        "",
        f"**{stats['total_entries']} entries** · **Last built {generated_date}** · "
        f"[Website]({WEBSITE_URL}) · [SQLite database](data/rua.sqlite) · "
        f"[JSON](data/exports/entries.json) · "
        f"[CSV](data/exports/entries.csv) · [Tags](docs/TAGS.md) · "
        f"[Contributing](CONTRIBUTING.md) · [Automation](docs/AUTOMATION.md)",
        "",
        "## Contents",
        "",
        "- [Overview](#overview)",
        "- [Featured](#featured)",
    ]
    for source in SOURCE_TYPES:
        section = SOURCE_SECTIONS[source]
        lines.append(f"- [{section['title']}](#{source}) ({len(by_source[source])})")
    lines.extend(
        [
            "- [Tags](#tags)",
            "- [Data Access](#data-access)",
            "- [Contributing](#contributing)",
            "- [License](#license)",
            "",
            "## Overview",
            "",
            "| Source | Entries | " + " | ".join(RESOURCE_COLUMNS) + " | What it covers |",
            "| --- | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for source in SOURCE_TYPES:
        section = SOURCE_SECTIONS[source]
        counts = [0] * len(RESOURCE_COLUMNS)
        for entry in by_source[source]:
            for index, group in enumerate(resource_groups(entry)):
                counts[index] += bool(group)
        lines.append(
            f"| [{section['title']}](#{source}) | {len(by_source[source])} | "
            + " | ".join(map(str, counts))
            + f" | {escape_cell(section['subtitle'])} |"
        )
    lines.extend(
        [
            "",
            "**Columns.** `Date` is the first public release date (YYYY-MM-DD). `Venue` is the "
            "journal, conference, blog, channel, or platform. `Official Website` and "
            "`Official Repo` link to the project page and code repository. `Resources` includes "
            "datasets, models, weights, demos, leaderboards and benchmarks used in the work. "
            "The overview counts entries with at least one link in each column. "
            "HF stands for Hugging Face. A dash means no link is recorded. "
            "`Citations` is the latest citation "
            "count from Semantic Scholar, OpenAlex, or Crossref (or a manual correction). `Heat` is a "
            "non-negative weighted log score over public engagement signals such as GitHub "
            "stars, Hacker News points, X likes, YouTube views, and Bilibili plays "
            "(cold < 5.0, warm 5.0–11.9, hot 12.0–19.9, blazing ≥ 20.0); it is a discovery aid, "
            "not a quality rating. `TLDR` is a one-sentence summary, and `Tags` are the "
            "entry's first four taxonomy tags; the SQLite database stores all of them.",
            "",
            "## Featured",
            "",
        ]
    )
    if featured:
        lines.extend(entry_table(featured, records))
    else:
        lines.append("_No featured entries yet._")

    for source in SOURCE_TYPES:
        section = SOURCE_SECTIONS[source]
        lines.extend(
            [
                "",
                f'<a id="{source}"></a>',
                f"## {section['title']}",
                "",
                f"{escape_cell(section['subtitle'])} "
                f"{len(by_source[source])} entries, newest first.",
                "",
            ]
        )
        lines.extend(entry_table(by_source[source], records))

    lines.extend(
        [
            "",
            "## Tags",
            "",
            "Every entry carries fine-grained, namespaced tags across six dimensions: "
            "technical topic, action interface, media and interaction, systems and orchestration, "
            "artifact type, and platform. Tag definitions, counts, and examples live in "
            "[docs/TAGS.md](docs/TAGS.md).",
            "",
            "| Dimension | Description | Tags |",
            "| --- | --- | ---: |",
        ]
    )
    for dimension, meta in taxonomy.dimensions.items():
        count = len(taxonomy.dimension_tags(dimension))
        lines.append(
            f"| {escape_cell(meta['name'])} (`{dimension}/*`) | "
            f"{escape_cell(meta['description'])} | {count} |"
        )

    lines.extend(
        [
            "",
            "## Data Access",
            "",
            "The canonical dataset is [data/rua.sqlite](data/rua.sqlite) with tables `entries`, "
            "`tags`, `entry_tags`, `metrics`, and an FTS5 index `entries_fts`. Machine-readable "
            "exports are regenerated on every build: [JSON](data/exports/entries.json), "
            "[CSV](data/exports/entries.csv), and [stats](data/exports/stats.json). See "
            "[docs/DATA_MODEL.md](docs/DATA_MODEL.md) for the full schema.",
            "",
            "```sql",
            "-- Newest journal articles and preprints with citations and heat",
            "SELECT date, title, venue, citation_count, heat_score",
            "FROM entries WHERE source_type = 'journal'",
            "ORDER BY date DESC LIMIT 10;",
            "",
            "-- Full-text search across titles, TLDRs, venues, authors, and tags",
            "SELECT id, title, date FROM entries_fts",
            "WHERE entries_fts MATCH '\"full-duplex\"' LIMIT 10;",
            "```",
            "",
            "```bash",
            "sqlite3 data/rua.sqlite \"SELECT source_type, COUNT(*) FROM entries GROUP BY source_type;\"",
            "```",
            "",
            "## Contributing",
            "",
            "Contributions are welcome! The easiest route is to open the "
            "[submission form](https://github.com/ztxtech/awesome-rua-paper/issues/new/choose) "
            "or add one YAML file under `data/entries/<source-type>/` and open a pull request. "
            "A GitHub bot validates schema, tags, duplicates, and generated artifacts, then "
            "posts a report on your PR. After merge, the dataset, SQLite database, exports, "
            "README, citations, and social heat update automatically.",
            "",
            "Read [CONTRIBUTING.md](CONTRIBUTING.md) for the PR workflow, TLDR and tagging rules, "
            "and local checks (`python -m rua_awesome validate` and `python -m rua_awesome build`). "
            "Maintenance and bot behavior are documented in "
            "[docs/MAINTAINING.md](docs/MAINTAINING.md), [docs/AUTOMATION.md](docs/AUTOMATION.md), "
            "and [docs/BOT.md](docs/BOT.md).",
            "",
            "## License",
            "",
            "Curated data and documentation are released under "
            "[CC0 1.0](LICENSES/CC0-1.0.txt); source code is released under the "
            "[MIT License](LICENSE).",
            "",
            f"<sub>Generated {generated_at} by `rua-awesome build` from "
            f"[{REPO_URL}]({REPO_URL}).</sub>",
            "",
        ]
    )
    return "\n".join(lines)


def render_tags_doc(
    taxonomy: Taxonomy,
    entries: list[Entry],
    *,
    generated_at: str,
) -> str:
    """Render ``docs/TAGS.md`` with tag definitions and usage counts.

    Args:
        taxonomy: Tag vocabulary.
        entries: All validated entries.
        generated_at: ISO timestamp shown in the footer.

    Returns:
        str: Markdown tag reference ending with a newline.

    Examples:
        ```python
        render_tags_doc(taxonomy, entries, generated_at=now)
        ```
    """
    counts: dict[str, int] = {tag_id: 0 for tag_id in taxonomy.tags}
    examples: dict[str, list[str]] = {tag_id: [] for tag_id in taxonomy.tags}
    for entry in entries:
        for tag_id in entry.tags:
            if tag_id in counts:
                counts[tag_id] += 1
                if len(examples[tag_id]) < 3:
                    examples[tag_id].append(entry.id)
    lines: list[str] = [
        "<!-- Generated by `rua-awesome build`. Do not edit directly. -->",
        "",
        "# Tag Reference",
        "",
        "Tags use the form `dimension/slug`. Every entry must carry at least one `topic/*` tag; "
        "social and video entries must also carry a `platform/*` tag. Tags are assigned in "
        "priority order because the README shows the first four.",
        "",
        f"Last built: {generated_at}",
        "",
    ]
    for dimension, meta in taxonomy.dimensions.items():
        dimension_name = escape_cell(meta["name"])
        dimension_description = _escape_block_line(meta["description"])
        lines.extend(
            [
                f"## {dimension_name} (`{dimension}/*`)",
                "",
                f"{dimension_description}",
                "",
                "| Tag | Name | Description | Entries |",
                "| --- | --- | --- | ---: |",
            ]
        )
        for tag in taxonomy.dimension_tags(dimension):
            example_text = ", ".join(f"`{slug}`" for slug in examples[tag.id][:2])
            name = escape_cell(tag.name)
            description = escape_cell(tag.description)
            if example_text:
                description = f"{description} _e.g._ {example_text}"
            lines.append(f"| `{tag.id}` | {name} | {description} | {counts[tag.id]} |")
        lines.append("")
    lines.extend(
        [
            "## Adding a tag",
            "",
            "Add the tag under the right dimension in `data/taxonomy.yml` with a `name` and a "
            "one-sentence `description`, then reference it as `dimension/slug` in an entry. "
            "Keep the vocabulary small: reuse an existing tag before creating a near-duplicate.",
            "",
        ]
    )
    return "\n".join(lines)


def heat_legend() -> str:
    """Return a Markdown legend for heat levels and their thresholds.

    Returns:
        str: Comma-separated level thresholds.

    Examples:
        ```python
        heat_legend()
        ```
    """
    return "; ".join(
        f"**{level}**: {HEAT_DESCRIPTIONS[level]}" for level, _ in HEAT_THRESHOLDS
    )


def render_validation_report(
    *,
    errors: list[str],
    warnings: list[str],
    checked_entries: int,
    changed: list[dict[str, str]] | None = None,
    base_ref: str | None = None,
) -> str:
    """Render a Markdown validation report for local use and PR comments.

    Args:
        errors: Blocking validation errors.
        warnings: Non-blocking warnings.
        checked_entries: Number of entries checked.
        changed: Changed entry summaries with ``path``, ``status``, and ``message`` keys.
        base_ref: Base branch or commit used to compute changes, when known.

    Returns:
        str: Markdown report ending with a newline.

    Examples:
        ```python
        render_validation_report(errors=[], warnings=[], checked_entries=10)
        ```
    """
    lines = [
        "## Awesome RUA Papers validation",
        "",
        f"**Status:** {'✅ passed' if not errors else '❌ failed'} "
        f"({checked_entries} entries checked{', base ' + base_ref if base_ref else ''})",
        "",
    ]
    if changed:
        lines.extend(
            [
                "### Changed entries",
                "",
                "| Entry file | Status | Details |",
                "| --- | --- | --- |",
            ]
        )
        for item in changed:
            lines.append(
                f"| `{escape_cell(item['path'])}` | {escape_cell(item['status'])} | "
                f"{escape_cell(item['message'])} |"
            )
        lines.append("")
    if errors:
        lines.extend(["### Blocking errors", ""])
        lines.extend(f"- {escape_cell(message)}" for message in errors[:50])
        if len(errors) > 50:
            lines.append(f"- …and {len(errors) - 50} more.")
        lines.append("")
    if warnings:
        lines.extend(["### Warnings", ""])
        lines.extend(f"- {escape_cell(message)}" for message in warnings[:50])
        if len(warnings) > 50:
            lines.append(f"- …and {len(warnings) - 50} more.")
        lines.append("")
    if not errors:
        lines.extend(
            [
                "### Next steps",
                "",
                "- Edit the YAML entry files only; generated files are rebuilt by the bot.",
                "- Keep `tldr` to one neutral sentence ending with a period.",
                "- Add missing tags in `data/taxonomy.yml` first if a tag is unknown.",
                "- Metrics (citations and social heat) are refreshed automatically after merge.",
                "",
            ]
        )
    return "\n".join(lines)
