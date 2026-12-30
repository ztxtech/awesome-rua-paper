"""Entry schema, normalization helpers, and validation rules."""

from __future__ import annotations

import ipaddress
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl, unquote, urlencode, urlparse, urlunparse

SOURCE_TYPES = ("journal", "conference", "blog", "social", "video")

SOURCE_SECTIONS: dict[str, dict[str, Any]] = {
    "journal": {
        "title": "Journal",
        "subtitle": (
            "Peer-reviewed journal articles and preprints (arXiv and technical reports). "
            "The venue column distinguishes the two."
        ),
        "venue_types": ("journal", "preprint"),
    },
    "conference": {
        "title": "Conference",
        "subtitle": "Conference and workshop papers.",
        "venue_types": ("conference", "workshop"),
    },
    "blog": {
        "title": "Blog",
        "subtitle": "Research blogs, technical reports, model notes, and project write-ups.",
        "venue_types": ("blog", "report", "project", "model", "news"),
    },
    "social": {
        "title": "Social Media",
        "subtitle": "X / Twitter, Hacker News, Reddit, LINUX DO, Zhihu, RedNote, and similar posts.",
        "venue_types": ("social",),
    },
    "video": {
        "title": "Video Platform",
        "subtitle": "YouTube, Bilibili, and other video talks or demonstrations.",
        "venue_types": ("video",),
    },
}

KIND_SOURCE_TYPES: dict[str, tuple[str, ...]] = {
    "paper": ("journal", "conference"),
    "blog": ("blog",),
    "report": ("blog",),
    "project": ("blog",),
    "model": ("blog",),
    "news": ("blog",),
    "post": ("social",),
    "video": ("video",),
}

BENCHMARK_KEY = re.compile(r"benchmark/[A-Za-z0-9][A-Za-z0-9 ._+-]{0,63}")

LINK_KEYS = (
    "paper",
    "code",
    "project",
    "video",
    "demo",
    "dataset",
    "weights",
    "social",
    "blog",
    "model",
    "leaderboard",
    "news",
    "talk",
    "slides",
)

ENTRY_KEYS = (
    "id",
    "source_type",
    "kind",
    "title",
    "authors",
    "date",
    "venue",
    "venue_type",
    "url",
    "tldr",
    "tags",
    "links",
    "arxiv",
    "doi",
    "language",
    "featured",
)

REQUIRED_ENTRY_KEYS = (
    "id",
    "source_type",
    "kind",
    "title",
    "authors",
    "date",
    "venue",
    "venue_type",
    "url",
    "tldr",
    "tags",
)

HEAT_LEVELS = ("cold", "warm", "hot", "blazing")

ID_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ARXIV_PATTERN = re.compile(
    r"^(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?$"
)
ARXIV_URL_PATH_PATTERN = re.compile(r"^/(?:abs|pdf)/([^?#]+)", re.IGNORECASE)
DOI_PATTERN = re.compile(r"^10\.\d{4,9}/[-._;()/:A-Za-z0-9]+$")
LANGUAGE_PATTERN = re.compile(r"^[a-z]{2,3}(?:-[A-Z]{2})?$")
PLACEHOLDER_TLDRS = {
    "tldr",
    "todo",
    "tbd",
    "coming soon",
    "summary here",
    "one-line summary",
}
LINE_BREAKS = frozenset("\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029")
SENTENCE_ENDINGS = frozenset(".!?。！？")
CLOSING_PUNCTUATION = frozenset("\"')]}’”»）")
SENTENCE_ABBREVIATIONS = frozenset(
    {
        "e.g",
        "i.e",
        "fig",
        "eq",
        "etc",
        "vs",
        "cf",
        "approx",
        "dr",
        "mr",
        "mrs",
        "ms",
        "prof",
        "sec",
        "tab",
        "ref",
        "vol",
        "pp",
        "no",
    }
)
DOTTED_INITIALISM_PATTERN = re.compile(r"(?:[A-Za-z]\.)+[A-Za-z]")
TERMINAL_WORD_PATTERN = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-z]+(?:\.[A-Za-z]+)*)$"
)


