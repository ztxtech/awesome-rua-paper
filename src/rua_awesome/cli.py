"""Command-line interface for building, validating, querying, and updating data."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from .build import build_all, load_repository
from .config import DEFAULT_ROOT, RepoPaths
from .models import ID_PATTERN, SOURCE_TYPES, ValidationError, slugify
from .render import (
    escape_cell,
    escape_link_target,
    format_citations,
    render_validation_report,
)
from .taxonomy import load_taxonomy
from .validate import report_to_dict, validate_repository

DEFAULT_VENUE_TYPE = {
    "journal": "preprint",
    "conference": "conference",
    "blog": "blog",
    "social": "social",
    "video": "video",
}
DEFAULT_KIND = {
    "journal": "paper",
    "conference": "paper",
    "blog": "blog",
    "social": "post",
    "video": "video",
}
DEFAULT_VENUE = {
    "journal": "arXiv",
    "conference": "Conference",
    "blog": "Blog",
    "social": "Social media",
    "video": "Video platform",
}
_HYPHENATED_TERM = re.compile(r'(?<![\w"-])\w+(?:-\w+)+(?![\w"-])')


def resolve_root(value: str | None) -> Path:
    """Resolve the repository root from a CLI argument or the current directory.

    Args:
        value: User-supplied ``--root`` path; ``None`` probes the current directory,
            then the package repository root.

    Returns:
        Path: Absolute repository root.

    Examples:
        ```python
        resolve_root(None)
        ```
    """
    if value:
        return Path(value).resolve()
    cwd = Path.cwd()
    if (cwd / "data" / "taxonomy.yml").exists():
        return cwd
    return DEFAULT_ROOT


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level argparse parser and subcommands.

    Returns:
        argparse.ArgumentParser: Configured parser.

    Examples:
        ```python
        parser = build_parser()
        parser.parse_args(["stats"])
        ```
    """
    parser = argparse.ArgumentParser(
        prog="rua-awesome",
        description="Build, validate, query, and refresh the Awesome RUA Papers dataset.",
    )
    parser.add_argument("--root", help="Repository root (defaults to the current directory).")
    parser.add_argument("--version", action="version", version="rua-awesome 0.1.0")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser(
        "build",
        help="Validate data and rebuild SQLite, exports, README, tags, and website pages.",
    )

    validate_parser = subparsers.add_parser(
        "validate", help="Validate entries and metrics; optionally emit a PR report."
    )
    validate_parser.add_argument(
        "--check-urls",
        action="store_true",
        help="Issue HTTP requests for every entry URL and warn on failures.",
    )
    validate_parser.add_argument("--report", help="Write the Markdown report to this path.")
    validate_parser.add_argument("--labels", help="Write suggested PR labels as JSON to this path.")
    validate_parser.add_argument("--json", action="store_true", help="Print report JSON to stdout.")
    validate_parser.add_argument("--base-ref", help="Base git ref for changed-file detection.")
    validate_parser.add_argument(
        "--changed",
        action="append",
        default=None,
        help="Explicit changed file path (repeatable); disables git detection.",
    )
    validate_parser.add_argument(
        "--url-timeout", type=float, default=10.0, help="Per-request URL timeout in seconds."
    )

    subparsers.add_parser("stats", help="Print dataset statistics from YAML sources.")

    query_parser = subparsers.add_parser("query", help="Query the built SQLite database.")
    query_parser.add_argument("--source", choices=SOURCE_TYPES, help="Filter by source type.")
    query_parser.add_argument("--tag", help="Filter by full tag ID such as topic/manipulation.")
    query_parser.add_argument("--venue-type", help="Filter by venue_type such as preprint.")
    query_parser.add_argument("--featured", action="store_true", help="Only featured entries.")
    query_parser.add_argument("--search", help="FTS5 search across title, TLDR, venue, authors, tags.")
    query_parser.add_argument(
        "--sort",
        choices=("date", "citations", "heat", "title"),
        default="date",
        help="Sort order; defaults to date.",
    )
    query_parser.add_argument("--limit", type=int, default=20, help="Maximum rows; defaults to 20.")
    query_parser.add_argument("--json", action="store_true", help="Print rows as JSON.")

    new_parser = subparsers.add_parser("new", help="Create a draft entry YAML file from templates.")
    new_parser.add_argument("--source-type", choices=SOURCE_TYPES, required=True)
    new_parser.add_argument("--title", required=True)
    new_parser.add_argument("--url", required=True)
    new_parser.add_argument("--id", dest="entry_id", help="Override the slug generated from the title.")
    new_parser.add_argument("--date", default=date.today().isoformat(), help="YYYY-MM-DD release date.")
    new_parser.add_argument("--authors", nargs="+", default=["Anonymous"], help="Author names.")
    new_parser.add_argument("--venue", help="Venue, blog, channel, or platform name.")
    new_parser.add_argument("--venue-type", help="Override venue_type.")
    new_parser.add_argument("--tldr", help="One-sentence summary ending with a period.")
    new_parser.add_argument("--tags", nargs="*", default=[], help="Namespaced tags.")
    new_parser.add_argument("--featured", action="store_true", help="Mark the entry as featured.")
    new_parser.add_argument("--output", help="Override the destination YAML path.")

    refresh_parser = subparsers.add_parser(
        "refresh", help="Refresh citations and social metrics, then rebuild artifacts."
    )
    refresh_parser.add_argument("--only", action="append", help="Entry id to refresh (repeatable).")
    refresh_parser.add_argument(
        "--offline", action="store_true", help="Skip network calls and only rebuild artifacts."
    )
    refresh_parser.add_argument("--max-workers", type=int, default=4, help="Concurrent fetcher threads.")
    refresh_parser.add_argument("--no-build", action="store_true", help="Skip build after refreshing.")

    discover_parser = subparsers.add_parser(
        "discover", help="Discover new arXiv entries and write draft YAML files."
    )
    discover_parser.add_argument("--days", type=int, default=14, help="Look back window in days.")
    discover_parser.add_argument("--limit", type=int, default=25, help="Maximum new entries.")
    discover_parser.add_argument("--dry-run", action="store_true", help="Print results without writing.")
    discover_parser.add_argument("--no-build", action="store_true", help="Skip build after discovery.")
    return parser


