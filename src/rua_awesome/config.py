"""Repository layout and shared constants.

Every command accepts an optional repository root so tests can build a temporary
copy without touching the working tree.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_VERSION = 1
USER_AGENT = "awesome-rua-paper/0.1 (+https://github.com/ztxtech/awesome-rua-paper)"
REPO_URL = "https://github.com/ztxtech/awesome-rua-paper"
WEBSITE_URL = "https://ztxtech.github.io/awesome-rua-paper/"


@dataclass(frozen=True)
class RepoPaths:
    """Resolved paths inside one repository tree.

    Attributes:
        root: Repository root directory.
        data_dir: Curated data directory.
        entries_dir: Directory with one YAML file per entry.
        taxonomy_path: Tag taxonomy YAML file.
        metrics_path: Metrics snapshot YAML file.
        db_path: Generated SQLite database.
        exports_dir: Generated JSON and CSV exports.
        docs_dir: Documentation directory.
        templates_dir: Entry templates directory.
        readme_path: Generated README file.
        tags_doc_path: Generated tag reference file.
        candidates_dir: Directory for discovery scratch files.

    Examples:
        ```python
        paths = RepoPaths.from_root(Path("."))
        paths.db_path.name
        ```
    """

    root: Path
    data_dir: Path
    entries_dir: Path
    taxonomy_path: Path
    metrics_path: Path
    db_path: Path
    exports_dir: Path
    docs_dir: Path
    templates_dir: Path
    readme_path: Path
    tags_doc_path: Path
    candidates_dir: Path

    @classmethod
    def from_root(cls, root: Path | str) -> RepoPaths:
        """Resolve all repository paths from a root directory.

        Args:
            root: Repository root or a path inside it.

        Returns:
            RepoPaths: Absolute paths for the repository.

        Examples:
            ```python
            RepoPaths.from_root("/tmp/repo").data_dir.name
            ```
        """
        base = Path(root).resolve()
        data_dir = base / "data"
        docs_dir = base / "docs"
        return cls(
            root=base,
            data_dir=data_dir,
            entries_dir=data_dir / "entries",
            taxonomy_path=data_dir / "taxonomy.yml",
            metrics_path=data_dir / "metrics.yml",
            db_path=data_dir / "rua.sqlite",
            exports_dir=data_dir / "exports",
            docs_dir=docs_dir,
            templates_dir=base / "templates",
            readme_path=base / "README.md",
            tags_doc_path=docs_dir / "TAGS.md",
            candidates_dir=data_dir / "candidates",
        )