def _has_line_break(value: str) -> bool:
    r"""Return whether text contains a line break of any common form.

    Args:
        value: Text to inspect.

    Returns:
        bool: ``True`` when the text contains a newline or Unicode line break.

    Examples:
        ```python
        _has_line_break("one line")  # False
        _has_line_break("two\\nlines")  # True
        ```
    """
    return any(char in LINE_BREAKS for char in value)


def split_sentences(text: str) -> list[str]:
    """Split text at sentence boundaries while preserving internal punctuation.

    Internal decimal, version, and abbreviation points such as ``e.g.``,
    ``i.e.``, ``et al.``, ``Fig.``, ``Eq.``, and ``No.`` do not end a sentence.
    A dotted initialism such as ``U.S.`` ends a sentence when it is followed by
    a new sentence. English and Chinese terminal punctuation are both recognized.

    Args:
        text: Text to split into sentences.

    Returns:
        list[str]: Non-empty sentence spans in source order, including their closing
            punctuation.

    Examples:
        ```python
        split_sentences("Scores rise from 73.6% to 85.3%. Next, we compare Fig. 2.")
        # ['Scores rise from 73.6% to 85.3%.', 'Next, we compare Fig. 2.']
        ```
    """
    normalized = text.strip()
    if not normalized:
        return []

    sentences: list[str] = []
    start = 0
    index = 0
    length = len(normalized)
    while index < length:
        char = normalized[index]
        boundary = char in SENTENCE_ENDINGS and char != "."
        if char == ".":
            cursor = index + 1
            while cursor < length and normalized[cursor] in CLOSING_PUNCTUATION:
                cursor += 1
            if cursor == length:
                boundary = True
            elif normalized[cursor].isspace():
                prefix = normalized[:index]
                word_match = TERMINAL_WORD_PATTERN.search(prefix)
                word = word_match.group(1).casefold() if word_match else ""
                is_et_al = (
                    word == "al"
                    and re.search(r"\bet\s+al$", prefix, re.IGNORECASE) is not None
                )
                is_known_abbreviation = word in SENTENCE_ABBREVIATIONS or is_et_al
                is_dotted_initialism = bool(
                    DOTTED_INITIALISM_PATTERN.fullmatch(word)
                )
                is_abbreviation = is_known_abbreviation or is_dotted_initialism
                if not is_abbreviation:
                    boundary = True
                elif (
                    is_et_al
                    or word in {"etc", "no"}
                    or (is_dotted_initialism and not is_known_abbreviation)
                ):
                    following = normalized[cursor:].lstrip()
                    boundary = bool(following) and (
                        following[0].isupper()
                        or (following[0].isalpha() and not following[0].islower())
                    )

        if not boundary:
            index += 1
            continue

        end = index + 1
        while end < length and normalized[end] in SENTENCE_ENDINGS:
            end += 1
        while end < length and normalized[end] in CLOSING_PUNCTUATION:
            end += 1
        sentence = normalized[start:end].strip()
        if sentence:
            sentences.append(sentence)
        while end < length and normalized[end].isspace():
            end += 1
        start = end
        index = end

    trailing = normalized[start:].strip()
    if trailing:
        sentences.append(trailing)
    return sentences


class ValidationError(ValueError):
    """Raised when repository data violates the schema.

    Attributes:
        errors: Individual validation messages.

    Examples:
        ```python
        raise ValidationError(["Missing field"])
        ```
    """

    def __init__(self, errors: list[str]) -> None:
        """Store validation errors and format them as the exception message.

        Args:
            errors: One or more human-readable validation messages.

        Returns:
            None: Initializes the exception instance.

        Examples:
            ```python
            ValidationError(["bad date"]).errors
            ```
        """
        self.errors = errors
        super().__init__("\n".join(errors))


