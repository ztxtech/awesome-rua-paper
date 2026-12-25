"""Discover recent arXiv papers relevant to RUA and full-duplex systems."""

from __future__ import annotations

import html
import re
import time
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlencode

import requests
import yaml

from .. import build, metrics
from ..atomic import repository_lock
from ..config import RepoPaths
from ..models import (
    Entry,
    ValidationError,
    normalize_url,
    slugify,
    split_sentences,
    validate_entry,
)
from ..taxonomy import Taxonomy, load_taxonomy
from .http import CrawlerError, build_session, request_text

ARXIV_FEED_URL = "https://export.arxiv.org/api/query"
ARXIV_FALLBACK_URL = "http://export.arxiv.org/api/query"
ATOM_NS = "{http://www.w3.org/2005/Atom}"
ARXIV_VERSION_PATTERN = re.compile(r"v\d+$")
ARXIV_ID_PATTERN = re.compile(r"arxiv\.org/(?:abs|pdf)/([^?#]+)", re.IGNORECASE)
TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
ARXIV_QUERIES = (
    'all:"robot-use agent"',
    'all:"robot-use agents"',
    'all:"robot use agent"',
    'all:"robot use agents"',
    'all:"agentic robot"',
    'all:"agentic robots"',
    'all:"agentic robotics"',
    'all:"robot harness"',
    'all:"robot harnesses"',
    'all:"coding agent" AND all:robot',
    'all:"full-duplex" AND (all:robot OR all:"voice agent" OR all:omni OR all:interaction)',
)
RELEVANT_CATEGORIES = {
    "cs.RO",
    "cs.AI",
    "cs.CL",
    "cs.LG",
    "cs.HC",
    "cs.CV",
    "cs.SE",
    "eess.SY",
    "eess.AS",
}
RUA_PATTERNS = (
    re.compile(r"\brobot[\s-]+use[\s-]+agents?\b"),
    re.compile(r"\bagentic[\s-]+robots?\b"),
    re.compile(r"\bagentic[\s-]+robotics\b"),
    re.compile(r"\brobot[\s-]+harness(?:es)?\b"),
    re.compile(r"\brua\b"),
    re.compile(r"\brobots?\b.{0,80}\bagents?\b"),
    re.compile(r"\bagents?\b.{0,80}\brobots?\b"),
)
FULL_DUPLEX_PATTERN = re.compile(r"\bfull[\s-]+duplex\b")
FULL_DUPLEX_CONTEXT_PATTERN = re.compile(
    r"\b(?:robot|robotics|voice|omni|interaction|turn[-\s]?taking|"
    r"schedul\w*|streaming|asynchronous|real[-\s]?time)\b"
)
BASE_TLDR_LENGTH = 30
MAX_TLDR_LENGTH = 300
MAX_TITLE_LENGTH = 220


def _collapse_whitespace(text: str) -> str:
    """Collapse all runs of whitespace into single spaces.

    Args:
        text: Input text.

    Returns:
        str: Single-line text without leading or trailing whitespace.

    Examples:
        ```python
        cleaned = _collapse_whitespace("A  title")
        ```
    """
    return re.sub(r"\s+", " ", text).strip()


def strip_arxiv_version(arxiv_id: str) -> str:
    """Remove an arXiv version suffix from an identifier or URL path segment.

    Args:
        arxiv_id: Identifier such as ``2612.12345v2``.

    Returns:
        str: Base identifier without a trailing version.

    Examples:
        ```python
        base = strip_arxiv_version("2612.12345v2")
        ```
    """
    return ARXIV_VERSION_PATTERN.sub("", arxiv_id.strip())


def arxiv_id_from_url(url: str) -> str | None:
    """Extract a base arXiv identifier from an abs or PDF URL.

    Args:
        url: Candidate arXiv URL.

    Returns:
        str | None: Base identifier when the URL points to arXiv, otherwise ``None``.

    Examples:
        ```python
        arxiv_id = arxiv_id_from_url("https://arxiv.org/abs/2612.12345v2")
        ```
    """
    match = ARXIV_ID_PATTERN.search(url)
    if not match:
        return None
    raw = unquote(match.group(1)).rstrip("/").removesuffix(".pdf")
    return strip_arxiv_version(raw)


