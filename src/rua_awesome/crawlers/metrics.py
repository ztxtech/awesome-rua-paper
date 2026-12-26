"""Refresh citation, social-authority, and heat data for curated entries."""

from __future__ import annotations

import copy
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any

import requests

from .. import build, metrics
from ..atomic import repository_lock
from ..config import RepoPaths
from ..heat import WEIGHT_BY_SIGNAL, compute_heat
from ..metrics import CITATION_SOURCE_PRIORITY
from ..models import Entry, ValidationError
from ..taxonomy import load_taxonomy
from . import bilibili, citations, github, hackernews, huggingface, reddit, x, youtube
from .http import build_session

SOCIAL_MODULES = {
    "github": github,
    "hacker_news": hackernews,
    "reddit": reddit,
    "x": x,
    "youtube": youtube,
    "bilibili": bilibili,
    "huggingface": huggingface,
}
SOCIAL_FETCHER_NAMES = {
    "github": "fetch_github",
    "hacker_news": "fetch_hackernews",
    "reddit": "fetch_reddit",
    "x": "fetch_x",
    "youtube": "fetch_youtube",
    "bilibili": "fetch_bilibili",
    "huggingface": "fetch_huggingface",
}
SIGNAL_ORDER = {pair: index for index, pair in enumerate(WEIGHT_BY_SIGNAL)}


def _should_replace_citation(current_source: str, fetched_source: str) -> bool:
    """Return whether a fetched citation can replace the stored citation.

    Manual corrections are immutable. Automated sources may replace the current
    value only with an equal or higher-priority source.

    Args:
        current_source: Citation source currently stored for the entry.
        fetched_source: Citation source returned by the latest refresh.

    Returns:
        bool: ``True`` when the fetched citation should replace the stored value.

    Examples:
        ```python
        _should_replace_citation("semantic_scholar", "crossref")  # False
        ```
    """
    if current_source == "manual":
        return False
    current_priority = CITATION_SOURCE_PRIORITY.get(current_source, 0)
    fetched_priority = CITATION_SOURCE_PRIORITY.get(fetched_source, -1)
    return fetched_priority >= current_priority


def _signal_sort_key(pair: tuple[str, str]) -> tuple[int, tuple[str, str]]:
    """Rank a signal pair by the fixed heat-weight order.

    Args:
        pair: Source and metric identifiers.

    Returns:
        tuple[int, tuple[str, str]]: Stable rank followed by the original pair.

    Examples:
        ```python
        key = _signal_sort_key(("github", "stars"))
        ```
    """
    return (SIGNAL_ORDER.get(pair, len(SIGNAL_ORDER)), pair)