@dataclass(frozen=True)
class Entry:
    """One curated entry loaded from YAML.

    Attributes:
        id: URL-safe unique identifier; matches the YAML filename.
        source_type: One of journal, conference, blog, social, video.
        kind: Artifact kind (paper, blog, project, post, video, and so on).
        title: Human-readable title.
        authors: Author names or organization names.
        date: First public release date (YYYY-MM-DD).
        venue: Venue, publication, channel, or platform label.
        venue_type: Journal, preprint, conference, workshop, blog, report, project, model, news, social, or video.
        url: Canonical primary URL.
        tldr: One-sentence neutral summary ending with a period.
        tags: Ordered namespaced taxonomy tags such as ``topic/manipulation``.
        links: Optional extra links keyed by LINK_KEYS or benchmark/<name>.
        arxiv: Optional arXiv identifier.
        doi: Optional DOI.
        language: Primary language code, default ``en``.
        featured: Whether the entry appears in the Featured table.
    """

    id: str
    source_type: str
    kind: str
    title: str
    authors: tuple[str, ...]
    date: str
    venue: str
    venue_type: str
    url: str
    tldr: str
    tags: tuple[str, ...]
    links: dict[str, str] = field(default_factory=dict)
    arxiv: str | None = None
    doi: str | None = None
    language: str = "en"
    featured: bool = False

    @property
    def attributable_links(self) -> dict[str, str]:
        """排除外部评测基准，供热度统计和条目去重使用。

        Returns:
            dict[str, str]: 当前条目的链接副本，不含引用的外部基准。

        Examples:
            ```python
            entry.attributable_links.get("code")
            ```
        """
        return {key: url for key, url in self.links.items() if not key.startswith("benchmark/")}

    def to_dict(self) -> dict[str, Any]:
        """Convert the entry to a JSON-serializable dictionary.

        Returns:
            dict[str, Any]: Dictionary with every schema field.

        Examples:
            ```python
            entry.to_dict()["source_type"]
            ```
        """
        return {
            "id": self.id,
            "source_type": self.source_type,
            "kind": self.kind,
            "title": self.title,
            "authors": list(self.authors),
            "date": self.date,
            "venue": self.venue,
            "venue_type": self.venue_type,
            "url": self.url,
            "tldr": self.tldr,
            "tags": list(self.tags),
            "links": dict(self.links),
            "arxiv": self.arxiv,
            "doi": self.doi,
            "language": self.language,
            "featured": self.featured,
        }


def slugify(text: str, *, max_length: int = 72) -> str:
    """Turn a title into a lowercase ASCII slug.

    Args:
        text: Source text, usually an entry title.
        max_length: Maximum slug length after trimming.

    Returns:
        str: Lowercase words joined by hyphens, with trailing partial words removed.

    Examples:
        ```python
        slugify("OpenRUA: Robot-Use Agents!")
        # 'openrua-robot-use-agents'
        ```
    """
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    words = re.findall(r"[a-z0-9]+", ascii_text)
    slug = "-".join(words)
    if len(slug) <= max_length:
        return slug
    trimmed = slug[:max_length].rsplit("-", 1)[0]
    return trimmed.rstrip("-") or slug[:max_length]


def normalize_url(url: str) -> str:
    """Normalize a URL for duplicate detection.

    Lowercases scheme and host, strips fragments and common tracking parameters,
    removes a trailing slash, and keeps the remaining query string sorted.

    Args:
        url: URL to normalize.

    Returns:
        str: Normalized URL.

    Examples:
        ```python
        normalize_url("https://Example.com/a/?utm_source=x#top")
        # 'https://example.com/a'
        ```
    """
    parsed = urlparse(url.strip())
    scheme = parsed.scheme.lower()
    host = parsed.netloc.lower()
    path = parsed.path.rstrip("/") or "/"
    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in {"ref", "fbclid", "gclid"}
    ]
    return urlunparse((scheme, host, path, "", urlencode(sorted(query)), ""))