def parse_arxiv_feed(xml_text: str) -> list[dict[str, Any]]:
    """Parse an arXiv Atom feed into normalized paper mappings.

    Args:
        xml_text: Complete Atom XML response body.

    Returns:
        list[dict[str, Any]]: Papers with base id, title, summary, dates, authors,
            and category terms.

    Raises:
        ValueError: If the response is not parseable Atom XML.

    Examples:
        ```python
        papers = parse_arxiv_feed(atom_xml)
        ```
    """
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid arXiv Atom XML: {exc}") from exc
    papers: list[dict[str, Any]] = []
    for element in root.findall(f"{ATOM_NS}entry"):
        raw_id = element.findtext(f"{ATOM_NS}id", default="").strip()
        base_id = arxiv_id_from_url(raw_id) or strip_arxiv_version(raw_id.rsplit("/", 1)[-1])
        if not base_id:
            continue
        title = _collapse_whitespace(
            html.unescape(element.findtext(f"{ATOM_NS}title", default=""))
        )
        summary = _collapse_whitespace(element.findtext(f"{ATOM_NS}summary", default=""))
        published = element.findtext(f"{ATOM_NS}published", default="").strip()[:10]
        updated = element.findtext(f"{ATOM_NS}updated", default="").strip()[:10]
        authors = [
            _collapse_whitespace(node.text or "")
            for node in element.findall(f"{ATOM_NS}author/{ATOM_NS}name")
            if (node.text or "").strip()
        ]
        categories = list(
            dict.fromkeys(
                term
                for node in element.findall(f"{ATOM_NS}category")
                if (term := node.attrib.get("term", "").strip())
            )
        )
        papers.append(
            {
                "arxiv": base_id,
                "url": f"https://arxiv.org/abs/{base_id}",
                "title": title,
                "summary": summary,
                "published": published or updated,
                "updated": updated or published,
                "authors": authors,
                "categories": categories,
            }
        )
    return papers


def _parse_date(value: Any) -> date | None:
    """Parse an ISO date or leading timestamp date.

    Args:
        value: Candidate ISO date string.

    Returns:
        date | None: Parsed UTC calendar date, or ``None`` when invalid.

    Examples:
        ```python
        parsed = _parse_date("2026-12-16")
        ```
    """
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def paper_within_days(
    paper: dict[str, Any],
    *,
    days: int,
    today: date | None = None,
) -> bool:
    """Check whether a paper was published or updated inside the lookback window.

    Args:
        paper: Parsed arXiv paper mapping.
        days: Number of calendar days to include before today; negative values select
            no papers.
        today: Reference UTC date; ``None`` uses the current UTC date.

    Returns:
        bool: True when published or updated falls inside the inclusive window.

    Examples:
        ```python
        recent = paper_within_days(paper, days=14, today=date(2026, 12, 16))
        ```
    """
    reference = today or datetime.now(UTC).date()
    if days < 0:
        return False
    cutoff = reference - timedelta(days=days)
    published = _parse_date(paper.get("published"))
    updated = _parse_date(paper.get("updated"))
    return any(
        candidate is not None and cutoff <= candidate <= reference
        for candidate in (published, updated)
    )


def has_rua_keywords(paper: dict[str, Any]) -> bool:
    """Check whether a paper's title or abstract uses robot-use-agent language.

    Args:
        paper: Parsed arXiv paper mapping.

    Returns:
        bool: True when at least one RUA relevance pattern matches.

    Examples:
        ```python
        relevant = has_rua_keywords({"title": "Robot-Use Agents", "summary": ""})
        ```
    """
    text = f"{paper.get('title', '')} {paper.get('summary', '')}".casefold()
    return any(pattern.search(text) for pattern in RUA_PATTERNS)


def paper_is_relevant(paper: dict[str, Any]) -> bool:
    """Check semantic relevance for RUA or full-duplex interaction research.

    Args:
        paper: Parsed arXiv paper mapping.

    Returns:
        bool: True for RUA papers or full-duplex work in a relevant system context.

    Examples:
        ```python
        relevant = paper_is_relevant({"title": "Full-Duplex Voice Agents", "summary": ""})
        ```
    """
    if has_rua_keywords(paper):
        return True
    text = f"{paper.get('title', '')} {paper.get('summary', '')}".casefold()
    return bool(
        FULL_DUPLEX_PATTERN.search(text) and FULL_DUPLEX_CONTEXT_PATTERN.search(text)
    )


