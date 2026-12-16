"""Batch citation fetching from Semantic Scholar, OpenAlex, and Crossref."""

from __future__ import annotations

import os
import re
from collections import defaultdict
from typing import Any
from urllib.parse import quote, urlencode

import requests

from ..metrics import today_utc
from ..models import Entry
from .http import CrawlerError, request_json

SEMANTIC_SCHOLAR_BATCH_URL = (
    "https://api.semanticscholar.org/graph/v1/paper/batch"
    "?fields=title,citationCount,venue,year,externalIds"
)
OPENALEX_WORKS_URL = "https://api.openalex.org/works"
SEMANTIC_SCHOLAR_BATCH_SIZE = 500
OPENALEX_BATCH_SIZE = 50
ARXIV_VERSION_PATTERN = re.compile(r"v\d+$")


def normalize_doi(doi: str) -> str:
    """Normalize a DOI for API requests and response matching.

    Args:
        doi: Raw DOI or DOI URL.

    Returns:
        str: DOI without a resolver prefix or surrounding whitespace.

    Examples:
        ```python
        normalized = normalize_doi("https://doi.org/10.1000/Example")
        ```
    """
    value = doi.strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if value.casefold().startswith(prefix):
            value = value[len(prefix) :]
            break
    return value


def strip_arxiv_version(arxiv_id: str) -> str:
    """Remove a trailing arXiv version marker.

    Args:
        arxiv_id: arXiv identifier with or without a version suffix.

    Returns:
        str: Base arXiv identifier.

    Examples:
        ```python
        base_id = strip_arxiv_version("2610.12345v2")
        ```
    """
    return ARXIV_VERSION_PATTERN.sub("", arxiv_id.strip())


def build_citation_queries(entries: list[Entry]) -> dict[str, str]:
    """Build one Semantic Scholar query id per identifiable entry.

    Args:
        entries: Curated entries to query.

    Returns:
        dict[str, str]: Mapping from entry id to an ``ARXIV:`` or ``DOI:`` query id.

    Examples:
        ```python
        queries = build_citation_queries(entries)
        ```
    """
    queries: dict[str, str] = {}
    for entry in entries:
        if entry.arxiv:
            queries[entry.id] = f"ARXIV:{strip_arxiv_version(entry.arxiv)}"
        elif entry.doi:
            queries[entry.id] = f"DOI:{normalize_doi(entry.doi)}"
    return queries


def _citation_result(
    count: int,
    source: str,
    url: str,
    title: Any,
    updated_at: str,
) -> dict[str, Any]:
    """Build the common citation result mapping.

    Args:
        count: Non-negative citation count.
        source: Citation source identifier.
        url: Source page or API URL.
        title: Source title when available.
        updated_at: UTC date of the result.

    Returns:
        dict[str, Any]: Citation result with optional title.

    Examples:
        ```python
        result = _citation_result(3, "crossref", "https://doi.org/10.1/a", "Title", "2026-12-16")
        ```
    """
    result: dict[str, Any] = {
        "count": count,
        "source": source,
        "updated_at": updated_at,
        "url": url,
    }
    if isinstance(title, str) and title.strip():
        result["title"] = title.strip()
    return result