def arxiv_id_from_url(url: str) -> str | None:
    """Derive a validated arXiv identifier from an abs or PDF URL.

    Strips query strings, fragments, trailing slashes, and a ``.pdf`` suffix,
    then requires the result to match the same ``ARXIV_PATTERN`` contract as
    explicit ``arxiv`` fields.

    Args:
        url: Candidate arXiv URL.

    Returns:
        str | None: Normalized identifier when derivable, otherwise ``None``.

    Examples:
        ```python
        arxiv_id_from_url("https://arxiv.org/abs/2610.12345v1/#abstract")
        # '2610.12345v1'
        ```
    """
    try:
        parsed = urlparse(url.strip())
        host = (parsed.hostname or "").lower()
    except ValueError:
        return None
    if host != "arxiv.org" and not host.endswith(".arxiv.org"):
        return None
    match = ARXIV_URL_PATH_PATTERN.match(parsed.path)
    if not match:
        return None
    candidate = unquote(match.group(1)).rstrip("/")
    if candidate.lower().endswith(".pdf"):
        candidate = candidate[:-4]
    if not ARXIV_PATTERN.fullmatch(candidate):
        return None
    return candidate


def _is_valid_hostname(hostname: str) -> bool:
    """Check that a parsed URL hostname is structurally usable as a host.

    Rejects empty hostnames, leading/trailing or repeated dots, empty labels,
    labels longer than 63 characters, labels that start or end with a hyphen,
    and brackets or percent-encoding that are not valid hostname characters.
    IPv6 literals and other colon-bearing hosts are handled by the caller
    because ``urlparse`` removes the literal brackets before exposing
    ``parsed.hostname``.

    Args:
        hostname: Lower-cased host from ``urlparse(...).hostname``.

    Returns:
        bool: ``True`` when every dot-separated label is valid.

    Examples:
        ```python
        _is_valid_hostname("example.com")
        # True
        _is_valid_hostname(".")
        # False
        ```
    """
    if not hostname or len(hostname) > 253:
        return False
    if ":" in hostname:
        return _is_valid_ipv6_literal(hostname)
    if hostname.startswith(".") or hostname.endswith(".") or ".." in hostname:
        return False
    if any(char in hostname for char in "[]%"):
        return False
    labels = hostname.split(".")
    for label in labels:
        if not label or len(label) > 63:
            return False
        if label.startswith("-") or label.endswith("-"):
            return False
        if not all(char.isalnum() or char in {"-", "_"} for char in label):
            return False
    return True


def _is_valid_ipv6_literal(hostname: str) -> bool:
    """Return whether a colon-bearing hostname is a valid IPv6 literal.

    ``urlparse`` removes the square brackets around an IPv6 literal before
    exposing ``parsed.hostname``, so a colon-bearing host is accepted only
    when ``ipaddress.IPv6Address`` can parse it.

    Args:
        hostname: Host that contains a colon.

    Returns:
        bool: ``True`` when the host is a valid IPv6 literal.

    Examples:
        ```python
        _is_valid_ipv6_literal("::1")
        # True
        _is_valid_ipv6_literal("::1:bad")
        # False
        ```
    """
    try:
        ipaddress.IPv6Address(hostname)
    except ValueError:
        return False
    return True


def is_valid_http_url(value: str) -> bool:
    """Check that a string is an absolute HTTP(S) URL with a valid host and port.

    The scheme must be ``http`` or ``https``; the URL must carry a non-empty,
    structurally valid hostname, and any explicit port must parse to an
    integer in the 0-65535 range. Malformed IPv6 brackets, missing hosts,
    invalid host labels, and out-of-range or non-numeric ports return
    ``False`` instead of raising.

    Args:
        value: Candidate URL string.

    Returns:
        bool: True when the URL can be used as an external link safely.

    Examples:
        ```python
        is_valid_http_url("https://example.com")
        # True
        is_valid_http_url("https://example.com:99999")
        # False
        ```
    """
    if not isinstance(value, str) or not value.strip():
        return False
    if any(
        char.isspace() or ord(char) < 32 or char in '<>"'
        for char in value
    ):
        return False
    try:
        parsed = urlparse(value.strip())
        hostname = parsed.hostname
        _port = parsed.port
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"}:
        return False
    if not hostname:
        return False
    if not _is_valid_hostname(hostname):
        return False
    return True