def normalize_title_key(title: str) -> str:
    """Normalize a title to casefolded alphanumeric tokens.

    Args:
        title: Raw paper title.

    Returns:
        str: Space-joined lowercase ASCII alphanumeric tokens.

    Examples:
        ```python
        key = normalize_title_key("Robot-Use Agents!")
        ```
    """
    return " ".join(TOKEN_PATTERN.findall(html.unescape(title).casefold()))


def _clean_latex(text: str) -> str:
    r"""Remove common LaTeX commands and markup from an abstract.

    Args:
        text: Raw abstract text.

    Returns:
        str: Readable single-line text without command wrappers.

    Examples:
        ```python
        cleaned = _clean_latex("We study {\\textbf{agents}}.")
        ```
    """
    value = html.unescape(html.unescape(text))
    value = re.sub(r"\\(?:cite|ref|label|eqref|url|href)\{[^}]*\}", " ", value)
    value = re.sub(r"\\[A-Za-z]+\*?(?:\[[^\]]*\])?", " ", value)
    value = value.replace("{", " ").replace("}", " ").replace("$", " ")
    value = re.sub(r"~|\\", " ", value)
    value = _collapse_whitespace(value)
    return re.sub(r"^abstract\s*[:.\-]\s*", "", value, flags=re.IGNORECASE)


def _sentence_parts(text: str) -> list[str]:
    """Split normalized text into sentence-like spans.

    Args:
        text: Cleaned abstract text.

    Returns:
        list[str]: Non-empty sentence spans.

    Examples:
        ```python
        parts = _sentence_parts("First. Second.")
        ```
    """
    return split_sentences(text)


def _truncate_at_word(text: str, limit: int) -> str:
    """Trim text to a maximum length without cutting the final word when possible.

    Args:
        text: Text to trim.
        limit: Maximum returned length.

    Returns:
        str: Trimmed text of at most ``limit`` characters.

    Examples:
        ```python
        short = _truncate_at_word("one two three", 7)
        ```
    """
    if len(text) <= limit:
        return text
    trimmed = text[: max(limit, 1)].rsplit(" ", 1)[0].rstrip(" ,;:")
    return trimmed or text[: max(limit, 1)].rstrip()


def _third_person(verb: str) -> str:
    """Convert an English base verb to its third-person singular form.

    Args:
        verb: Base verb such as ``propose`` or ``study``.

    Returns:
        str: Third-person form such as ``proposes`` or ``studies``.

    Examples:
        ```python
        _third_person("propose")
        # 'proposes'
        ```
    """
    lower = verb.lower()
    if lower.endswith("y") and not lower.endswith(("ay", "ey", "oy", "uy")):
        return lower[:-1] + "ies"
    if lower.endswith(("s", "x", "z", "ch", "sh")):
        return lower + "es"
    return lower + "s"


def _rewrite_contribution(sentence: str) -> str:
    """Rewrite a first-person contribution sentence into a neutral TLDR opening.

    Args:
        sentence: Cleaned abstract sentence that may begin with ``We propose`` or
            an introductory clause followed by ``we propose``.

    Returns:
        str: Sentence with the contribution verb transformed to third person.

    Examples:
        ```python
        _rewrite_contribution("We propose a robot-use agent.")
        # 'Proposes a robot-use agent.'
        ```
    """
    pattern = re.compile(
        r"^(?:[^.]{0,180}?,\s*)?we\s+"
        r"(propose|introduce|present|develop|design|build|show|demonstrate|study|"
        r"identify|formulate|release|train|evaluate|find|investigate|organize|"
        r"combine|leverage|construct|enable)\b(.*)$",
        re.IGNORECASE,
    )
    match = pattern.match(sentence.strip())
    if not match:
        return sentence
    verb = _third_person(match.group(1))
    verb = verb[0].upper() + verb[1:]
    remainder = match.group(2)
    if remainder and remainder[0].isupper():
        remainder = remainder[0].lower() + remainder[1:]
    return f"{verb}{remainder}"


