---
name: ztxtech-rua-paper-curation
description: Curate and validate Robot-Use Agent (RUA) papers, projects, posts, and videos in the awesome-rua-paper repository using primary evidence and its canonical YAML data.
license: MIT
---

# RUA Paper Curation

Use this skill when deciding whether an item belongs in the Awesome RUA Papers index or preparing a curation change in this repository.

## Workflow

1. **Read the repository rules first.** From the repository root, consult `CONTRIBUTING.md`, `docs/CURATION.md`, `docs/DATA_MODEL.md`, the relevant file under `templates/`, and `data/taxonomy.yml`. Check the current CLI surface with `python -m rua_awesome --help`; consult a subcommand's `--help` before using unfamiliar options. Do not infer flags that help does not list.

2. **Verify scope and primary evidence.** Include work only when it has a meaningful robot-use agent connection: a foundation-model agent uses tools, code, reusable skills, or execution feedback to operate a robot. Relevant full-duplex and real-time scheduling work must support embodied or robot interaction. Exclude generic robotics without an agentic component, general-purpose agents without a robotics connection, and marketing or reposts without a concrete, verifiable source. Locate a public primary source or authoritative publication page. Verify the canonical URL, exact title, authors, first-public date, venue, and the facts stated in the TLDR. Prefer the primary record when sources disagree; record unresolved uncertainty for the reviewer instead of guessing.

3. **Classify by publication source, not subject.** Choose exactly one matching `source_type`, `kind`, and `venue_type`:

   | Published item | `source_type` | `kind` | `venue_type` |
   | --- | --- | --- | --- |
   | Journal article or unrefereed preprint (including arXiv) | `journal` | `paper` | `journal` or `preprint` |
   | Conference or workshop paper | `conference` | `paper` | `conference` or `workshop` |
   | Blog, report, project, model/system page, or news article | `blog` | `blog`, `report`, `project`, `model`, or `news` | `blog`, `report`, `project`, `model`, or `news` |
   | Social platform or forum post | `social` | `post` | `social` |
   | Video | `video` | `video` | `video` |

   A blog post describing a paper is a `blog` entry if the canonical URL points to the post. Use `journal`/`preprint` for arXiv work unless formal acceptance is verified. Follow the exact compatibility rules in `docs/CURATION.md` and the matching template.

4. **Check duplicates before editing.** Search all canonical entry YAML for the proposed `id`, normalized primary URL, arXiv identifier, and title. The id must match `^[a-z0-9]+(?:-[a-z0-9]+)*$`, be 3–80 characters long, and equal the filename stem. Validation blocks duplicate ids, normalized URLs, and arXiv ids. Check titles manually for duplicate or near-duplicate entries, since title duplication is an editorial check. Treat duplicates or near-duplicate announcements as a reason to stop and resolve whether the item is already represented. Run repository validation to check blocking duplicates alongside schema, taxonomy, and metrics consistency.

5. **Edit canonical data only.** Add or correct an entry only at `data/entries/<source_type>/<id>.yml`, using its matching template and replacing every illustrative value. Edit `data/taxonomy.yml` only when a genuinely useful tag is missing; use the existing dimension and tag schema and explain the need. Reuse known tags, put the main `topic/*` first, and include a `platform/*` tag for social and video entries. Keep the TLDR to one neutral English sentence of 30–450 characters ending in a period. Quote the verified `YYYY-MM-DD` date. Do not add citation, heat, or engagement metrics to entry YAML.

   Never hand-edit `README.md`, `docs/TAGS.md`, `data/rua.sqlite`, `data/exports/*`, generated website Markdown (`docs/index.md`, `docs/explore.md`, `docs/topics.md`, `docs/data.md`, and `docs/SUMMARY.md`), `docs/entries/`, `docs/sources/`, `docs/tags/`, or `data/metrics.yml`. `build` rewrites `data/rua.sqlite`, `data/exports/*`, `README.md`, `docs/TAGS.md`, `docs/index.md`, `docs/explore.md`, `docs/topics.md`, `docs/data.md`, `docs/SUMMARY.md`, `docs/entries/`, `docs/sources/`, and `docs/tags/`. It does not rewrite `data/metrics.yml`; metrics are maintained by metrics refresh and discover automation, and must not be hand-edited. If you need to inspect a build, run it in a disposable copy or isolated worktree; do not commit generated changes unless a maintainer requests them.

## Validate and inspect

Run commands from the repository root with the project's configured Python environment. The following command names and options are present in the CLI; check `--help` if the local version differs.

```bash
python -m rua_awesome validate
python -m rua_awesome build
python -m pytest -q
python -m rua_awesome query --search robot --limit 20
```

`validate` checks source data and blocks duplicate identifiers, normalized URLs, and arXiv identifiers alongside schema, taxonomy, and metrics errors. It does not determine duplicate titles; compare titles manually for duplicate or near-duplicate entries. `build` validates and regenerates `data/rua.sqlite`, `data/exports/*`, `README.md`, `docs/TAGS.md`, and the generated website files listed above, so use it only in an isolated copy when checking generated output. It does not rewrite `data/metrics.yml`. `python -m pytest -q` runs the repository test suite. `query` reads the built SQLite database; build a disposable copy first if it is missing or stale, and use only filters shown by `python -m rua_awesome query --help`.

Before reporting completion, check these concrete failure conditions:

- validation reports an invalid field, incompatible source classification, duplicate id/URL/arXiv id, unknown tag, or invalid metrics snapshot;
- the canonical URL does not resolve to the claimed item, or primary evidence does not support its title, author, date, venue, or TLDR;
- the entry file's directory, `source_type`, and id filename stem disagree;
- required tags are absent, tags are unknown or duplicated, the TLDR is not one neutral sentence, or a date is unquoted;
- generated files were changed by hand or accidentally included after a build, or `data/metrics.yml` was edited manually rather than maintained through its automation.

Resolve blocking failures before proposing the change. For unreachable links or conflicting evidence that cannot be resolved, state the exact item, source checked, and remaining uncertainty for maintainer review.

## Final report

Report the item and its primary evidence URL, the selected classification, the canonical YAML or taxonomy file changed, duplicate checks performed, and the results of validation and tests. State whether build was run in an isolated copy and whether its generated output was discarded. List unresolved evidence or validation failures explicitly; do not describe an unrun command as passed.