def validate_entry(
    data: dict[str, Any],
    *,
    tag_ids: set[str] | None = None,
    today: date | None = None,
    expected_id: str | None = None,
    expected_source_type: str | None = None,
) -> list[str]:
    """Validate one raw entry mapping and return all error messages.

    Args:
        data: Parsed YAML mapping for one entry.
        tag_ids: Known tag IDs from the taxonomy; when omitted tag membership is not checked.
        today: Reference date for future-date checks; defaults to UTC today.
        expected_id: Filename stem that the entry id must match.
        expected_source_type: Directory source type that the entry must match.

    Returns:
        list[str]: Human-readable validation errors; empty when valid.

    Examples:
        ```python
        validate_entry({"id": "bad"})   # returns a non-empty error list
        ```
    """
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["Entry file must contain a YAML mapping."]

    unknown = sorted(set(data) - set(ENTRY_KEYS), key=str)
    if unknown:
        errors.append(f"Unknown field(s): {', '.join(str(key) for key in unknown)}.")
    for key in REQUIRED_ENTRY_KEYS:
        if key not in data or data[key] is None:
            errors.append(f"Missing required field '{key}'.")
    if errors:
        return errors

    entry_id = data["id"]
    if not isinstance(entry_id, str) or not ID_PATTERN.fullmatch(entry_id):
        errors.append("Field 'id' must be a lowercase slug matching ^[a-z0-9]+(?:-[a-z0-9]+)*$.")
    elif len(entry_id) > 80:
        errors.append("Field 'id' must be at most 80 characters.")
    if expected_id is not None and entry_id != expected_id:
        errors.append(f"Field 'id' must match the filename stem '{expected_id}'.")
    if not isinstance(entry_id, str) or len(entry_id) < 3:
        errors.append("Field 'id' must be at least 3 characters.")

    source_type = data["source_type"]
    kind = data["kind"]
    venue_type = data["venue_type"]
    if not isinstance(source_type, str) or source_type not in SOURCE_TYPES:
        errors.append(f"Field 'source_type' must be one of {', '.join(SOURCE_TYPES)}.")
    if expected_source_type is not None and source_type != expected_source_type:
        errors.append(f"Field 'source_type' must match directory '{expected_source_type}'.")
    if not isinstance(kind, str) or kind not in KIND_SOURCE_TYPES:
        errors.append(f"Field 'kind' must be one of {', '.join(KIND_SOURCE_TYPES)}.")
    elif (
        isinstance(source_type, str)
        and source_type in SOURCE_TYPES
        and source_type not in KIND_SOURCE_TYPES[kind]
    ):
        errors.append(f"Field 'kind: {kind}' is not compatible with source_type '{source_type}'.")
    if isinstance(source_type, str) and source_type in SOURCE_SECTIONS:
        allowed_venues = SOURCE_SECTIONS[source_type]["venue_types"]
        if venue_type not in allowed_venues:
            errors.append(
                f"Field 'venue_type' must be one of {', '.join(allowed_venues)} for "
                f"source_type '{source_type}'."
            )

    title = data["title"]
    if not isinstance(title, str) or not (4 <= len(title.strip()) <= 220):
        errors.append("Field 'title' must be a string of 4 to 220 characters.")
    elif _has_line_break(title):
        errors.append("Field 'title' must be a single line.")

    authors = data["authors"]
    if not isinstance(authors, list) or not (1 <= len(authors) <= 50):
        errors.append("Field 'authors' must be a list of 1 to 50 names.")
    elif any(
        not isinstance(author, str)
        or not author.strip()
        or _has_line_break(author)
        for author in authors
    ):
        errors.append("Every author must be a single-line non-empty string.")

    raw_date = data["date"]
    parsed_date: date | None = None
    if isinstance(raw_date, datetime):
        errors.append("Field 'date' must use YYYY-MM-DD format.")
    elif isinstance(raw_date, date):
        parsed_date = raw_date
    elif isinstance(raw_date, str) and re.match(r"^\d{4}-\d{2}-\d{2}$", raw_date):
        try:
            parsed_date = date.fromisoformat(raw_date)
        except ValueError:
            errors.append(f"Field 'date' is not a valid calendar date: '{raw_date}'.")
    else:
        errors.append("Field 'date' must use YYYY-MM-DD format.")
    if parsed_date is not None:
        reference = today or date.today()
        if parsed_date < date(2000, 1, 1):
            errors.append("Field 'date' must be on or after 2000-01-01.")
        if parsed_date > reference + timedelta(days=1):
            errors.append(f"Field 'date' cannot be in the future: {raw_date}.")
        if isinstance(raw_date, date) and not isinstance(raw_date, datetime):
            errors.append("Field 'date' must be written as a YYYY-MM-DD string.")

    venue = data["venue"]
    if not isinstance(venue, str) or not (1 <= len(venue.strip()) <= 120):
        errors.append("Field 'venue' must be a non-empty string of at most 120 characters.")
    elif _has_line_break(venue):
        errors.append("Field 'venue' must be a single line.")

    url = data["url"]
    if not is_valid_http_url(url):
        errors.append("Field 'url' must be an absolute http(s) URL.")

    tldr = data["tldr"]
    if not isinstance(tldr, str):
        errors.append("Field 'tldr' must be a string.")
    else:
        stripped = tldr.strip()
        if stripped.lower() in PLACEHOLDER_TLDRS or re.search(r"\b(todo|tbd)\b", stripped, re.I):
            errors.append("Field 'tldr' still contains a placeholder.")
        if _has_line_break(stripped):
            errors.append("Field 'tldr' must be a single line.")
        if not (30 <= len(stripped) <= 450):
            errors.append("Field 'tldr' must be 30 to 450 characters.")
        if not re.search(r"[.。]$", stripped):
            errors.append("Field 'tldr' must end with a period.")
        if len(split_sentences(stripped)) > 3:
            errors.append("Field 'tldr' should be a concise summary (at most three sentences).")

    tags = data["tags"]
    if not isinstance(tags, list) or not (1 <= len(tags) <= 10):
        errors.append("Field 'tags' must be a list of 1 to 10 tag IDs.")
    else:
        if any(
            tag == other_tag
            for index, tag in enumerate(tags)
            for other_tag in tags[index + 1 :]
        ):
            errors.append("Field 'tags' contains duplicate tag IDs.")
        for tag in tags:
            if not isinstance(tag, str):
                errors.append(f"Field 'tags' entries must be strings; got {tag!r}.")
            elif "/" not in tag:
                errors.append(f"Tag '{tag}' must use the form dimension/slug.")
            elif tag_ids is not None and tag not in tag_ids:
                errors.append(f"Unknown tag '{tag}'; add it to data/taxonomy.yml first.")
        if not any(isinstance(tag, str) and tag.startswith("topic/") for tag in tags):
            errors.append("Field 'tags' must include at least one topic/* tag.")
        if (
            isinstance(source_type, str)
            and source_type in {"social", "video"}
            and not any(isinstance(tag, str) and tag.startswith("platform/") for tag in tags)
        ):
            errors.append("Social and video entries must include at least one platform/* tag.")

    links = data.get("links", {})
    if links is None:
        links = {}
    if not isinstance(links, dict):
        errors.append("Field 'links' must be a mapping when present.")
    else:
        for key, value in links.items():
            if key not in LINK_KEYS and not (
                isinstance(key, str) and BENCHMARK_KEY.fullmatch(key)
            ):
                errors.append(
                    f"Unknown link key '{key}'; allowed: {', '.join(LINK_KEYS)}, benchmark/<name>."
                )
            elif not is_valid_http_url(value):
                errors.append(f"Link '{key}' must be an absolute http(s) URL.")

    arxiv = data.get("arxiv")
    if arxiv is not None and (
        not isinstance(arxiv, str) or not ARXIV_PATTERN.fullmatch(arxiv)
    ):
        errors.append("Field 'arxiv' must be an arXiv identifier such as 2610.02459.")
    doi = data.get("doi")
    if doi is not None and (not isinstance(doi, str) or not DOI_PATTERN.fullmatch(doi)):
        errors.append("Field 'doi' must be a valid DOI such as 10.1234/example.")
    language = data.get("language", "en")
    if not isinstance(language, str) or not LANGUAGE_PATTERN.fullmatch(language):
        errors.append("Field 'language' must be a language code such as 'en' or 'zh'.")
    featured = data.get("featured", False)
    if not isinstance(featured, bool):
        errors.append("Field 'featured' must be true or false.")

    return errors