def _score_sentence(sentence: str) -> int:
    """Score how likely an abstract sentence states the paper contribution.

    Args:
        sentence: Cleaned abstract sentence.

    Returns:
        int: Heuristic score; higher values indicate a contribution sentence.

    Examples:
        ```python
        _score_sentence("We propose a robot-use agent.")
        ```
    """
    lower = sentence.casefold()
    score = 0
    if re.search(
        r"\bwe\s+(?:propose|introduce|present|develop|design|build|show|demonstrate|"
        r"study|identify|formulate|release|train|evaluate|find|investigate|organize|"
        r"combine|leverage|construct|enable)\b",
        lower,
    ):
        score += 5
    if re.search(
        r"\b(?:this (?:paper|work|report)|our (?:approach|method|system|framework|work))\b",
        lower,
    ):
        score += 3
    if re.search(
        r"\b(?:propose|introduce|present|develop|design|demonstrate|achieve|outperform|"
        r"reduce|improve|release|open[-\s]?source|identify|formulate)\w*\b",
        lower,
    ):
        score += 1
    if re.search(
        r"\b(?:however|remains? (?:a )?(?:key )?challenge|existing (?:methods|approaches|"
        r"systems|monitors)|limitations?)\b",
        lower,
    ):
        score -= 2
    if len(sentence) > 360:
        score -= 1
    return score


def make_tldr(abstract: str, *, title: str = "") -> str:
    """Create a concise, valid single-line TLDR from an arXiv abstract.

    Args:
        abstract: Raw abstract text, possibly containing LaTeX or HTML entities.
        title: Paper title used as a fallback when the abstract is too short.

    Returns:
        str: One or two cleaned sentences, 30 to 450 characters, ending with a period.

    Examples:
        ```python
        tldr = make_tldr("We present a robot-use agent for tool-based control.")
        ```
    """
    cleaned = _clean_latex(abstract)
    sentences = _sentence_parts(cleaned)
    candidate = ""
    scored = [
        (_score_sentence(sentence), -index, index)
        for index, sentence in enumerate(sentences[:10])
    ]
    best_index = max(scored)[2] if scored and max(scored)[0] > 0 else -1
    if best_index >= 0:
        candidate = _rewrite_contribution(sentences[best_index])
        candidate = re.sub(r":\s*(?:\(\d+\)|\d+[.)])\s.*$", ".", candidate)
        if (
            best_index > 0
            and re.match(
                r"^(?:Studies|Identifies|Presents|Proposes|Introduces|Investigates|"
                r"Formulates|Designs|Builds|Develops|Shows)\s+(?:it|this|these|them|that)\b",
                candidate,
            )
        ):
            for context_index in (best_index - 1, 0):
                if context_index == best_index:
                    continue
                with_context = f"{sentences[context_index]} {candidate}".strip()
                if len(with_context) <= MAX_TLDR_LENGTH:
                    candidate = with_context
                    break
        if candidate.endswith(":"):
            candidate = candidate[:-1].rstrip() + "."
        if (
            best_index + 1 < len(sentences)
            and len(candidate) < 140
            and not sentences[best_index + 1].startswith(("(", "1."))
        ):
            tail = _rewrite_contribution(sentences[best_index + 1])
            trial = f"{candidate} {tail}".strip()
            if len(trial) <= 320:
                candidate = trial
        candidate = _truncate_at_word(candidate, MAX_TLDR_LENGTH)
    else:
        for sentence in sentences[:2]:
            trial = f"{candidate} {sentence}".strip()
            if len(trial) <= MAX_TLDR_LENGTH:
                candidate = trial
            elif not candidate:
                candidate = _truncate_at_word(sentence, MAX_TLDR_LENGTH - 1)
                break
            else:
                break
    candidate = re.sub(r"[.!?\"']+$", "", candidate).rstrip()
    if not candidate:
        candidate = f"This paper studies {title or 'a robotics problem'}"
    candidate = f"{candidate}."
    if len(candidate) < BASE_TLDR_LENGTH:
        fallback_title = title.strip() or "robot-use agents and full-duplex systems"
        candidate = f"This paper studies {fallback_title}."
    if len(candidate) < BASE_TLDR_LENGTH:
        candidate = (
            f"This paper studies {fallback_title} in robotics and agent systems."
        )
    if len(candidate) > 450:
        candidate = _truncate_at_word(candidate, 449).rstrip(".!? ") + "."
    return candidate


def _truncate_title(title: str) -> str:
    """Normalize and cap a title to the entry schema's maximum length.

    Args:
        title: Raw paper title.

    Returns:
        str: Single-line cleaned title of at most 220 characters.

    Examples:
        ```python
        clean = _truncate_title("A Robot-Use Agent")
        ```
    """
    value = _collapse_whitespace(html.unescape(title))
    if len(value) <= MAX_TITLE_LENGTH:
        return value
    return _truncate_at_word(value, MAX_TITLE_LENGTH).rstrip(" ,;:-")


