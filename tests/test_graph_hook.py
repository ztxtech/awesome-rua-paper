"""Tests for build-time normalization of the MkDocs graph dataset."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]


def load_graph_hook() -> ModuleType:
    """Load the MkDocs hook module directly without installing documentation deps.

    Args:
        None.

    Returns:
        ModuleType: Imported ``scripts/mkdocs_graph.py`` module.

    Examples:
        ```python
        hook = load_graph_hook()
        ```
    """
    path = REPO_ROOT / "scripts" / "mkdocs_graph.py"
    spec = importlib.util.spec_from_file_location("rua_mkdocs_graph", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_normalise_graph_deduplicates_reciprocal_edges_and_caps_sizes() -> None:
    """Reciprocal and repeated links become one edge and node sizes stay readable.

    Args:
        None.

    Returns:
        None: Asserts edge identity, ordering, idempotence, and size bounds.

    Examples:
        ```python
        test_normalise_graph_deduplicates_reciprocal_edges_and_caps_sizes()
        ```
    """
    hook = load_graph_hook()
    graph = {
        "nodes": [
            {"id": "1", "name": "Hub"},
            {"id": "2", "name": "A &amp; B"},
            {"id": "3", "name": "Leaf"},
            {"id": "4", "name": "Isolated"},
        ],
        "links": [
            {"source": "1", "target": "2"},
            {"source": "2", "target": "1"},
            {"source": "2", "target": "3"},
            {"source": "2", "target": "3"},
            {"source": "missing", "target": "1"},
            {"source": "1", "target": "1"},
        ],
    }
    clean = hook._normalise_graph(graph)
    assert clean["links"] == [
        {"source": "1", "target": "2"},
        {"source": "2", "target": "3"},
    ]
    sizes = {node["id"]: node["symbolSize"] for node in clean["nodes"]}
    assert sizes["4"] == 7.0
    assert sizes["2"] > sizes["1"] == sizes["3"]
    assert max(sizes.values()) <= 27.0
    assert next(node["name"] for node in clean["nodes"] if node["id"] == "2") == "A & B"
    assert hook._normalise_graph(clean) == clean


def test_post_build_rewrites_existing_graph_file(tmp_path: Path) -> None:
    """The MkDocs hook normalizes an existing site graph in place.

    Args:
        tmp_path: Pytest temporary directory.

    Returns:
        None: Asserts the written graph has one normalized edge.

    Examples:
        ```python
        test_post_build_rewrites_existing_graph_file(tmp_path)
        ```
    """
    hook = load_graph_hook()
    graph_path = tmp_path / "assets" / "javascripts" / "graph.json"
    graph_path.parent.mkdir(parents=True)
    graph_path.write_text(
        json.dumps(
            {
                "nodes": [{"id": "1", "name": "A"}, {"id": "2", "name": "B"}],
                "links": [
                    {"source": "1", "target": "2"},
                    {"source": "2", "target": "1"},
                ],
            }
        ),
        encoding="utf-8",
    )
    hook.on_post_build({"site_dir": str(tmp_path)})
    written = json.loads(graph_path.read_text(encoding="utf-8"))
    assert written["links"] == [{"source": "1", "target": "2"}]
    assert all(7.0 <= node["symbolSize"] <= 27.0 for node in written["nodes"])


def test_on_files_removes_only_generated_summary_after_literate_nav() -> None:
    """The navigation source is excluded from rendered site files.

    Args:
        None.

    Returns:
        None: Asserts callback order and selective file removal.

    Examples:
        ```python
        test_on_files_removes_only_generated_summary_after_literate_nav()
        ```
    """
    hook = load_graph_hook()

    class FakeFile:
        """Minimal file object exposing the attribute read by the hook.

        Args:
            src_uri: Documentation-relative file path.

        Examples:
            ```python
            FakeFile("SUMMARY.md")
            ```
        """

        def __init__(self, src_uri: str) -> None:
            self.src_uri = src_uri

    class FakeFiles(list):
        """List-like stand-in for MkDocs' ``Files`` collection."""

    summary = FakeFile("SUMMARY.md")
    index = FakeFile("index.md")
    files = FakeFiles([summary, index])

    assert getattr(hook.on_files, "mkdocs_priority", 0) == -110
    returned = hook.on_files(files, {})
    assert returned is files
    assert files == [index]