def parse_semantic_scholar_batch(
    payload: Any,
    query_ids: list[str],
    *,
    updated_at: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Map a Semantic Scholar batch response back to query ids.

    Args:
        payload: Decoded response list aligned with ``query_ids``.
        query_ids: Requested arXiv or DOI query ids.
        updated_at: UTC date for results; ``None`` uses today's UTC date.

    Returns:
        dict[str, dict[str, Any]]: Citation results keyed by query id; missing papers
            are omitted.

    Examples:
        ```python
        results = parse_semantic_scholar_batch(
            [{"citationCount": 4, "title": "Paper"}], ["ARXIV:2610.12345"]
        )
        ```
    """
    if not isinstance(payload, list):
        return {}
    stamp = updated_at or today_utc()
    results: dict[str, dict[str, Any]] = {}
    for query_id, item in zip(query_ids, payload, strict=False):
        if not isinstance(item, dict):
            continue
        count = item.get("citationCount")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            continue
        paper_id = item.get("paperId")
        url = (
            f"https://www.semanticscholar.org/paper/{paper_id}"
            if isinstance(paper_id, str) and paper_id
            else "https://www.semanticscholar.org/"
        )
        results[query_id] = _citation_result(
            count,
            "semantic_scholar",
            url,
            item.get("title"),
            stamp,
        )
    return results


def parse_openalex_results(
    payload: Any,
    *,
    updated_at: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Map OpenAlex works to normalized DOI keys.

    Args:
        payload: Decoded OpenAlex works-list response.
        updated_at: UTC date for results; ``None`` uses today's UTC date.

    Returns:
        dict[str, dict[str, Any]]: Citation results keyed by normalized DOI.

    Examples:
        ```python
        results = parse_openalex_results(
            {"results": [{"doi": "https://doi.org/10.1/a", "cited_by_count": 2}]}
        )
        ```
    """
    if not isinstance(payload, dict):
        return {}
    works = payload.get("results")
    if not isinstance(works, list):
        return {}
    stamp = updated_at or today_utc()
    results: dict[str, dict[str, Any]] = {}
    for work in works:
        if not isinstance(work, dict) or not isinstance(work.get("doi"), str):
            continue
        count = work.get("cited_by_count")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            continue
        doi = normalize_doi(work["doi"])
        url = f"https://doi.org/{doi}"
        results[doi.casefold()] = _citation_result(
            count,
            "openalex",
            url,
            work.get("title"),
            stamp,
        )
    return results


def parse_crossref_response(
    payload: Any,
    *,
    doi: str,
    updated_at: str | None = None,
) -> dict[str, Any] | None:
    """Map one Crossref work response to a citation result.

    Args:
        payload: Decoded Crossref ``works/{doi}`` response.
        doi: DOI requested from Crossref.
        updated_at: UTC date for the result; ``None`` uses today's UTC date.

    Returns:
        dict[str, Any] | None: Citation result when the cited-by count is valid.

    Examples:
        ```python
        result = parse_crossref_response(
            {"message": {"is-referenced-by-count": 7}}, doi="10.1/a"
        )
        ```
    """
    if not isinstance(payload, dict):
        return None
    message = payload.get("message")
    if not isinstance(message, dict):
        return None
    count = message.get("is-referenced-by-count")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        return None
    normalized = normalize_doi(doi)
    return _citation_result(
        count,
        "crossref",
        f"https://doi.org/{normalized}",
        message.get("title"),
        updated_at or today_utc(),
    )


def _fetch_openalex_fallback(
    entries: list[Entry],
    *,
    session: requests.Session | None,
    updated_at: str,
    api_key: str,
    errors: list[str],
) -> dict[str, dict[str, Any]]:
    """Fetch OpenAlex citation counts for DOI-bearing entries in batches.

    Args:
        entries: Entries still missing citation results.
        session: Reusable HTTP session; ``None`` creates a local session.
        updated_at: UTC date assigned to returned results.
        api_key: OpenAlex API key supplied through the environment.
        errors: Mutable error list that receives human-readable failures.

    Returns:
        dict[str, dict[str, Any]]: Citation results keyed by entry id.

    Examples:
        ```python
        results = _fetch_openalex_fallback(
            entries, session=None, updated_at="2026-12-16", api_key="key", errors=[]
        )
        ```
    """
    doi_entries = [entry for entry in entries if entry.doi]
    results: dict[str, dict[str, Any]] = {}
    for start in range(0, len(doi_entries), OPENALEX_BATCH_SIZE):
        chunk = doi_entries[start : start + OPENALEX_BATCH_SIZE]
        normalized = {
            normalize_doi(entry.doi or "").casefold(): entry.id for entry in chunk if entry.doi
        }
        if not normalized:
            continue
        filter_value = "|".join(f"doi:{normalize_doi(entry.doi or '')}" for entry in chunk)
        query = urlencode({"filter": filter_value, "per-page": 200, "api_key": api_key})
        try:
            payload = request_json(f"{OPENALEX_WORKS_URL}?{query}", session=session)
        except CrawlerError as exc:
            message = str(exc).replace(api_key, "***")
            errors.append(f"citations: OpenAlex fallback failed: {message}")
            continue
        for doi, result in parse_openalex_results(payload, updated_at=updated_at).items():
            entry_id = normalized.get(doi)
            if entry_id is not None:
                results[entry_id] = result
    return results


def _fetch_crossref_fallback(
    entries: list[Entry],
    *,
    session: requests.Session | None,
    updated_at: str,
    errors: list[str],
) -> dict[str, dict[str, Any]]:
    """Fetch Crossref citation counts for DOI-bearing entries.

    Args:
        entries: Entries still missing citation results.
        session: Reusable HTTP session; ``None`` creates a local session.
        updated_at: UTC date assigned to returned results.
        errors: Mutable error list that receives human-readable failures.

    Returns:
        dict[str, dict[str, Any]]: Citation results keyed by entry id.

    Examples:
        ```python
        results = _fetch_crossref_fallback(
            entries, session=None, updated_at="2026-12-16", errors=[]
        )
        ```
    """
    results: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if not entry.doi:
            continue
        doi = normalize_doi(entry.doi)
        try:
            payload = request_json(
                f"https://api.crossref.org/works/{quote(doi, safe='/')}",
                session=session,
            )
        except CrawlerError as exc:
            errors.append(f"{entry.id}: Crossref fallback failed: {exc}")
            continue
        result = parse_crossref_response(payload, doi=doi, updated_at=updated_at)
        if result is not None:
            results[entry.id] = result
    return results


def fetch_citations(
    entries: list[Entry],
    *,
    session: requests.Session | None = None,
    updated_at: str | None = None,
    sleep_func: Any = None,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Fetch citation results using Semantic Scholar with source fallbacks.

    Args:
        entries: Curated entries whose arXiv or DOI identifiers should be queried.
        session: Reusable HTTP session; ``None`` creates a local session.
        updated_at: UTC date assigned to results; ``None`` uses today's UTC date.
        sleep_func: Retry delay callable; ``None`` uses the HTTP helper default.

    Returns:
        tuple[dict[str, dict[str, Any]], list[str]]: Citation results keyed by entry
            id and human-readable fetch errors.

    Examples:
        ```python
        results, errors = fetch_citations(entries)
        ```
    """
    stamp = updated_at or today_utc()
    queries = build_citation_queries(entries)
    if not queries:
        return {}, []
    query_entries: dict[str, str] = {entry_id: query for entry_id, query in queries.items()}
    grouped: dict[str, list[str]] = defaultdict(list)
    for entry_id, query in query_entries.items():
        grouped[query].append(entry_id)
    unique_queries = list(grouped)
    results: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    api_key = os.environ.get("SEMANTIC_SCHOLAR_API_KEY")
    headers = {"x-api-key": api_key} if api_key else None
    request_options: dict[str, Any] = {"session": session, "headers": headers}
    if sleep_func is not None:
        request_options["sleep_func"] = sleep_func

    for start in range(0, len(unique_queries), SEMANTIC_SCHOLAR_BATCH_SIZE):
        chunk = unique_queries[start : start + SEMANTIC_SCHOLAR_BATCH_SIZE]
        try:
            payload = request_json(
                SEMANTIC_SCHOLAR_BATCH_URL,
                method="POST",
                payload={"ids": chunk},
                **request_options,
            )
        except CrawlerError as exc:
            errors.append(f"citations: Semantic Scholar batch failed: {exc}")
            continue
        parsed = parse_semantic_scholar_batch(payload, chunk, updated_at=stamp)
        for query_id, result in parsed.items():
            for entry_id in grouped.get(query_id, []):
                results[entry_id] = result

    missing = [entry for entry in entries if entry.id not in results]
    openalex_key = os.environ.get("OPENALEX_API_KEY")
    if openalex_key:
        results.update(
            _fetch_openalex_fallback(
                missing,
                session=session,
                updated_at=stamp,
                api_key=openalex_key,
                errors=errors,
            )
        )
    remaining = [entry for entry in entries if entry.id not in results and entry.doi]
    results.update(
        _fetch_crossref_fallback(
            remaining,
            session=session,
            updated_at=stamp,
            errors=errors,
        )
    )
    return results, errors