def heuristic_tags(
    paper: dict[str, Any],
    *,
    valid_tags: set[str] | None = None,
) -> list[str]:
    """Choose 3 to 7 validated taxonomy tags from title and abstract keywords.

    Args:
        paper: Parsed arXiv paper mapping.
        valid_tags: Known taxonomy ids; ``None`` skips membership filtering.

    Returns:
        list[str]: Deterministic tags containing at least one ``topic/*`` tag when the
            required taxonomy ids exist.

    Examples:
        ```python
        tags = heuristic_tags({"title": "Full-Duplex Voice Agents", "summary": "streaming"})
        ```
    """
    title = str(paper.get("title", ""))
    summary = str(paper.get("summary", ""))
    text = f"{title} {summary}".casefold()
    rua_match = has_rua_keywords(paper)
    full_duplex = bool(FULL_DUPLEX_PATTERN.search(text))
    if rua_match:
        primary_topic = "topic/robot-use-agents"
    elif full_duplex and re.search(r"\bvoice\b", text):
        primary_topic = "topic/voice-agents"
    elif re.search(r"\brobot\w*\b", text) and re.search(
        r"\b(?:human|interaction|conversation|collaboration)\b", text
    ):
        primary_topic = "topic/human-robot-interaction"
    else:
        primary_topic = "topic/agentic-robotics"
    tags = ["artifact/paper", "platform/arxiv", primary_topic]
    rules = (
        (full_duplex, "media/full-duplex"),
        (re.search(r"\breal[-\s]?time\b|\blow[-\s]?latency\b", text), "media/real-time"),
        (re.search(r"\bstreaming\b", text), "media/streaming"),
        (re.search(r"\bturn[-\s]?taking\b", text), "media/turn-taking"),
        (re.search(r"\bschedul\w*\b", text), "system/scheduling"),
        (re.search(r"\basynchronous\b", text), "system/asynchronous"),
        (re.search(r"\bomni\b|\bomni[-\s]?model\b", text), "media/omni-model"),
        (re.search(r"\bcode\b|\bcoding\b", text), "interface/generated-code"),
        (re.search(r"\bskill\w*\b", text), "interface/skill-orchestration"),
        (re.search(r"\bharness(?:es)?\b", text), "topic/agent-harness"),
        (re.search(r"\bsurvey\w*\b", text), "artifact/survey"),
        (re.search(r"\bbenchmark\w*\b", text), "artifact/benchmark"),
        (re.search(r"\bdataset\w*\b", text), "artifact/dataset"),
        (
            re.search(r"\bopen[-\s]?source\b|\bcode released\b", text),
            "artifact/open-source",
        ),
        (
            re.search(r"\bcloud[-\s]?edge\b|\bedge[-\s]?cloud\b|\bedge deployment\b", text),
            "topic/cloud-edge",
        ),
        (re.search(r"\brouter?\b|\brouting\b", text), "system/routing"),
        (
            re.search(
                r"\bfailure detection\b|\breachab\w*\b|\bsafety\b|\brecovery\b|\bmonitor\w*\b",
                text,
            ),
            "topic/safety-reliability",
        ),
        (re.search(r"\bvision[-\s]?language[-\s]?action\b|\bvla\b", text), "topic/vla"),
        (re.search(r"\bmanipulat\w*\b", text), "topic/manipulation"),
        (re.search(r"\bnavigation\b", text), "topic/navigation"),
        (re.search(r"\bperception\b|\bpoint[-\s]?cloud\w*\b", text), "topic/perception"),
        (re.search(r"\bmulti[-\s]?robot\w*\b", text), "topic/multi-robot"),
        (re.search(r"\bmemory\b", text), "topic/memory"),
    )
    for matched, tag in rules:
        if matched and tag not in tags and len(tags) < 7:
            tags.append(tag)
    if valid_tags is not None:
        tags = [tag for tag in tags if tag in valid_tags]
        if not any(tag.startswith("topic/") for tag in tags):
            for fallback in (
                primary_topic,
                "topic/agentic-robotics",
                "topic/robot-use-agents",
                "topic/voice-agents",
                "topic/human-robot-interaction",
            ):
                if fallback in valid_tags and fallback not in tags:
                    tags.insert(min(2, len(tags)), fallback)
                    break
    return tags[:7]