def _sort_signals(signals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate signals and sort by the fixed heat-weight order.

    Args:
        signals: Raw signal mappings already validated by the metrics loader.

    Returns:
        list[dict[str, Any]]: Signals with one entry per source/metric pair.

    Examples:
        ```python
        ordered = _sort_signals([])
        ```
    """
    by_pair: dict[tuple[str, str], dict[str, Any]] = {}
    for signal in signals:
        pair = (str(signal.get("source", "")), str(signal.get("metric", "")))
        by_pair[pair] = dict(signal)
    return [
        by_pair[pair]
        for pair in sorted(by_pair, key=_signal_sort_key)
    ]


def _merge_source_signals(
    existing: list[dict[str, Any]],
    fetched: list[dict[str, Any]],
    source: str,
) -> list[dict[str, Any]]:
    """Replace one source's signals while preserving all other source values.

    Args:
        existing: Current stored signals.
        fetched: Newly fetched signals.
        source: Source identifier such as ``github``.

    Returns:
        list[dict[str, Any]]: Merged signals in deterministic order. Existing values
            are retained when ``fetched`` is empty.

    Examples:
        ```python
        merged = _merge_source_signals([], [], "github")
        ```
    """
    kept = [dict(signal) for signal in existing if signal.get("source") != source]
    if fetched:
        kept.extend(dict(signal) for signal in fetched if signal.get("source") == source)
    else:
        kept.extend(
            dict(signal) for signal in existing if signal.get("source") == source
        )
    return _sort_signals(kept)


def _fetch_entry_social(
    entry: Entry,
    *,
    session: requests.Session,
    collected_at: str,
) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    """Fetch every social source for one entry without aborting on one failure.

    Args:
        entry: Entry whose linked platforms should be queried.
        session: Shared HTTP session.
        collected_at: ISO timestamp stored on fetched signals.

    Returns:
        tuple[dict[str, list[dict[str, Any]]], list[str]]: Successful signals grouped
            by source and human-readable source failures.

    Examples:
        ```python
        fetched, errors = _fetch_entry_social(
            entry, session=build_session(), collected_at="2026-12-16T00:00:00Z"
        )
        ```
    """
    fetched: dict[str, list[dict[str, Any]]] = {}
    errors: list[str] = []
    for source, module in SOCIAL_MODULES.items():
        fetcher = getattr(module, SOCIAL_FETCHER_NAMES[source])
        try:
            signals = fetcher(entry, session=session, collected_at=collected_at)
        except Exception as exc:
            errors.append(f"{entry.id}: {source} fetch failed: {exc}")
            continue
        if signals:
            fetched[source] = signals
    return fetched, errors


def _target_entries(
    entries: list[Entry],
    only: list[str] | None,
) -> tuple[list[Entry], list[str]]:
    """Resolve requested entry ids and report unknown ids separately.

    Args:
        entries: All validated curated entries.
        only: Requested ids; ``None`` selects every entry, while a list limits the
            refresh to matching ids.

    Returns:
        tuple[list[Entry], list[str]]: Targets in repository order and unknown-id
            error messages.

    Examples:
        ```python
        targets, errors = _target_entries(entries, None)
        ```
    """
    if only is None:
        return list(entries), []
    requested = set(only)
    known_ids = {entry.id for entry in entries}
    errors = [
        f"Unknown entry id: {entry_id}"
        for entry_id in dict.fromkeys(only)
        if entry_id not in known_ids
    ]
    return [entry for entry in entries if entry.id in requested], errors


def _validate_records(records: dict[str, metrics.MetricsRecord]) -> None:
    """Verify that every outgoing record satisfies strict heat validation.

    Args:
        records: Complete metrics records that will be saved.

    Returns:
        None: Raises before writing invalid output.

    Raises:
        ValidationError: If any record contains invalid values or stale heat.

    Examples:
        ```python
        _validate_records(record_map)
        ```
    """
    errors: list[str] = []
    for entry_id in sorted(records):
        _, record_errors = metrics.validate_metrics_record(
            entry_id,
            records[entry_id].to_dict(),
            strict_heat=True,
        )
        errors.extend(record_errors)
    if errors:
        raise ValidationError(
            ["Refreshed metrics failed strict validation."] + errors
        )


def _apply_heat(
    record: metrics.MetricsRecord,
    *,
    today: str,
    refresh_dates: bool,
    refresh_citation_date: bool,
) -> None:
    """Recompute heat and optionally stamp the processed record dates.

    Args:
        record: Metrics record to update in place.
        today: UTC date used for processed record timestamps.
        refresh_dates: ``True`` stamps today's date on the processed record; ``False``
            preserves existing timestamps while still correcting stale heat.
        refresh_citation_date: ``True`` stamps a successful citation refresh date;
            ``False`` preserves the date of the previously stored citation result.

    Returns:
        None: Updates the record in place.

    Examples:
        ```python
        _apply_heat(
            record,
            today="2026-12-16",
            refresh_dates=True,
            refresh_citation_date=True,
        )
        ```
    """
    heat = compute_heat(record.citations, record.signals)
    record.heat_score = heat["score"]
    record.heat_level = heat["level"]
    if refresh_dates:
        record.heat_updated_at = today
        record.updated_at = today
    if refresh_citation_date:
        record.citation_updated_at = today


def refresh_metrics(
    root: Path | str,
    *,
    only: list[str] | None = None,
    offline: bool = False,
    max_workers: int = 4,
) -> dict[str, Any]:
    """Refresh stored citations, social signals, and heat for curated entries.

    Args:
        root: Repository root directory.
        only: Entry ids to process; ``None`` processes every curated entry.
        offline: ``True`` skips all network calls and preserves stored counts and
            signals; ``False`` fetches them. Defaults to ``False``.
        max_workers: Maximum social-fetcher worker threads; values below 1 become 1.
            Defaults to ``4``.

    Returns:
        dict[str, Any]: Summary with ``updated``, ``failed``, ``signals``, and
            ``errors`` fields.

    Raises:
        ValidationError: If ``data/metrics.yml`` is malformed or refreshed output cannot
            pass strict heat validation, or if a refresh target changed after its
            initial snapshot was loaded.

    Examples:
        ```python
        summary = refresh_metrics(".", only=["example-entry"], offline=True)
        ```
    """
    paths = RepoPaths.from_root(root)
    taxonomy = load_taxonomy(paths.taxonomy_path)
    entries, _, _ = build.load_entries(paths, taxonomy)
    try:
        loaded = metrics.load_metrics(paths.metrics_path, strict_heat=False)
    except ValidationError as exc:
        raise ValidationError(
            [
                message
                if message.startswith("data/metrics.yml:")
                else f"data/metrics.yml: {message}"
                for message in exc.errors
            ]
        ) from exc

    targets, errors = _target_entries(entries, only)
    target_ids = {entry.id for entry in targets}
    today = metrics.today_utc()
    generated_at = metrics.now_utc()
    target_records: dict[str, metrics.MetricsRecord] = {}
    baseline_records: dict[str, dict[str, Any] | None] = {}
    for entry in targets:
        current = loaded.entries.get(entry.id)
        baseline_records[entry.id] = (
            copy.deepcopy(current.to_dict()) if current is not None else None
        )
        target_records[entry.id] = (
            copy.deepcopy(current) if current is not None else metrics.default_record(today)
        )

    failed = 0
    citation_refreshed: set[str] = set()
    if not offline:
        session = build_session()
        try:
            citation_entries = [
                entry
                for entry in targets
                if target_records[entry.id].citation_source != "manual"
                and (entry.arxiv or entry.doi)
            ]
            citation_results, citation_errors = citations.fetch_citations(
                citation_entries,
                session=session,
                updated_at=today,
            )
            errors.extend(citation_errors)
            failed += len(citation_errors)
            for entry in targets:
                record = target_records[entry.id]
                result = citation_results.get(entry.id)
                if result is None or record.citation_source == "manual":
                    continue
                count = result.get("count")
                source = result.get("source")
                if (
                    isinstance(count, int)
                    and not isinstance(count, bool)
                    and count >= 0
                    and isinstance(source, str)
                    and _should_replace_citation(record.citation_source, source)
                ):
                    record.citations = count
                    record.citation_source = source
                    citation_refreshed.add(entry.id)

            collected_at = metrics.now_utc()
            worker_count = max(int(max_workers), 1)
            if targets:
                fetch_for_entry = partial(
                    _fetch_entry_social,
                    session=session,
                    collected_at=collected_at,
                )
                with ThreadPoolExecutor(max_workers=worker_count) as executor:
                    fetched_values = list(
                        executor.map(
                            fetch_for_entry,
                            targets,
                        )
                    )
            else:
                fetched_values = []
            for entry, (fetched, social_errors) in zip(
                targets, fetched_values, strict=True
            ):
                record = target_records[entry.id]
                for source, signals in fetched.items():
                    record.signals = _merge_source_signals(
                        record.signals, signals, source
                    )
                errors.extend(social_errors)
                failed += len(social_errors)
        finally:
            session.close()

    with repository_lock(paths.root):
        try:
            latest = metrics.load_metrics(paths.metrics_path, strict_heat=False)
        except ValidationError as exc:
            raise ValidationError(
                [
                    "Metrics refresh conflict: data/metrics.yml changed while the "
                    "refresh was running."
                ]
                + exc.errors
            ) from exc

        conflicts: list[str] = []
        for entry_id, baseline in baseline_records.items():
            current = latest.entries.get(entry_id)
            current_state = None if current is None else current.to_dict()
            if current_state != baseline:
                conflicts.append(f"{entry_id}: metrics changed after refresh loaded its snapshot.")
        if conflicts:
            raise ValidationError(
                [
                    "Metrics refresh conflict: target entries changed while the refresh "
                    "was running; refusing to overwrite them."
                ]
                + conflicts
            )

        merged_records = dict(latest.entries)
        merged_records.update(target_records)
        for entry_id, record in merged_records.items():
            _apply_heat(
                record,
                today=today,
                refresh_dates=entry_id in target_ids,
                refresh_citation_date=entry_id in citation_refreshed,
            )

        _validate_records(merged_records)
        metrics.save_metrics(
            paths.metrics_path,
            metrics.MetricsFile(
                schema_version=1,
                generated_at=generated_at,
                entries=merged_records,
                source_digest=latest.source_digest,
            ),
        )
    return {
        "updated": len(targets),
        "failed": failed,
        "signals": sum(len(record.signals) for record in merged_records.values()),
        "errors": errors,
    }