def command_build(root: Path) -> int:
    """Run the build command.

    Args:
        root: Repository root directory.

    Returns:
        int: Process exit code (0 success, 1 validation failure).

    Examples:
        ```python
        command_build(Path("."))
        ```
    """
    try:
        result = build_all(root)
    except ValidationError as exc:
        for message in exc.errors:
            print(f"error: {message}", file=sys.stderr)
        return 1
    for warning in result.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    stats = result.stats
    counts = ", ".join(f"{key}={value}" for key, value in stats["by_source_type"].items())
    print(f"Built {stats['total_entries']} entries ({counts}).")
    print(f"SQLite: {result.paths.db_path}")
    print(f"README: {result.paths.readme_path}")
    print(f"Exports: {result.paths.exports_dir}")
    return 0


def command_validate(root: Path, args: argparse.Namespace) -> int:
    """Run the validate command and optionally write report and labels.

    Args:
        root: Repository root directory.
        args: Parsed argparse namespace with validation flags.

    Returns:
        int: Process exit code (0 valid, 1 errors).

    Examples:
        ```python
        command_validate(Path("."), args)
        ```
    """
    changed = args.changed
    report = validate_repository(
        root,
        check_urls=bool(args.check_urls),
        timeout=float(args.url_timeout),
        changed_files=changed,
        base_ref=args.base_ref,
    )
    markdown = render_validation_report(
        errors=report.errors,
        warnings=report.warnings,
        checked_entries=report.checked_entries,
        changed=report.changed,
        base_ref=report.base_ref,
    )
    if args.report:
        Path(args.report).write_text(markdown + "\n", encoding="utf-8")
    if args.labels:
        Path(args.labels).write_text(json.dumps(report.labels, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(report_to_dict(report), ensure_ascii=False, indent=2))
    else:
        print(markdown)
    return 1 if report.errors else 0


def command_stats(root: Path) -> int:
    """Run the stats command from YAML sources.

    Args:
        root: Repository root directory.

    Returns:
        int: Process exit code.

    Examples:
        ```python
        command_stats(Path("."))
        ```
    """
    from .build import build_stats

    try:
        state = load_repository(root, strict_heat=False)
    except ValidationError as exc:
        for message in exc.errors:
            print(f"error: {message}", file=sys.stderr)
        return 1
    stats = build_stats(
        state.entries,
        state.records,
        state.taxonomy,
        generated_at="on-demand",
        missing_metrics=state.missing_metrics,
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    if state.errors:
        for message in state.errors:
            print(f"warning: {message}", file=sys.stderr)
    return 0


def query_rows(
    db_path: Path,
    *,
    source: str | None,
    tag: str | None,
    venue_type: str | None,
    featured: bool,
    search: str | None,
    sort: str,
    limit: int,
) -> list[dict[str, Any]]:
    """Query entries from the SQLite database with optional filters.

    Args:
        db_path: Path to ``data/rua.sqlite``.
        source: Source type filter; ``None`` skips filtering.
        tag: Full tag ID filter; ``None`` skips filtering.
        venue_type: Venue type filter; ``None`` skips filtering.
        featured: Whether to return only featured entries; ``True`` filters, ``False``
            leaves all entries eligible.
        search: FTS5 query string; bare hyphenated words are treated as quoted
            phrases, while quoted phrases and operators are preserved. ``None``
            skips full-text search.
        sort: One of ``date``, ``citations``, ``heat``, or ``title``.
        limit: Maximum number of rows to return; values below 1 become 1.

    Returns:
        list[dict[str, Any]]: Matching rows with parsed JSON fields.

    Raises:
        sqlite3.OperationalError: If the FTS5 search expression is invalid or the
            database cannot be queried.

    Examples:
        ```python
        query_rows(Path("data/rua.sqlite"), source="journal", tag=None, venue_type=None,
                   featured=False, search=None, sort="citations", limit=5)
        ```
    """
    connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        if search:
            try:
                connection.execute("SELECT 1 FROM entries_fts LIMIT 1")
            except sqlite3.OperationalError:
                pass
        clauses: list[str] = []
        params: list[Any] = []
        join = ""
        if tag:
            join = "JOIN entry_tags et ON et.entry_id = e.id AND et.tag_id = ?"
            params.append(tag)
        if search:
            join += " JOIN entries_fts fts ON fts.id = e.id AND entries_fts MATCH ?" if False else ""
        if source:
            clauses.append("e.source_type = ?")
            params.append(source)
        if venue_type:
            clauses.append("e.venue_type = ?")
            params.append(venue_type)
        if featured:
            clauses.append("e.featured = 1")
        if search:
            clause = "e.id IN (SELECT id FROM entries_fts WHERE entries_fts MATCH ?)"
            clauses.append(clause)
            params.append(_prepare_fts_query(search))
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        order = {
            "date": "e.date DESC, e.title ASC",
            "citations": "e.citation_count DESC, e.date DESC",
            "heat": "e.heat_score DESC, e.citation_count DESC",
            "title": "e.title COLLATE NOCASE ASC",
        }[sort]
        sql = (
            "SELECT e.id, e.source_type, e.kind, e.title, e.authors, e.date, e.venue, "
            "e.venue_type, e.url, e.tldr, e.tags, e.citation_count, e.heat_score, e.heat_level, "
            "e.featured FROM entries e " + join + where + f" ORDER BY {order} LIMIT ?"
        )
        params.append(max(int(limit), 1))
        rows = connection.execute(sql, params).fetchall()
    finally:
        connection.close()
    result: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["authors"] = json.loads(item["authors"])
        item["tags"] = json.loads(item["tags"])
        item["featured"] = bool(item["featured"])
        result.append(item)
    return result


def _prepare_fts_query(search: str) -> str:
    """Quote bare hyphenated terms while preserving FTS5 syntax elsewhere.

    Args:
        search: Raw FTS5 query string supplied through ``query --search``.

    Returns:
        str: Query with unquoted hyphenated words wrapped in double quotes.
            Existing quoted phrases and malformed expressions are left unchanged
            for SQLite FTS5 to parse and report errors on.

    Examples:
        ```python
        _prepare_fts_query("full-duplex OR robot-use")
        # '"full-duplex" OR "robot-use"'
        _prepare_fts_query('"full-duplex" title:robot-use')
        # '"full-duplex" title:"robot-use"'
        ```
    """
    parts: list[str] = []
    index = 0
    while index < len(search):
        if search[index] == '"':
            quote_start = index
            index += 1
            while index < len(search):
                if search[index] == '"':
                    if index + 1 < len(search) and search[index + 1] == '"':
                        index += 2
                        continue
                    index += 1
                    break
                index += 1
            parts.append(search[quote_start:index])
            continue
        plain_start = index
        while index < len(search) and search[index] != '"':
            index += 1
        left = '"' if plain_start > 0 and search[plain_start - 1] == '"' else ""
        right = '"' if index < len(search) and search[index] == '"' else ""
        plain = left + search[plain_start:index] + right
        transformed = _HYPHENATED_TERM.sub(r'"\g<0>"', plain)
        if left:
            transformed = transformed[1:]
        if right:
            transformed = transformed[:-1]
        parts.append(transformed)
    return "".join(parts)


def command_query(root: Path, args: argparse.Namespace) -> int:
    """Run the query command against the SQLite database.

    Args:
        root: Repository root directory.
        args: Parsed argparse namespace with query filters.

    Returns:
        int: Process exit code (0 success, 1 missing database or failed search).

    Examples:
        ```python
        command_query(Path("."), args)
        ```
    """
    paths = RepoPaths.from_root(root)
    if not paths.db_path.exists():
        print("error: data/rua.sqlite not found; run `rua-awesome build` first.", file=sys.stderr)
        return 1
    try:
        rows = query_rows(
            paths.db_path,
            source=args.source,
            tag=args.tag,
            venue_type=args.venue_type,
            featured=bool(args.featured),
            search=args.search,
            sort=args.sort,
            limit=args.limit,
        )
    except sqlite3.OperationalError as exc:
        if args.search:
            print(f"error: invalid search query: {exc}", file=sys.stderr)
        else:
            print(f"error: query failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print("No matching entries.")
        return 0
    print("| Date | Title | Source | Venue | Citations | Heat | Tags |")
    print("| --- | --- | --- | --- | ---: | ---: | --- |")
    for row in rows:
        tags = " ".join(f"`{tag.split('/', 1)[-1]}`" for tag in row["tags"][:5])
        print(
            f"| {row['date']} | [{escape_cell(row['title'])}]({escape_link_target(row['url'])}) | "
            f"{row['source_type']} | {escape_cell(row['venue'])} | "
            f"{format_citations(row['citation_count'])} | {row['heat_score']:.1f} | {tags} |"
        )
    return 0


def command_new(root: Path, args: argparse.Namespace) -> int:
    """Create a new draft entry YAML file.

    Args:
        root: Repository root directory.
        args: Parsed argparse namespace with entry fields.

    Returns:
        int: Process exit code (0 success, 1 validation, duplicate, or path error).

    Examples:
        ```python
        command_new(Path("."), args)
        ```
    """
    if args.entry_id is not None:
        entry_id = args.entry_id
        if not (3 <= len(entry_id) <= 80 and ID_PATTERN.fullmatch(entry_id)):
            print(
                "error: --id must be 3-80 characters matching "
                "^[a-z0-9]+(?:-[a-z0-9]+)*$ (lowercase letters, digits, and single hyphens).",
                file=sys.stderr,
            )
            return 1
    else:
        entry_id = slugify(args.title)
        if not entry_id:
            print("error: could not derive an id; pass --id.", file=sys.stderr)
            return 1
    paths = RepoPaths.from_root(root)
    candidate = (
        Path(args.output)
        if args.output
        else paths.entries_dir / args.source_type / f"{entry_id}.yml"
    )
    if not candidate.is_absolute():
        candidate = paths.root / candidate
    try:
        destination = candidate.resolve()
        relative_destination = destination.relative_to(paths.root)
    except (OSError, RuntimeError, ValueError):
        print(
            f"error: --output must resolve inside the repository root {paths.root}: "
            f"{args.output or candidate}",
            file=sys.stderr,
        )
        return 1
    if destination.exists():
        print(f"error: entry file already exists: {destination}", file=sys.stderr)
        return 1
    tldr = args.tldr or (
        f"Draft entry for {args.title.rstrip('.')}; replace this TLDR with one neutral sentence."
    )
    try:
        taxonomy = load_taxonomy(paths.taxonomy_path)
    except ValidationError as exc:
        for message in exc.errors:
            print(f"error: {message}", file=sys.stderr)
        return 1
    tags = list(args.tags) or ["topic/robot-use-agents"]
    unknown = [tag for tag in tags if tag not in taxonomy.tag_ids]
    if unknown:
        print(f"error: unknown tag(s): {', '.join(unknown)}", file=sys.stderr)
        return 1
    entry = {
        "id": entry_id,
        "source_type": args.source_type,
        "kind": DEFAULT_KIND[args.source_type],
        "title": args.title,
        "authors": list(args.authors),
        "date": args.date,
        "venue": args.venue or DEFAULT_VENUE[args.source_type],
        "venue_type": args.venue_type or DEFAULT_VENUE_TYPE[args.source_type],
        "url": args.url,
        "tldr": tldr,
        "tags": tags,
        "links": {},
        "language": "en",
        "featured": bool(args.featured),
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        yaml.safe_dump(entry, sort_keys=False, allow_unicode=True, width=100),
        encoding="utf-8",
    )
    print(f"Created {relative_destination}")
    print(
        "Next: edit the file (tldr, tags, authors, venue, links), then run "
        "`python -m rua_awesome validate` and `python -m rua_awesome build`."
    )
    return 0


def command_refresh(root: Path, args: argparse.Namespace) -> int:
    """Refresh citations and social metrics, then rebuild artifacts.

    Args:
        root: Repository root directory.
        args: Parsed argparse namespace with refresh options.

    Returns:
        int: Process exit code.

    Examples:
        ```python
        command_refresh(Path("."), args)
        ```
    """
    from .crawlers.metrics import refresh_metrics

    try:
        summary = refresh_metrics(
            root,
            only=list(args.only) if args.only else None,
            offline=bool(args.offline),
            max_workers=int(args.max_workers),
        )
    except ValidationError as exc:
        for message in exc.errors:
            print(f"error: {message}", file=sys.stderr)
        return 1
    if args.offline:
        print("Offline mode: skipped network fetches.")
    else:
        print(
            f"Refreshed metrics: updated={summary.get('updated', 0)}, "
            f"failed={summary.get('failed', 0)}, signals={summary.get('signals', 0)}."
        )
    for error in summary.get("errors", [])[:20]:
        print(f"warning: {error}", file=sys.stderr)
    if args.no_build:
        return 0
    return command_build(root)


def command_discover(root: Path, args: argparse.Namespace) -> int:
    """Discover new arXiv entries and optionally rebuild artifacts.

    Args:
        root: Repository root directory.
        args: Parsed argparse namespace with discovery options.

    Returns:
        int: Process exit code.

    Examples:
        ```python
        command_discover(Path("."), args)
        ```
    """
    from .crawlers.discover import discover

    summary = discover(
        root,
        days=int(args.days),
        limit=int(args.limit),
        dry_run=bool(args.dry_run),
    )
    created = summary.get("created", [])
    print(f"Discovered {len(created)} new candidate entries.")
    for entry_id in created:
        print(f"  + {entry_id}")
    if args.dry_run:
        return 0
    if not created:
        return 0
    if args.no_build:
        return 0
    return command_build(root)


def main(argv: list[str] | None = None) -> int:
    """Run the CLI entry point.

    Args:
        argv: Argument list; ``None`` uses ``sys.argv[1:]``.

    Returns:
        int: Process exit code.

    Examples:
        ```python
        main(["stats"])
        ```
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    root = resolve_root(args.root)
    if args.command == "build":
        return command_build(root)
    if args.command == "validate":
        return command_validate(root, args)
    if args.command == "stats":
        return command_stats(root)
    if args.command == "query":
        return command_query(root, args)
    if args.command == "new":
        return command_new(root, args)
    if args.command == "refresh":
        return command_refresh(root, args)
    if args.command == "discover":
        return command_discover(root, args)
    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
