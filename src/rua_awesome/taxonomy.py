"""Tag taxonomy loading and validation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .models import ID_PATTERN, LINE_BREAKS, ValidationError


@dataclass(frozen=True)
class Tag:
    """One namespaced taxonomy tag.

    Attributes:
        id: Full tag ID in ``dimension/slug`` form.
        dimension: Dimension key such as ``topic`` or ``artifact``.
        slug: Tag slug within the dimension.
        name: Short display name.
        description: One-sentence definition.
    """

    id: str
    dimension: str
    slug: str
    name: str
    description: str

    def to_dict(self) -> dict[str, str]:
        """Return a JSON-serializable view of the tag.

        Returns:
            dict[str, str]: Tag fields.

        Examples:
            ```python
            tag.to_dict()["id"]
            ```
        """
        return {
            "id": self.id,
            "dimension": self.dimension,
            "slug": self.slug,
            "name": self.name,
            "description": self.description,
        }


@dataclass(frozen=True)
class Taxonomy:
    """Complete tag vocabulary grouped by dimension.

    Attributes:
        schema_version: Taxonomy schema version.
        dimensions: Dimension metadata keyed by dimension key, preserving order.
        tags: Tag lookup keyed by full tag ID.
    """

    schema_version: int
    dimensions: dict[str, dict[str, str]]
    tags: dict[str, Tag]

    @property
    def tag_ids(self) -> set[str]:
        """Return all valid tag IDs.

        Returns:
            set[str]: Full tag IDs.

        Examples:
            ```python
            "topic/manipulation" in taxonomy.tag_ids
            ```
        """
        return set(self.tags)

    def dimension_tags(self, dimension: str) -> list[Tag]:
        """Return tags for one dimension in taxonomy order.

        Args:
            dimension: Dimension key.

        Returns:
            list[Tag]: Tags belonging to the dimension.

        Examples:
            ```python
            taxonomy.dimension_tags("topic")
            ```
        """
        return [tag for tag in self.tags.values() if tag.dimension == dimension]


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
    return any(character in LINE_BREAKS for character in value)


def load_taxonomy(path: Path | str) -> Taxonomy:
    """Load and validate the taxonomy YAML file.

    Args:
        path: Path to ``data/taxonomy.yml``.

    Returns:
        Taxonomy: Validated taxonomy.

    Raises:
        ValidationError: If the file is missing or malformed.

    Examples:
        ```python
        taxonomy = load_taxonomy("data/taxonomy.yml")
        ```
    """
    file_path = Path(path)
    if not file_path.exists():
        raise ValidationError([f"Taxonomy file not found: {file_path}"])
    try:
        raw: Any = yaml.safe_load(file_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValidationError([f"Taxonomy YAML is invalid: {exc}"]) from exc
    if not isinstance(raw, dict):
        raise ValidationError(["Taxonomy file must contain a mapping."])

    errors: list[str] = []
    schema_version = raw.get("schema_version")
    if (
        isinstance(schema_version, bool)
        or not isinstance(schema_version, int)
        or schema_version != 1
    ):
        errors.append("Taxonomy 'schema_version' must be 1.")
    dimensions_raw = raw.get("dimensions")
    if not isinstance(dimensions_raw, dict) or not dimensions_raw:
        raise ValidationError(errors + ["Taxonomy 'dimensions' must be a non-empty mapping."])

    dimensions: dict[str, dict[str, str]] = {}
    tags: dict[str, Tag] = {}
    for dimension, meta in dimensions_raw.items():
        if not isinstance(dimension, str) or not ID_PATTERN.fullmatch(dimension):
            errors.append(f"Invalid dimension key '{dimension}'.")
            continue
        if not isinstance(meta, dict):
            errors.append(f"Dimension '{dimension}' must be a mapping.")
            continue
        name = meta.get("name")
        description = meta.get("description")
        if not isinstance(name, str) or not name.strip():
            errors.append(f"Dimension '{dimension}' needs a non-empty 'name'.")
        elif _has_line_break(name):
            errors.append(f"Dimension '{dimension}' 'name' must be a single line.")
        if not isinstance(description, str) or not description.strip():
            errors.append(f"Dimension '{dimension}' needs a non-empty 'description'.")
        elif _has_line_break(description):
            errors.append(f"Dimension '{dimension}' 'description' must be a single line.")
        tag_map = meta.get("tags")
        if not isinstance(tag_map, dict) or not tag_map:
            errors.append(f"Dimension '{dimension}' needs a non-empty 'tags' mapping.")
            continue
        dimensions[dimension] = {
            "name": str(name).strip(),
            "description": str(description).strip(),
        }
        for slug, tag_meta in tag_map.items():
            if not isinstance(slug, str) or not ID_PATTERN.fullmatch(slug):
                errors.append(f"Invalid tag slug '{slug}' in dimension '{dimension}'.")
                continue
            if not isinstance(tag_meta, dict):
                errors.append(f"Tag '{dimension}/{slug}' must be a mapping.")
                continue
            tag_name = tag_meta.get("name")
            tag_description = tag_meta.get("description")
            if not isinstance(tag_name, str) or not tag_name.strip():
                errors.append(f"Tag '{dimension}/{slug}' needs a non-empty 'name'.")
                continue
            if _has_line_break(tag_name):
                errors.append(f"Tag '{dimension}/{slug}' 'name' must be a single line.")
                continue
            if not isinstance(tag_description, str) or not tag_description.strip():
                errors.append(f"Tag '{dimension}/{slug}' needs a non-empty 'description'.")
                continue
            if _has_line_break(tag_description):
                errors.append(f"Tag '{dimension}/{slug}' 'description' must be a single line.")
                continue
            tag_id = f"{dimension}/{slug}"
            if tag_id in tags:
                errors.append(f"Duplicate tag '{tag_id}'.")
                continue
            tags[tag_id] = Tag(
                id=tag_id,
                dimension=dimension,
                slug=slug,
                name=tag_name.strip(),
                description=tag_description.strip(),
            )

    if errors:
        raise ValidationError(errors)
    return Taxonomy(schema_version=1, dimensions=dimensions, tags=tags)


def parse_tag_ids(tags: list[str]) -> list[str]:
    """Normalize a list of tag IDs while preserving order.

    Args:
        tags: Raw tag IDs.

    Returns:
        list[str]: Stripped tag IDs without duplicates.

    Examples:
        ```python
        parse_tag_ids(["topic/manipulation", "topic/manipulation"])
        # ['topic/manipulation']
        ```
    """
    seen: set[str] = set()
    result: list[str] = []
    for tag in tags:
        cleaned = str(tag).strip().lower()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def tag_slug(tag_id: str) -> str:
    """Return the leaf slug for a tag ID.

    Args:
        tag_id: Full tag ID such as ``topic/manipulation``.

    Returns:
        str: Leaf slug such as ``manipulation``.

    Examples:
        ```python
        tag_slug("topic/manipulation")
        # 'manipulation'
        ```
    """
    return tag_id.split("/", 1)[-1]


def is_valid_tag_id(tag_id: str) -> bool:
    """Check the syntactic form of a namespaced tag ID.

    Args:
        tag_id: Candidate tag ID.

    Returns:
        bool: True when both dimension and slug match the slug pattern.

    Examples:
        ```python
        is_valid_tag_id("topic/manipulation")
        # True
        ```
    """
    if "/" not in tag_id:
        return False
    dimension, slug = tag_id.split("/", 1)
    return bool(re.match(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", dimension)) and bool(
        re.match(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", slug)
    )
