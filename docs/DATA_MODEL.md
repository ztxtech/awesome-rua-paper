# Data Model

Awesome RUA Papers keeps a small, reviewable YAML source of truth and rebuilds every machine-readable artifact from it. Entry YAML files are edited by contributors and maintainers. SQLite, exports, the README, tag reference, and metrics snapshots are managed by the CLI and repository workflows.

## Canonical Sources and Generated Artifacts

| Path | Role | Edit directly? |
| --- | --- | --- |
| `data/entries/<source-type>/<id>.yml` | One curated entry per YAML file | Yes |
| `data/taxonomy.yml` | Namespaced tag vocabulary and dimension metadata | Yes |
| `templates/*.yml` | Copyable examples for the five source types | Yes |
| `data/metrics.yml` | Citations, engagement signals, and derived heat snapshots | No; refreshed by automation |
| `data/rua.sqlite` | Queryable SQLite database and optional FTS5 index | No; rebuilt by `build` |
| `data/exports/entries.json` | JSON array of entries with joined metrics | No; rebuilt by `build` |
| `data/exports/entries.csv` | Flattened CSV export | No; rebuilt by `build` |
| `data/exports/stats.json` | Dataset counts and aggregate statistics | No; rebuilt by `build` |
| `README.md` | Generated catalog, overview, and data-access guide | No; rebuilt by `build` |
| `docs/TAGS.md` | Generated tag reference with current counts | No; rebuilt by `build` |

`data/metrics.yml` is a separate automated snapshot rather than part of an entry file. Contributors must not add citation, heat, or signal fields to entry YAML. `build` validates metrics when present; missing records receive zeroed in-memory defaults so a newly added entry can still be built, and the warning is shown until metrics are populated.

## Entry YAML Schema

Every entry lives at `data/entries/<source_type>/<id>.yml` (or `.yaml`). The file is a YAML mapping containing only the fields below. Unknown fields are rejected so typos are visible.

| Field | Required | Type and rules |
| --- | --- | --- |
| `id` | Yes | Lowercase slug matching `^[a-z0-9]+(?:-[a-z0-9]+)*$`, 3–80 characters. It must equal the filename stem and be unique across all entries. |
| `source_type` | Yes | One of `journal`, `conference`, `blog`, `social`, `video`. It must match the parent directory. |
| `kind` | Yes | One of `paper`, `blog`, `report`, `project`, `model`, `news`, `post`, `video`, subject to the compatibility table below. |
| `title` | Yes | Single-line string, 4–220 characters after trimming. |
| `authors` | Yes | YAML list of 1–50 single-line non-empty author or organization names. |
| `date` | Yes | First public release date. Must be a quoted `YYYY-MM-DD` string, on or after 2000-01-01, and no later than tomorrow in the validator's reference timezone. Unquoted YAML dates are rejected. |
| `venue` | Yes | Single-line journal, conference, blog, channel, platform, or publisher name; 1–120 characters. |
| `venue_type` | Yes | One of the venue types allowed for the entry's `source_type`; see the compatibility table. |
| `url` | Yes | Canonical primary URL using `http` or `https`, with a host and no spaces. |
| `tldr` | Yes | Single line, 30–450 characters, ending with `.` or `。`. It must not contain a placeholder such as `TODO` or `TBD` and may not use more than three sentence-ending marks. The editorial style is one neutral sentence. |
| `tags` | Yes | Ordered list of 1–10 unique known tag IDs in `dimension/slug` form. At least one `topic/*` tag is required; `social` and `video` entries also require at least one `platform/*` tag. |
| `links` | No | Mapping of allowed extra-link keys to absolute `http(s)` URLs. Omit or use `{}` when there are no extra links. |
| `arxiv` | No | arXiv identifier matching the validator's arXiv pattern, for example `2610.02459`. If a journal entry uses an `arxiv.org/abs/` URL and omits this field, `parse_entry` derives it. |
| `doi` | No | Valid DOI string beginning with `10.` using standard DOI characters, such as `10.1234/example`. |
| `language` | No | Primary language code such as `en` or `zh`; defaults to `en`. It must match the validator's ISO-style language pattern. |
| `featured` | No | Boolean; defaults to `false`. Featured entries appear in a separate section of the generated README. |