def unique_entry_id(
    title: str,
    arxiv_id: str,
    *,
    used_ids: set[str],
    max_length: int = 72,
) -> str:
    """Create a collision-free entry id from a paper title.

    Args:
        title: Paper title.
        arxiv_id: Base arXiv identifier used when the title has no ASCII slug.
        used_ids: Existing ids that must not be reused.
        max_length: Maximum id length. Defaults to ``72``.

    Returns:
        str: Lowercase hyphenated id with a numeric suffix on collision.

    Examples:
        ```python
        entry_id = unique_entry_id("Robot-Use Agents", "2612.12345", used_ids=set())
        ```
    """
    base = slugify(title, max_length=max_length)
    if len(base) < 3:
        fallback = re.sub(r"[^a-z0-9]+", "-", arxiv_id.casefold()).strip("-")
        base = slugify(f"arxiv-{fallback}", max_length=max_length)
    if len(base) < 3:
        base = "arxiv-paper"
    candidate = base
    suffix_number = 2
    while candidate in used_ids:
        suffix = f"-{suffix_number}"
        prefix = base[: max_length - len(suffix)].rstrip("-")
        candidate = f"{prefix}{suffix}"
        suffix_number += 1
    return candidate


def _existing_keys(
    entries: list[Entry],
) -> tuple[set[str], set[str], set[str]]:
    """Build arXiv, URL, and normalized-title keys from existing entries.

    Args:
        entries: Existing curated entries.

    Returns:
        tuple[set[str], set[str], set[str]]: Base arXiv ids, normalized URLs, and title
            keys.

    Examples:
        ```python
        arxiv_ids, urls, titles = _existing_keys(entries)
        ```
    """
    arxiv_ids: set[str] = set()
    urls: set[str] = set()
    titles: set[str] = set()
    for entry in entries:
        if entry.arxiv:
            arxiv_ids.add(strip_arxiv_version(entry.arxiv))
        candidate_urls = [entry.url, *entry.attributable_links.values()]
        for url in candidate_urls:
            urls.add(normalize_url(url))
            arxiv_id = arxiv_id_from_url(url)
            if arxiv_id:
                arxiv_ids.add(arxiv_id)
        titles.add(normalize_title_key(entry.title))
    return arxiv_ids, urls, titles


