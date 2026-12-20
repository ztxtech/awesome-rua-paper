---
title: Knowledge graph
description: Explore papers, source families, and technical topics as an interactive network.
graph: false
hide:
  - toc
---

# Knowledge graph

<div class="rua-explorer">
  <div class="rua-plot">
    <div class="rua-plot-bar">
      <span id="rua-stats">Loading graph…</span>
    </div>
    <div class="rua-map" role="img" aria-label="Research network. Select a node or use the list to explore its connections."></div>
    <div class="rua-plot-caption">Select a node to see connections. Drag to pan.</div>
  </div>
  <div class="rua-browser" role="region" aria-label="Explore graph nodes">
    <div class="rua-selection" hidden>
      <button type="button" id="rua-back">← All nodes</button>
      <strong id="rua-title"></strong>
      <a id="rua-open"></a>
    </div>
    <input id="rua-filter" type="search" aria-label="Search graph nodes" placeholder="Find a paper, topic or source" autocomplete="off">
    <div id="rua-match" role="status"></div>
    <div id="rua-results"></div>
  </div>
</div>

[Explore the library](explore.md){ .md-button } [Browse the topic atlas](topics.md){ .md-button }

## Explore the network

Search for a title or browse the list beside the map. The numbers show how
many direct connections each item has. Choose a result to focus on its
neighbours, then follow a connection or use the **Open** link to read the page.

**All nodes** restores the full map. Press **Escape** to clear a search or
leave a selection. The crosshair resets zoom and position. The compact graph
on a paper or topic page shows its immediate neighbours.

!!! tip "What is connected"
    Each paper connects to its source family, technical-topic tags, and nearest
    related work. Source pages connect to their papers and frequent topics. Topic
    pages connect to papers and frequently co-occurring topics. High-volume
    artifact and platform tags remain visible on pages and in search, but stay out
    of the global graph so the conceptual map is easier to read.

## Read the network

<div class="grid cards rua-help-grid" markdown>

-   :material-file-document-outline: **Paper and media pages**

    ---

    The full catalogue entry. It carries the editorial TLDR, source, facts,
    identifiers, tags, citation data, related work, and a copy-ready BibTeX record.

-   :material-folder-open-outline: **Source families**

    ---

    Journal, Conference, Blog, Social Media, and Video Platform. These hubs make
    it easy to see where a body of work is being published.

-   :material-shape-outline: **Technical topics**

    ---

    The shared vocabulary for problems and approaches. Topic edges are weighted
    toward shared research concepts, making clusters more useful than raw tag
    frequency alone.

</div>

## Accessibility and fallbacks

The graph canvas is a visual exploration tool, not the only route to the data.
Use Tab to move through the list and Enter to select an item. Every node has a
page with ordinary links. The header search covers the full text of the site.

## Open-source components

The page uses [Material for MkDocs](https://squidfunk.github.io/mkdocs-material/)
for the theme and search, the
[Obsidian Interactive Graph plugin](https://github.com/daxcore/mkdocs-obsidian-interactive-graph-plugin)
for graph discovery, and locally served
[Apache ECharts](https://echarts.apache.org/) for rendering.
Exact versions, licenses, and integrity hashes are listed in
[Third-party components](THIRD_PARTY.md).