Allowed `links` keys:

`paper`, `code`, `project`, `video`, `demo`, `dataset`, `weights`, `social`, `blog`, `model`, `leaderboard`, `news`, `talk`, `slides`.

Use `project` for the official website and `code` for the official repository.
Use `dataset`, `model`, `weights`, `demo`, and `leaderboard` for project resources.
For each external benchmark used in an evaluation, add a named link such as
`benchmark/LIBERO` under `links`. Use the benchmark maintainer's URL and verify
its use in the paper. These references appear in Resources and are excluded
from engagement metrics and duplicate matching.

### Source Type, Kind, and Venue Type Compatibility

| `source_type` | Allowed `kind` values | Allowed `venue_type` values | Directory |
| --- | --- | --- | --- |
| `journal` | `paper` | `journal`, `preprint` | `data/entries/journal/` |
| `conference` | `paper` | `conference`, `workshop` | `data/entries/conference/` |
| `blog` | `blog`, `report`, `project`, `model`, `news` | `blog`, `report`, `project`, `model`, `news` | `data/entries/blog/` |
| `social` | `post` | `social` | `data/entries/social/` |
| `video` | `video` | `video` | `data/entries/video/` |

The parser enforces these combinations:

- `paper` is valid only for `journal` or `conference`.
- `blog`, `report`, `project`, `model`, and `news` are valid only for `blog`.
- `post` is valid only for `social`.
- `video` is valid only for `video`.

### Example Entry

```yaml
id: example-rua-system
source_type: journal
kind: paper
title: Example Robot-Use Agent with Execution Feedback
authors:
  - Example Author
  - Example Organization
date: "2026-12-16"
venue: arXiv
venue_type: preprint
url: https://example.com/example-rua
tldr: The work describes a robot-use agent that writes and repairs control programs with execution feedback.
tags:
  - topic/robot-use-agents
  - interface/generated-code
  - artifact/paper
  - platform/arxiv
links:
  code: https://github.com/example/example-rua
arxiv: "2610.00000"
doi: null
language: en
featured: false
```

The example values are illustrative. Replace every placeholder with verified facts and rename the file to match its `id`.

### Five Templates

`templates/journal.yml`, `templates/conference.yml`, `templates/blog.yml`, `templates/social.yml`, and `templates/video.yml` contain copyable, schema-valid examples for each `source_type`. Each template comments the fields and shows the required tags for its source type. Copy the matching template to `data/entries/<source-type>/<id>.yml`, edit the values, and validate it.

## Taxonomy Schema

`data/taxonomy.yml` is a YAML mapping with `schema_version: 1` and a non-empty `dimensions` mapping. Each dimension key must be a lowercase slug and contains:

```yaml
dimensions:
  topic:
    name: Technical topic
    description: Research area, problem setting, or subfield.
    tags:
      robot-use-agents:
        name: Robot-use agents
        description: Foundation-model agents that operate robots through tools, code, or learned skills.
```

Tag IDs are formed as `<dimension>/<slug>`. Every dimension needs a unique key, a non-empty `name`, a non-empty `description`, and a non-empty `tags` mapping. Every tag needs a non-empty `name` and `description`. Tags are ordered by their position in the YAML; that order is used when rendering `docs/TAGS.md`.