def select_discoveries(
    papers: list[dict[str, Any]],
    *,
    existing_entries: list[Entry],
    taxonomy: Taxonomy,
    days: int = 14,
    limit: int = 25,
    today: date | None = None,
    reserved_ids: set[str] | None = None,
    errors: list[str] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Filter, deduplicate, validate, and convert arXiv papers into entry mappings.

    Args:
        papers: Parsed arXiv paper mappings, possibly repeated across queries.
        existing_entries: Curated entries used for duplicate detection.
        taxonomy: Loaded taxonomy used to validate tags.
        days: Inclusive lookback window in days. Defaults to ``14``.
        limit: Maximum new entries to return. Defaults to ``25``.
        today: Reference UTC date; ``None`` uses the current UTC date.
        reserved_ids: Additional ids that must not be reused.
        errors: Optional list that receives actionable diagnostics for candidates
            rejected by schema or taxonomy validation.

    Returns:
        tuple[list[dict[str, Any]], int]: New entry mappings and count of papers skipped.

    Examples:
        ```python
        entries, skipped = select_discoveries(
            papers, existing_entries=[], taxonomy=taxonomy, days=14, limit=25
        )
        ```
    """
    seen_arxiv, seen_urls, seen_titles = _existing_keys(existing_entries)
    used_ids = {entry.id for entry in existing_entries} | set(reserved_ids or set())
    selected: list[dict[str, Any]] = []
    skipped = 0
    max_new = max(int(limit), 0)
    reference_today = today or datetime.now(UTC).date()
    for paper in papers:
        if not paper_within_days(paper, days=days, today=reference_today):
            skipped += 1
            continue
        title = _truncate_title(str(paper.get("title", "")))
        summary = str(paper.get("summary", ""))
        if "withdrawn" in f"{title} {summary}".casefold():
            skipped += 1
            continue
        categories = set(paper.get("categories") or [])
        if not categories.intersection(RELEVANT_CATEGORIES):
            skipped += 1
            continue
        normalized_paper = {**paper, "title": title, "summary": summary}
        if not paper_is_relevant(normalized_paper):
            skipped += 1
            continue
        arxiv_id = strip_arxiv_version(str(paper.get("arxiv") or ""))
        url = f"https://arxiv.org/abs/{arxiv_id}"
        url_key = normalize_url(url)
        title_key = normalize_title_key(title)
        if (
            arxiv_id in seen_arxiv
            or url_key in seen_urls
            or title_key in seen_titles
            or len(selected) >= max_new
        ):
            skipped += 1
            continue
        entry_id = unique_entry_id(title, arxiv_id, used_ids=used_ids)
        authors = [
            _collapse_whitespace(str(author))
            for author in (paper.get("authors") or [])
            if str(author).strip()
        ]
        if len(authors) > 20:
            authors = authors[:20] + ["et al."]
        if not authors:
            authors = ["Unknown"]
        published = _parse_date(paper.get("published")) or _parse_date(paper.get("updated"))
        published_date = published.isoformat() if published else ""
        entry = {
            "id": entry_id,
            "source_type": "journal",
            "kind": "paper",
            "title": title,
            "authors": authors,
            "date": published_date,
            "venue": "arXiv",
            "venue_type": "preprint",
            "url": url,
            "tldr": make_tldr(summary, title=title),
            "links": {},
            "tags": heuristic_tags(normalized_paper, valid_tags=taxonomy.tag_ids),
            "arxiv": arxiv_id,
            "language": "en",
            "featured": False,
        }
        validation_errors = validate_entry(
            entry,
            tag_ids=taxonomy.tag_ids,
            today=reference_today,
            expected_id=entry_id,
            expected_source_type="journal",
        )
        if validation_errors:
            seen_arxiv.add(arxiv_id)
            seen_urls.add(url_key)
            seen_titles.add(title_key)
            skipped += 1
            if errors is not None:
                identifier = f"arXiv {arxiv_id}" if arxiv_id else "paper"
                errors.append(
                    f"Skipped {identifier} candidate '{entry_id}': "
                    + "; ".join(validation_errors)
                )
            continue
        used_ids.add(entry_id)
        seen_arxiv.add(arxiv_id)
        seen_urls.add(url_key)
        seen_titles.add(title_key)
        selected.append(entry)
    return selected, skipped


def fetch_arxiv_query(
    query: str,
    *,
    session: requests.Session | None = None,
    sleep_func: Any = time.sleep,
) -> str:
    """Fetch one arXiv query with HTTPS, HTTP fallback, and one retry per endpoint.

    Args:
        query: arXiv API search expression.
        session: Reusable HTTP session; ``None`` creates a local session.
        sleep_func: Delay callable used for retry and fallback backoff. Defaults to
            ``time.sleep``.

    Returns:
        str: Atom XML response body.

    Raises:
        CrawlerError: If both HTTPS and HTTP endpoints remain unavailable.

    Examples:
        ```python
        xml_text = fetch_arxiv_query('all:"robot-use agents"')
        ```
    """
    query_string = urlencode(
        {
            "search_query": query,
            "start": 0,
            "max_results": 100,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }
    )
    try:
        return request_text(
            f"{ARXIV_FEED_URL}?{query_string}",
            session=session,
            attempts=2,
            sleep_func=sleep_func,
        )
    except CrawlerError:
        sleep_func(1)
        return request_text(
            f"{ARXIV_FALLBACK_URL}?{query_string}",
            session=session,
            attempts=2,
            sleep_func=sleep_func,
        )


def _reserved_file_ids(paths: RepoPaths) -> set[str]:
    """Collect entry ids already occupied by YAML filenames.

    Args:
        paths: Resolved repository paths.

    Returns:
        set[str]: Filename stems in every known source directory.

    Examples:
        ```python
        ids = _reserved_file_ids(paths)
        ```
    """
    reserved: set[str] = set()
    if not paths.entries_dir.exists():
        return reserved
    for source_dir in paths.entries_dir.iterdir():
        if not source_dir.is_dir():
            continue
        for file_path in source_dir.iterdir():
            if file_path.suffix in {".yml", ".yaml"}:
                reserved.add(file_path.stem)
    return reserved


def discover(
    root: Path | str,
    *,
    days: int = 14,
    limit: int = 25,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Query arXiv, select relevant new papers, and optionally write entry YAML.

    Args:
        root: Repository root directory.
        days: Inclusive lookback window in days. Defaults to ``14``.
        limit: Maximum number of new entries. Defaults to ``25``.
        dry_run: ``True`` returns planned ids without writing files or metrics;
            ``False`` atomically writes entries and default metrics. Defaults to
            ``False``.

    Returns:
        dict[str, Any]: Summary with ``created`` ids, ``skipped`` count, and
            human-readable ``errors``.

    Raises:
        ValidationError: If selected entries conflict with concurrent repository
            changes or metrics cannot be merged safely.

    Examples:
        ```python
        summary = discover(".", days=14, limit=25, dry_run=True)
        ```
    """
    paths = RepoPaths.from_root(root)
    taxonomy = load_taxonomy(paths.taxonomy_path)
    entries, _, _ = build.load_entries(paths, taxonomy)
    baseline_metrics: metrics.MetricsFile | None = None
    baseline_error: Exception | None = None
    if not dry_run:
        try:
            baseline_metrics = metrics.load_metrics(
                paths.metrics_path, strict_heat=False
            )
        except Exception as exc:
            baseline_error = exc
    errors: list[str] = []
    papers: list[dict[str, Any]] = []
    session = build_session()
    try:
        for query in ARXIV_QUERIES:
            try:
                xml_text = fetch_arxiv_query(query, session=session)
            except Exception as exc:
                errors.append(f"arXiv query failed for {query}: {exc}")
                continue
            try:
                papers.extend(parse_arxiv_feed(xml_text))
            except ValueError as exc:
                errors.append(f"arXiv response parse failed for {query}: {exc}")
    finally:
        session.close()

    selected, skipped = select_discoveries(
        papers,
        existing_entries=entries,
        taxonomy=taxonomy,
        days=days,
        limit=limit,
        reserved_ids=_reserved_file_ids(paths),
        errors=errors,
    )
    created_ids = [str(entry["id"]) for entry in selected]
    if dry_run or not selected:
        return {"created": created_ids, "skipped": skipped, "errors": errors}

    if baseline_error is not None:
        errors.append(f"data/metrics.yml could not be loaded: {baseline_error}")
        return {"created": [], "skipped": skipped, "errors": errors}
    assert baseline_metrics is not None

    with repository_lock(paths.root):
        try:
            latest_metrics = metrics.load_metrics(
                paths.metrics_path, strict_heat=False
            )
        except Exception as exc:
            raise ValidationError(
                [
                    "Discover conflict: data/metrics.yml changed while discovery "
                    "was running and could not be loaded.",
                    f"data/metrics.yml could not be loaded: {exc}",
                ]
            ) from exc

        conflicts: list[str] = []
        reserved_ids = _reserved_file_ids(paths)
        for entry in selected:
            entry_id = str(entry["id"])
            if entry_id in reserved_ids:
                conflicts.append(
                    f"{entry_id}: entry YAML already exists after discovery selected it."
                )
            baseline_record = baseline_metrics.entries.get(entry_id)
            current_record = latest_metrics.entries.get(entry_id)
            baseline_state = (
                None if baseline_record is None else baseline_record.to_dict()
            )
            current_state = (
                None if current_record is None else current_record.to_dict()
            )
            if current_state != baseline_state:
                conflicts.append(
                    f"{entry_id}: metrics changed after discovery loaded its snapshot."
                )
        if conflicts:
            raise ValidationError(
                [
                    "Discover conflict: discovery targets changed while discovery was "
                    "running; refusing to overwrite them."
                ]
                + conflicts
            )

        prepared: list[tuple[Path, str]] = []
        for entry in selected:
            destination = paths.entries_dir / "journal" / f"{entry['id']}.yml"
            text = yaml.safe_dump(
                entry,
                sort_keys=False,
                allow_unicode=True,
                width=100,
            )
            prepared.append((destination, text))
            latest_metrics.entries[str(entry["id"])] = metrics.default_record(
                metrics.today_utc()
            )
        latest_metrics.generated_at = metrics.now_utc()

        written: list[Path] = []
        try:
            for destination, text in prepared:
                written.append(destination)
                build.write_text_atomic(destination, text)
            metrics.save_metrics(paths.metrics_path, latest_metrics)
        except BaseException as exc:
            rollback_errors: list[str] = []
            for destination in reversed(written):
                try:
                    destination.unlink(missing_ok=True)
                except OSError as rollback_exc:
                    rollback_errors.append(f"{destination}: {rollback_exc}")
            if rollback_errors:
                raise RuntimeError(
                    "Discover rollback failed after commit error: "
                    + "; ".join(rollback_errors)
                ) from exc
            raise
    return {"created": created_ids, "skipped": skipped, "errors": errors}
