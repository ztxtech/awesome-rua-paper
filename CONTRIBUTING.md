# Contributing to Awesome RUA Papers

Thanks for helping make this index more accurate and useful. Contributions of papers, projects, blog posts, talks, videos, corrections, documentation, and code are welcome.

## Scope

The collection covers **Robot-Use Agents (RUA)**: foundation-model agents that use tools, code, reusable skills, and execution feedback to operate robots. It also covers full-duplex models and real-time scheduling systems that make robot use practical, including streaming interaction, turn-taking, interruption, asynchronous work, protocol bridges, and multi-clock control.

Read [docs/CURATION.md](docs/CURATION.md) for inclusion and exclusion criteria, evidence standards, and editorial examples. Generic robotics papers with no agentic component, generic LLM agents without a robotics connection, and marketing-only posts are usually out of scope.

## Three Ways to Contribute

### 1. Submit an Entry with an Issue

Open the [submission form](https://github.com/ztxtech/awesome-rua-paper/issues/new/choose) and choose **Submit an entry**. The form asks for the source type, kind, title, authors, date, venue, venue type, canonical URL, one-sentence TLDR, tags, optional links, and verification evidence.

A maintainer or repository bot will review the submission and convert accepted items into a YAML file under `data/entries/<source-type>/`. You may also open a pull request yourself.

### 2. Add an Entry with a Pull Request

Add one YAML file under the matching directory:

- `data/entries/journal/` for journal articles and preprints
- `data/entries/conference/` for conference and workshop papers
- `data/entries/blog/` for blogs, reports, projects, model pages, and news
- `data/entries/social/` for social posts
- `data/entries/video/` for videos

The filename stem must match the entry `id`.

#### Local PR Workflow

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'

# Option A: copy the matching template and edit it
cp templates/journal.yml data/entries/journal/your-entry-id.yml

# Option B: generate a draft entry, then edit every field
python -m rua_awesome new \
  --source-type journal \
  --title "Your Entry Title" \
  --url "https://example.com/your-entry" \
  --id your-entry-id

# Edit the YAML file: title, authors, date, venue, venue_type, TLDR, tags, links
python -m rua_awesome validate
python -m rua_awesome build       # optional; inspect generated artifacts locally
```

`python -m rua_awesome new` is optional. It creates a draft with an `Anonymous` author, default venue fields, a placeholder TLDR, and minimal tags; none of those defaults should be submitted unchanged. `--author` is not a flag; `--authors` takes one or more names. Run `python -m rua_awesome new --help` for all options.

`validate` checks schema, taxonomy, duplicate ids, duplicate normalized URLs, duplicate arXiv ids, and metrics heat snapshots. `--check-urls` additionally makes HTTP requests and reports unreachable links as warnings:

```bash
python -m rua_awesome validate --check-urls
```

Do not edit `README.md`, `docs/TAGS.md`, `data/rua.sqlite`, `data/exports/*`, or `data/metrics.yml`. Generated files are rebuilt after merge, and the validation bot notes when metrics are pending. Open a pull request containing the entry YAML and any required taxonomy or documentation changes.

### 3. Report a Correction

Use the [correction form](https://github.com/ztxtech/awesome-rua-paper/issues/new/choose) for a wrong date, citation, heat score, TLDR, tag, or link. Include the entry URL or id and a public evidence URL. Maintainers verify the source, fix the YAML or automated metrics, and rebuild the affected artifacts.

## Full Entry Field Reference

| Field | Required | Rules and meaning |
| --- | --- | --- |
| `id` | Yes | Lowercase slug using letters, digits, and single hyphens: `^[a-z0-9]+(?:-[a-z0-9]+)*$`. Must be 3–80 characters, unique across the repository, and equal to the filename stem. |
| `source_type` | Yes | `journal`, `conference`, `blog`, `social`, or `video`. Must match the directory under `data/entries/`. |
| `kind` | Yes | What the item is. Must be compatible with `source_type` (see below). |
| `title` | Yes | Exact title on one line, 4–220 characters after trimming. |
| `authors` | Yes | YAML list of 1–50 non-empty names. People or organizations are allowed. |
| `date` | Yes | First public release date as a quoted `YYYY-MM-DD` string. Not before 2000-01-01 and not more than one day in the future. |
| `venue` | Yes | Journal, conference, blog, channel, platform, or publisher name; 1–120 characters. |
| `venue_type` | Yes | Must be compatible with `source_type` (see below). |
| `url` | Yes | Canonical primary URL using `http` or `https`, with a host and no spaces. |
| `tldr` | Yes | One neutral sentence, 30–450 characters, ending with `.` (or `。` for Chinese text). No `TODO`, `TBD`, or placeholder text; single line. |
| `tags` | Yes | Ordered list of 1–10 unique known tags in `dimension/slug` form. At least one `topic/*` tag is required. `social` and `video` entries require at least one `platform/*` tag. |
| `links` | No | Mapping of allowed extra links to absolute `http(s)` URLs. Omit or use `{}` if empty. |
| `arxiv` | No | arXiv identifier such as `2610.02459`. Include when the item has an arXiv record and the id is verified. |
| `doi` | No | DOI beginning with `10.`. Include only when verified. |
| `language` | No | Primary language code such as `en` or `zh`; defaults to `en`. |
| `featured` | No | Boolean; defaults to `false`. Use only for entries that meet the featured criteria in the curation guide. |

Allowed keys under `links`: `paper`, `code`, `project`, `video`, `demo`, `dataset`, `weights`, `social`, `blog`, `model`, `leaderboard`, `news`, `talk`, and `slides`.

Use `project` for the official website and `code` for the official repository.
Use `dataset`, `model`, `weights`, `demo`, and `leaderboard` for project resources.
For each external benchmark used in an evaluation, add a named link such as
`benchmark/LIBERO` under `links`. Use the benchmark maintainer's URL and verify
its use in the paper. These references appear in Resources and are excluded
from engagement metrics and duplicate matching.

Unknown fields are rejected. In particular, do not add citation, heat, signal, or generated-ID fields to an entry.

## Source Type Decision Matrix

Classify by where the item was published, not by the research topic.

| Item | `source_type` | `kind` | `venue_type` | Example venue |
| --- | --- | --- | --- | --- |
| Peer-reviewed journal article | `journal` | `paper` | `journal` | `IEEE Robotics and Automation Letters` |
| arXiv, technical report, or unrefereed preprint | `journal` | `paper` | `preprint` | `arXiv` |
| Conference paper | `conference` | `paper` | `conference` | `CoRL 2026` |
| Workshop paper | `conference` | `paper` | `workshop` | `RSS 2026 Workshop on ...` |
| Blog or company research post | `blog` | `blog` | `blog` | `Example Lab Blog` |
| Technical report or long explainer | `blog` | `report` | `report` | `Example Research` |
| Project or repository write-up | `blog` | `project` | `project` | `GitHub` or project site |
| Model/system launch page | `blog` | `model` | `model` | `Example AI` |
| News article | `blog` | `news` | `news` | `Example News` |
| X/Twitter, Hacker News, Reddit, forum post | `social` | `post` | `social` | `X / Twitter`, `Hacker News` |
| YouTube, Bilibili, or other video | `video` | `video` | `video` | `YouTube` |

## Venue Type Compatibility

The validator enforces these exact combinations:

| `source_type` | Allowed `kind` | Allowed `venue_type` |
| --- | --- | --- |
| `journal` | `paper` | `journal`, `preprint` |
| `conference` | `paper` | `conference`, `workshop` |
| `blog` | `blog`, `report`, `project`, `model`, `news` | `blog`, `report`, `project`, `model`, `news` |
| `social` | `post` | `social` |
| `video` | `video` | `video` |

If a paper is on arXiv but its formal acceptance is not verified, use `source_type: journal`, `venue: arXiv`, and `venue_type: preprint`. When the venue is later verified, a maintainer can move the entry to the conference directory or update the published venue fields.

## Editorial Rules and Style

### Dates

- Use the first public release date, not the date you found the item or a later repost date.
- Quote the value in YAML: `date: "2026-12-16"`. An unquoted YAML date can become a date object and is rejected.
- For arXiv, the v1 submission date is usually the correct date. For a journal or conference, use the publication or proceedings date that the evidence supports.

### Citations and Social Heat

Do not add citation counts, heat scores, or engagement signals to entry YAML, and do not manually edit `data/metrics.yml`. The repository refresh workflow collects them from public APIs and stores snapshots. A maintainer may mark a citation count as a manual correction in the metrics model when automated sources are wrong; report suspected errors through the correction form with evidence.

Heat is a weighted logarithmic summary of citations and public engagement. It is a discovery aid, not a quality rating. See [docs/DATA_MODEL.md](docs/DATA_MODEL.md#supported-signals-and-weights) and [docs/CURATION.md](docs/CURATION.md#citations-social-heat-and-caveats).

### TLDR

Write one neutral sentence, 30–450 characters, ending with a period:

Good:

- "The paper describes an agent that writes executable robot-control programs and repairs them using execution feedback."
- "The project provides a protocol bridge for sending streaming language-agent commands to a simulated robot arm."
- "The benchmark compares code generation, planning, and skill orchestration across manipulation tasks."

Bad:

- "Revolutionary breakthrough that will change robotics forever!" — hype, no concrete claim, and no period.
- "A novel state-of-the-art framework." — too short and not informative.
- "We built an agent that can do everything." — first person, overclaiming, and no verifiable behavior.
- "Robots are useful. Agents are useful. Read this." — multiple sentences and vague.

Use concrete verbs and describe the artifact, method, result, or argument. Do not call something state-of-the-art unless the source provides a fair comparison.

### Tags

Tag IDs are namespaced as `dimension/slug`, and every tag must exist in [data/taxonomy.yml](data/taxonomy.yml). The generated reference is [docs/TAGS.md](docs/TAGS.md).

- Every entry needs at least one `topic/*` tag. Put the most important topic first.
- `social` and `video` entries must include at least one `platform/*` tag.
- Order tags by usefulness: primary `topic/*`, additional topics, `interface/*`, `media/*` or `system/*`, `artifact/*`, then `platform/*`.
- The README displays the first four tags, so do not lead with a generic artifact tag.
- Use 3–8 tags in most cases; the hard limit is 10. Never duplicate a tag.

Examples of valid taxonomy tags include `topic/robot-use-agents`, `topic/voice-agents`, `media/full-duplex`, `system/scheduling`, `interface/generated-code`, `artifact/paper`, `artifact/demo`, `platform/arxiv`, and `platform/official-blog`. Do not invent a tag in an entry; propose it in `data/taxonomy.yml` first.

### URLs and Evidence

Use a canonical primary URL. Put related code, project, video, dataset, weights, or social links under `links` with an allowed key. Verify that the URL resolves to the item and that the title, authors, date, venue, and claims in the TLDR are supported by the source. If the page is unavailable to automated checks but works in a browser, say so in the PR; `--check-urls` reports warnings rather than blocking on bot-blocking status codes.

## What the Bot Does

When you open or update a pull request, the **Validate PR** workflow runs lint, tests, schema validation, duplicate checks, and the dataset build with read-only repository permissions. It uploads a validation report and suggested labels.

After that run completes, **PR Bot** updates one comment on your pull request, identified by `<!-- rua-awesome-pr-bot -->`, with the validation result and applies suggested labels:

- `source:<source_type>`
- `kind:<kind>`
- `needs:review` for changed entries
- `needs:metrics` when a changed entry has no metrics record yet
- `area:taxonomy`, `area:docs`, `area:code`, or `area:automation` for other changed files

The bot never approves or merges a human pull request. A failed check does not mean the contribution is rejected; fix the reported errors and push another commit. The bot cannot see local files you did not commit.

Automated discovery pull requests use a different flow: they are built, validated, and tested inside the **Discover papers** workflow and are opened with `GITHUB_TOKEN`, so they do not trigger a separate `pull_request` validation run. See [docs/BOT.md](docs/BOT.md).

## Review Criteria

Maintainers review:

- relevance to RUA, full-duplex models, or real-time robot scheduling;
- a real primary URL and accurate date, title, authors, venue, and venue type;
- a neutral, single-sentence TLDR ending with a period;
- tags from the existing taxonomy, ordered usefully, with the required dimensions;
- no duplicate URL, arXiv id, or title;
- no manual changes to generated artifacts or metrics;
- clear evidence for corrections and a short reason for removals.

Small editorial fixes (a typo, a broken link, a missing tag) may be made by a maintainer during review. Substantive changes to the item's meaning or scope will be discussed in the pull request.

## Code and Documentation Contributions

Install the development dependencies and run the same checks as CI:

```bash
python -m pip install -e '.[dev]'
ruff check src tests
pytest -q
python -m rua_awesome validate
```

Code changes should preserve the existing architecture and CLI contracts, add or update offline tests for behavior changes, and avoid unrelated refactors. Documentation changes should stay consistent with the actual CLI flags, schema, workflows, and heat weights. If you change a workflow, test the YAML and update [docs/AUTOMATION.md](docs/AUTOMATION.md) or [docs/BOT.md](docs/BOT.md) when behavior changes.

Do not add credentials, private URLs, local developer paths, or third-party material you do not have permission to redistribute.

## License

Source code is released under the [MIT License](LICENSE). Curated data and documentation are released under [CC0 1.0](LICENSES/CC0-1.0.txt). By contributing, you agree that your code contribution is provided under the MIT License and your data/documentation contribution is provided under CC0 1.0, and that you have the right to submit it.
