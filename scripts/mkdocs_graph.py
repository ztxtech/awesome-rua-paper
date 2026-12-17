"""Finalize the generated MkDocs site output after upstream plugins run."""

from __future__ import annotations

import html
import json
from collections import Counter
from pathlib import Path
from typing import Any


def _node_sort_key(value: str) -> tuple[int, str]:
    """Sort numeric plugin node IDs deterministically.

    Args:
        value: Node ID emitted by the graph plugin.

    Returns:
        tuple[int, str]: Numeric IDs first in zero-padded order, followed by
        non-numeric IDs in lexical order.

    Examples:
        ```python
        sorted(["10", "2"], key=_node_sort_key)
        # ['2', '10']
        ```
    """
    if value.isdigit():
        return (0, value.zfill(20))
    return (1, value)


def _normalise_graph(graph: dict[str, Any]) -> dict[str, Any]:
    """Deduplicate undirected edges and cap node sizes.

    The upstream plugin increments a node's symbol size for every parsed link.
    Card pages contain repeated secondary links, and reciprocal links are stored
    twice, which can inflate hub nodes beyond the canvas. This transformation
    keeps one undirected edge per pair and derives a readable size from degree.

    Args:
        graph: Mapping with ``nodes`` and ``links`` lists from the plugin.

    Returns:
        dict[str, Any]: Graph with unique undirected links and normalized sizes.

    Examples:
        ```python
        clean = _normalise_graph({"nodes": [], "links": []})
        clean["links"]
        # []
        ```
    """
    nodes: list[dict[str, Any]] = list(graph.get("nodes", []))
    node_ids = {str(node["id"]) for node in nodes}
    pairs: set[tuple[str, str]] = set()
    for link in graph.get("links", []):
        source = str(link.get("source", ""))
        target = str(link.get("target", ""))
        if source not in node_ids or target not in node_ids or source == target:
            continue
        ordered = sorted((source, target), key=_node_sort_key)
        pairs.add((ordered[0], ordered[1]))
    links = [
        {"source": source, "target": target}
        for source, target in sorted(
            pairs,
            key=lambda pair: (_node_sort_key(pair[0]), _node_sort_key(pair[1])),
        )
    ]
    degrees: Counter[str] = Counter()
    for link in links:
        degrees[link["source"]] += 1
        degrees[link["target"]] += 1
    for node in nodes:
        degree = degrees[str(node["id"])]
        node["symbolSize"] = round(7.0 + min(20.0, (degree**0.58) * 1.7), 1)
        if isinstance(node.get("name"), str):
            node["name"] = html.unescape(node["name"])
    return {"nodes": nodes, "links": links}


def on_files(files: Any, config: dict[str, Any], **kwargs: Any) -> Any:
    """Remove the navigation-only ``SUMMARY.md`` page after literate-nav runs.

    The literate-nav plugin reads ``SUMMARY.md`` during its own ``on_files``
    callback. Removing the file only in a later callback preserves the generated
    navigation while keeping the navigation source out of rendered pages,
    search, and the sitemap.

    Args:
        files: Mutable MkDocs file collection.
        config: Active MkDocs configuration mapping; unused.
        **kwargs: Event context supplied by MkDocs and intentionally unused.

    Returns:
        Any: The same MkDocs file collection after removing ``SUMMARY.md``.

    Examples:
        ```python
        class File:
            src_uri = "SUMMARY.md"

        class Files(list):
            pass

        on_files(Files([File()]), {})
        ```
    """
    del config, kwargs
    for file in list(files):
        if getattr(file, "src_uri", None) == "SUMMARY.md":
            files.remove(file)
            break
    return files


on_files.mkdocs_priority = -110


def on_post_build(config: dict[str, Any], **kwargs: Any) -> None:
    """Normalize the graph JSON after MkDocs has written the site.

    Args:
        config: Active MkDocs configuration mapping.
        **kwargs: Event context supplied by MkDocs and intentionally unused.

    Returns:
        None: Rewrites the generated graph in place when it exists.

    Examples:
        ```python
        on_post_build({"site_dir": "site"})
        ```
    """
    graph_path = Path(config["site_dir"]) / "assets" / "javascripts" / "graph.json"
    if not graph_path.exists():
        return
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    graph_path.write_text(
        json.dumps(_normalise_graph(graph), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