def parse_entry(
    data: dict[str, Any],
    *,
    tag_ids: set[str] | None = None,
    today: date | None = None,
    expected_id: str | None = None,
    expected_source_type: str | None = None,
) -> tuple[Entry | None, list[str]]:
    """Validate and convert a raw mapping into an Entry.

    Args:
        data: Parsed YAML mapping for one entry.
        tag_ids: Known tag IDs from the taxonomy.
        today: Reference date for future-date checks.
        expected_id: Filename stem that the entry id must match.
        expected_source_type: Directory source type that the entry must match.

    Returns:
        tuple[Entry | None, list[str]]: Parsed entry on success, otherwise None, plus errors.

    Examples:
        ```python
        parse_entry(raw, tag_ids={"topic/manipulation"})
        ```
    """
    errors = validate_entry(
        data,
        tag_ids=tag_ids,
        today=today,
        expected_id=expected_id,
        expected_source_type=expected_source_type,
    )
    if errors:
        return None, errors

    links = data.get("links") or {}
    entry = Entry(
        id=data["id"],
        source_type=data["source_type"],
        kind=data["kind"],
        title=data["title"].strip(),
        authors=tuple(author.strip() for author in data["authors"]),
        date=str(data["date"]),
        venue=data["venue"].strip(),
        venue_type=data["venue_type"],
        url=data["url"].strip(),
        tldr=data["tldr"].strip(),
        tags=tuple(data["tags"]),
        links={key: value.strip() for key, value in links.items()},
        arxiv=data.get("arxiv"),
        doi=data.get("doi"),
        language=data.get("language", "en"),
        featured=bool(data.get("featured", False)),
    )
    if data["source_type"] == "journal" and entry.arxiv is None:
        derived_arxiv = arxiv_id_from_url(entry.url)
        if derived_arxiv is not None:
            entry = Entry(**{**entry.__dict__, "arxiv": derived_arxiv})
    return entry, []


def find_duplicate_errors(entries: list[Entry]) -> list[str]:
    """Report duplicate ids, URLs, and arXiv identifiers across entries.

    Args:
        entries: All parsed entries.

    Returns:
        list[str]: Duplicate diagnostics; empty when all identifiers are unique.

    Examples:
        ```python
        find_duplicate_errors([entry_a, entry_b])
        ```
    """
    errors: list[str] = []
    seen_ids: dict[str, str] = {}
    seen_urls: dict[str, str] = {}
    seen_arxiv: dict[str, str] = {}
    for entry in entries:
        if entry.id in seen_ids:
            errors.append(f"Duplicate entry id '{entry.id}'.")
        seen_ids[entry.id] = entry.id
        normalized = normalize_url(entry.url)
        if normalized in seen_urls:
            errors.append(
                f"Duplicate URL: '{entry.id}' and '{seen_urls[normalized]}' both use {entry.url}."
            )
        seen_urls[normalized] = entry.id
        if entry.arxiv:
            base = entry.arxiv.split("v")[0]
            if base in seen_arxiv:
                errors.append(
                    f"Duplicate arXiv id {base}: '{entry.id}' and '{seen_arxiv[base]}'."
                )
            seen_arxiv[base] = entry.id
    return errors