The current dimensions are `topic` (research topic), `interface` (action interface), `media` (modality and interaction), `system` (scheduling and orchestration), `artifact` (what the item is), and `platform` (where it appeared). Unknown tag IDs in an entry are blocking validation errors. Add a tag to the taxonomy before referencing it in an entry. See [Adding a Tag](#adding-a-tag).

## Metrics YAML Schema

`data/metrics.yml` is a generated snapshot with this top-level shape:

```yaml
schema_version: 1
generated_at: "2026-12-16T15:00:00Z"
entries:
  example-rua-system:
    updated_at: "2026-12-16"
    citations:
      count: 12
      source: semantic_scholar
      updated_at: "2026-12-16"
      url: https://www.semanticscholar.org/
    heat:
      score: 13.4
      level: hot
      updated_at: "2026-12-16"
    signals:
      - source: github
        metric: stars
        value: 250
        url: https://github.com/example/example-rua
        collected_at: "2026-12-16T15:00:00Z"
```

Top-level rules:

- `schema_version` must be `1`.
- `generated_at` must be a non-empty ISO timestamp string.
- `entries` is a mapping from entry id to metrics record.

Record rules:

- `updated_at` is an ISO date (`YYYY-MM-DD`) or datetime string.
- `citations` is a mapping with `count` (non-negative integer), `source` (`semantic_scholar`, `openalex`, `crossref`, `manual`, or `none`), optional `updated_at`, and optional `http(s)` `url`.
- Automated citation source priority is `semantic_scholar > openalex > crossref > none`; fallback responses cannot replace a previously stored higher-priority count, `manual` is immutable, and its snapshot date advances only when a fetched result is accepted.
- `heat` is a mapping with `score` (non-negative number), `level` (`cold`, `warm`, `hot`, or `blazing`), and optional `updated_at`.
- `signals` is a list of unique `(source, metric)` pairs. Every signal requires a supported pair and a non-negative numeric `value`; optional `url` and `collected_at` fields are strings when present.
- Under strict validation, the stored heat score must be within `0.06` of the recomputed score and the level must match. Run `python -m rua_awesome refresh` rather than editing heat by hand.

### Supported Signals and Weights

The heat formula is implemented in `src/rua_awesome/heat.py`. Each contribution is `weight * log10(1 + value)`; negative values are treated as zero, unknown signals are ignored, and the final score is rounded to one decimal place.

| Source | Metric | Weight |
| --- | --- | ---: |
| citations (special input) | citation count | 2.0 |
| `github` | `stars` | 2.2 |
| `github` | `forks` | 0.5 |
| `hacker_news` | `points` | 2.0 |
| `hacker_news` | `comments` | 0.6 |
| `reddit` | `score` | 1.5 |
| `reddit` | `comments` | 0.5 |
| `x` | `likes` | 1.5 |
| `x` | `reposts` | 1.2 |
| `x` | `replies` | 0.5 |
| `x` | `bookmarks` | 0.7 |
| `x` | `views` | 0.6 |
| `youtube` | `views` | 1.8 |
| `youtube` | `likes` | 0.5 |
| `youtube` | `comments` | 0.3 |
| `bilibili` | `views` | 1.8 |
| `bilibili` | `likes` | 0.5 |
| `bilibili` | `comments` | 0.3 |
| `huggingface` | `likes` | 1.0 |
| `huggingface` | `downloads` | 0.6 |

Heat levels use these thresholds: `cold` below 5.0, `warm` from 5.0 to 11.9, `hot` from 12.0 to 19.9, and `blazing` at 20.0 or above. Heat is a discovery aid, not a quality score.

## SQLite Schema

`data/rua.sqlite` is rebuilt atomically from validated YAML. It contains:

### `meta`

| Column | Meaning |
| --- | --- |
| `key` | Metadata key |
| `value` | Metadata value |

Keys include `schema_version`, `generated_at`, `entry_count`, `source_types`, and `fts_enabled`.

### `entries`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `TEXT PRIMARY KEY` | Entry id |
| `source_type` | `TEXT NOT NULL` | Checked against the five source types |
| `kind` | `TEXT NOT NULL` | Entry kind |
| `title` | `TEXT NOT NULL` | Display title |
| `authors` | `TEXT NOT NULL` | JSON array of author names |
| `date` | `TEXT NOT NULL` | `YYYY-MM-DD` |
| `venue` | `TEXT NOT NULL` | Venue or publisher |
| `venue_type` | `TEXT NOT NULL` | Venue type |
| `url` | `TEXT NOT NULL UNIQUE` | Canonical primary URL |
| `tldr` | `TEXT NOT NULL` | One-sentence summary |
| `links` | `TEXT NOT NULL` | JSON object of extra links |
| `arxiv_id` | `TEXT` | Optional arXiv id |
| `doi` | `TEXT` | Optional DOI |
| `language` | `TEXT NOT NULL DEFAULT 'en'` | Primary language code |
| `featured` | `INTEGER NOT NULL DEFAULT 0` | Boolean `0` or `1` |
| `citation_count` | `INTEGER NOT NULL DEFAULT 0` | Non-negative citation count |
| `citation_source` | `TEXT NOT NULL DEFAULT 'none'` | Citation source |
| `citation_updated_at` | `TEXT NOT NULL DEFAULT ''` | Citation snapshot date or timestamp |
| `heat_score` | `REAL NOT NULL DEFAULT 0` | Non-negative heat score |
| `heat_level` | `TEXT NOT NULL DEFAULT 'cold'` | `cold`, `warm`, `hot`, or `blazing` |
| `heat_updated_at` | `TEXT NOT NULL DEFAULT ''` | Heat snapshot date or timestamp |
| `tags` | `TEXT NOT NULL` | JSON array of ordered tag IDs |

### `tags`

| Column | Meaning |
| --- | --- |
| `id` | Full tag ID, primary key |
| `dimension` | Dimension key |
| `slug` | Tag slug within the dimension |
| `name` | Display name |
| `description` | One-sentence definition |
| `entry_count` | Number of entries using the tag |

### `entry_tags`

`entry_id` references `entries.id` with `ON DELETE CASCADE`; `tag_id` references `tags.id`. `position` preserves the ordered tag list. The primary key is `(entry_id, tag_id)`.

### `metrics`

| Column | Meaning |
| --- | --- |
| `id` | Autoincrement primary key |
| `entry_id` | Foreign key to `entries.id` |
| `source` | Signal source such as `github` |
| `metric` | Signal name such as `stars` |
| `value` | Non-negative numeric value |
| `url` | Optional source URL |
| `collected_at` | Optional collection timestamp |

The unique constraint is `(entry_id, source, metric)`.

### Full-Text Search

When the SQLite build supports FTS5, the database contains a virtual table:

```sql
CREATE VIRTUAL TABLE entries_fts USING fts5(
    id UNINDEXED,
    title,
    tldr,
    venue,
    authors,
    tags
);
```

The `meta.fts_enabled` value records whether FTS5 was available. On builds without FTS5, the remaining tables and indexes still work; use `LIKE` queries instead of `entries_fts`.

### Indexes

- `idx_entries_source_date` on `entries (source_type, date DESC)`
- `idx_entries_date` on `entries (date DESC)`
- `idx_entries_citations` on `entries (citation_count DESC)`
- `idx_entries_heat` on `entries (heat_score DESC)`
- `idx_entry_tags_tag` on `entry_tags (tag_id, entry_id)`
- `idx_metrics_entry` on `metrics (entry_id)`

## Exports

`data/exports/entries.json` is an array of flattened objects. Each object contains every entry field plus `citation_count`, `citation_source`, `citation_updated_at`, `heat_score`, `heat_level`, `heat_updated_at`, and `signals`.

`data/exports/entries.csv` contains these columns in order:

`id`, `source_type`, `kind`, `title`, `authors`, `date`, `venue`, `venue_type`, `url`, `tldr`, `tags`, `links`, `arxiv`, `doi`, `language`, `featured`, `citation_count`, `citation_source`, `citation_updated_at`, `heat_score`, `heat_level`, `heat_updated_at`.

In CSV, `authors` and `tags` are semicolon-separated, `links` is a JSON object, missing `arxiv`/`doi` are empty, and `featured` is `true` or `false`. Signals are available in JSON and SQLite, not in the CSV. CSV text cells that begin with `=`, `+`, `-`, `@`, a tab, or a line break are prefixed with a single quote (`'`) so spreadsheet applications open them as literal text instead of formulas; strip one leading quote to recover the stored value. `entries.json` and SQLite always keep the unstripped original text.

`data/exports/stats.json` contains `generated_at`, `total_entries`, `featured_entries`, `by_source_type`, `by_kind`, `by_venue_type`, `by_tag`, `top_tags` (up to 30 nonzero tags), `total_citations`, `entries_with_social_signals`, and `missing_metrics`.

## SQL Query Examples

```sql
-- Entries by source type
SELECT id, title, date
FROM entries
WHERE source_type = 'journal'
ORDER BY date DESC
LIMIT 10;

-- Entries carrying a specific tag
SELECT e.id, e.title, e.date
FROM entries AS e
JOIN entry_tags AS et ON et.entry_id = e.id
WHERE et.tag_id = 'topic/robot-use-agents'
ORDER BY e.date DESC;

-- Full-text search
SELECT id, title, date
FROM entries_fts
WHERE entries_fts MATCH '"full-duplex"'
LIMIT 10;

-- Most recent entries
SELECT id, source_type, title, date
FROM entries
ORDER BY date DESC
LIMIT 20;

-- Highest heat scores
SELECT id, title, heat_score, heat_level
FROM entries
ORDER BY heat_score DESC, citation_count DESC
LIMIT 20;

-- Most cited entries
SELECT id, title, citation_count, citation_source
FROM entries
ORDER BY citation_count DESC, date DESC
LIMIT 20;

-- Signals collected for one entry
SELECT source, metric, value, url
FROM metrics
WHERE entry_id = 'example-rua-system'
ORDER BY source, metric;
```

The same access patterns are available through the CLI:

```bash
python -m rua_awesome query --source journal --sort citations --limit 10
python -m rua_awesome query --tag topic/robot-use-agents
python -m rua_awesome query --search "full-duplex" --sort heat
```

## Validation Rules

`python -m rua_awesome validate` loads the taxonomy, every entry, and `data/metrics.yml`, then reports blocking errors and warnings. It supports `--base-ref`, repeatable `--changed`, `--check-urls`, `--url-timeout`, `--report PATH`, `--labels PATH`, and `--json`.

Blocking checks include:

- Unknown or missing entry fields; required-field types and lengths.
- `id` syntax, length, filename match, and global uniqueness.
- `source_type` matching the directory; `kind`, `source_type`, and `venue_type` compatibility.
- Date format, quoted-string requirement, minimum date, and future-date protection.
- URL and optional link URL validity.
- TLDR length, single-line form, placeholder rejection, punctuation, and sentence-count limit.
- Tag count, uniqueness, syntax, taxonomy membership, required `topic/*`, and platform requirements for social/video.
- arXiv and DOI syntax; language and featured types.
- Duplicate ids, duplicate normalized URLs, and duplicate arXiv base identifiers.
- Metrics schema, supported signals, unique signal pairs, and strict heat recomputation.

Non-blocking warnings include unknown directories or non-YAML files under `data/entries/`, metrics records for ids that do not exist (ignored until the entry returns), missing metrics records (zeroed defaults are used in a build), and failures found by optional `--check-urls`. URL statuses `401`, `403`, `405`, and `429` are treated as acceptable because many sites block automated clients.

## Rebuilding

Run from the repository root:

```bash
python -m rua_awesome validate
python -m rua_awesome build
```

`build` validates first and refuses to write artifacts when there are blocking errors. Otherwise it rebuilds `data/rua.sqlite` atomically, writes `data/exports/entries.json`, `data/exports/entries.csv`, and `data/exports/stats.json`, and regenerates `README.md` and `docs/TAGS.md`. It does not modify `data/metrics.yml`. Use `python -m rua_awesome refresh --offline` when only heat snapshots need recomputing without network access; the normal `refresh` command fetches citations and engagement signals and then rebuilds.

## Adding a Tag

1. Reuse an existing tag when its meaning is sufficient. Check `data/taxonomy.yml` and `docs/TAGS.md`.
2. Add the slug under the correct dimension with a short `name` and a one-sentence `description`.
3. Reference it as `dimension/slug` in one or more entries, placing important tags early.
4. Run `python -m rua_awesome validate` and, if entries changed, `python -m rua_awesome build`.
5. Commit the taxonomy and entry changes. Generated `docs/TAGS.md` is republished by automation.
