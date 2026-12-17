---
title: Contribute
description: Suggest a paper, correct an entry, or improve the tools behind Awesome RUA Papers.
graph: false
hide:
  - toc
---

<section class="rua-page-intro" markdown>

<p class="rua-kicker">Make the atlas better</p>

# Contribute

Good additions are specific, verifiable, and useful to someone trying to understand
or build robot-use agents. The repository accepts papers, technical posts, demos,
videos, metadata corrections, and improvements to the data tooling.

[Open a contribution issue](https://github.com/ztxtech/awesome-rua-paper/issues/new/choose){ .md-button .md-button--primary }
[Read the repository guide](https://github.com/ztxtech/awesome-rua-paper/blob/main/CONTRIBUTING.md){ .md-button }

</section>

## What makes a strong entry

<div class="grid cards rua-help-grid" markdown>

-   :material-link-variant: **A stable primary source**

    ---

    Link to the paper, official project page, publication, or the original post.
    Prefer canonical publisher, arXiv, DOI, or project URLs over mirrors and
    trackers.

-   :material-format-quote-close: **A factual one-sentence TLDR**

    ---

    Describe the contribution in plain language. Avoid hype, unexplained acronyms,
    and claims that are not supported by the source.

-   :material-tag-multiple-outline: **Specific reusable tags**

    ---

    Use existing namespaced taxonomy tags. Start with the closest technical topic,
    then add interface, media, system, artifact, or platform terms when they add
    information.

-   :material-shield-check-outline: **A relevance check**

    ---

    Robot-Use Agents are foundation-model agents that act on robots through tools,
    code, skills, or learned policies. The list also includes the full-duplex
    interaction, real-time control, and harness work needed to make that practical.

</div>

## Three ways to help

### Suggest an entry

Open the **Suggest a resource** issue form and include the canonical URL, a short
reason, and the source family you think fits. Maintainers check duplicates, the
publication date, and whether the item adds something distinct.

### Correct or remove something

Open the **Correction** issue form when a title, author list, date, venue, link,
TLDR, or tag is wrong. Attach the authoritative source for the correction. Broken
or misattributed entries should be conservative: when the primary source cannot be
verified, say so instead of guessing.

### Improve the dataset or website

The repository contains the taxonomy, validator, SQLite builder, metric refresh
layer, exports, and static-site generator. Open a pull request with the smallest
change that solves the problem, add a regression test when behavior changes, and
run the local checks described in the repository guide.

## Editorial boundaries

- Entries are not ranked by quality. Citations and heat are discovery signals with
  explicit formulas; neither substitutes for reading the work.
- A commercial product can be included when it is a primary technical source and
  adds a distinct idea. Marketing pages without verifiable substance are excluded.
- Social posts and videos are included when they carry original demonstrations,
  interviews, analyses, or announcements from a primary author or organization.
- Withdrawn, retracted, or clearly superseded sources are corrected or removed
  rather than silently treated as current.
- Tag names describe what an item is or does. New tags need a clear definition and
  a reason that existing tags cannot express.

## Local checks

```bash
python -m pip install -e '.[dev,docs]'
python -m rua_awesome validate
python -m ruff check src tests scripts
python -m pytest -q
python -m rua_awesome build
mkdocs build --strict
```

The build regenerates the SQLite database, JSON and CSV exports, README, tag
reference, website pages, navigation, and graph input from the validated source
files. Never hand-edit a generated page.

## Code and data licenses

Curated data and documentation are released under **CC0 1.0**. Generator, tests,
and website code are released under the **MIT License**. By contributing, you
confirm that you have the right to publish the submitted text and metadata under
the same terms.
