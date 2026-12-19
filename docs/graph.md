---
title: Knowledge graph
description: Explore papers, source families, and technical topics as an interactive network.
graph: false
hide:
  - toc
---

<section class="rua-page-intro" markdown>

<p class="rua-kicker">Interactive map</p>

# Knowledge graph

Explore the connections between papers, source families, and technical topics.
Drag to pan, zoom with the controls, or select a node to open its page.

</section>

<figure class="rua-network rua-network--full">
  <div class="rua-filter">
    <input id="rua-filter" type="search" aria-label="Filter graph by title" placeholder="Filter graph by title…">
    <output id="rua-match" for="rua-filter" aria-live="polite"></output>
  </div>
  <div class="rua-map" role="img" aria-label="Network of entries, sources and topics"></div>
</figure>

[Explore the library](explore.md){ .md-button .md-button--primary }
[Browse the topic atlas](topics.md){ .md-button }

## Open the graph

The inline map groups entries around five technical topics. Each line represents
a link between pages. Hover over a node to highlight its immediate neighbours.
Use the field above the map to show only matching titles.

- The compact graph in the right sidebar follows links one hop from the current
  paper or topic. It is the fastest way to see immediate neighbours.
- The graph icon near search opens the full atlas in a modal. Scroll to zoom, drag the
  canvas to pan, hover a node to isolate connected edges, and click a node to open
  its page.
- Use the search field at the top of the modal to filter by page title. Clear the
  field to restore the whole network. Press Escape or click outside the graph to close it.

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
Every node opens a normal page, every relationship is represented by an ordinary
link, and the header search covers the full text of the site. Keyboard users can
use navigation and search without entering the canvas.

## Open-source components

The page uses [Material for MkDocs](https://squidfunk.github.io/mkdocs-material/)
for the theme and search, the
[Obsidian Interactive Graph plugin](https://github.com/daxcore/mkdocs-obsidian-interactive-graph-plugin)
for graph discovery and rendering, and locally served
[Apache ECharts](https://echarts.apache.org/) and [jQuery](https://jquery.com/).
Exact versions, licenses, and integrity hashes are listed in
[Third-party components](THIRD_PARTY.md).
