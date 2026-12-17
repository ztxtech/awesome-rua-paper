# Automation

Repository automation keeps the dataset validated, rebuilds generated artifacts, refreshes public metrics, deploys the website, and proposes newly discovered arXiv papers for review. Every workflow uses a least-privilege `GITHUB_TOKEN` permission block and stores its durable output in the repository, a pull request, or the Pages deployment artifact.

## Workflow Map

```mermaid
flowchart LR
    PR[Pull request] --> V[Validate PR]
    V -->|validation-report artifact| B[PR Bot]
    B -->|comment and labels| PR
    MAIN[Push to main] --> P[Publish dataset]
    P -->|generated artifacts| MAIN
    MAIN --> W[Deploy website]
    SCHED3[Daily 08:10 UTC] --> W
    SCHED1[Daily 06:17 UTC] --> R[Refresh metrics]
    R -->|metrics and generated artifacts| MAIN
    R -->|failure| FAIL[automation-failure issue]
    SCHED2[Daily 07:43 UTC] --> D[Discover papers]
    D -->|validated entries and artifacts| DISCOVER_PR[bot/discover PR]
    DISCOVER_PR -->|optional variable| MERGE[Squash merge]
```

| Workflow | Triggers | Permissions | Durable changes |
| --- | --- | --- | --- |
| `Validate PR` (`validate.yml`) | `pull_request` when relevant paths change | `contents: read` | Uploads `validation-report` artifact for 7 days; no repository write |
| `PR Bot` (`pr-bot.yml`) | `workflow_run` completion of `Validate PR` | `pull-requests: write`, `issues: write`, `actions: read` | Creates or updates one validation comment and applies labels |
| `Publish dataset` (`publish.yml`) | Push to `main` on dataset, source, template, project, or docs paths | `contents: write` | Commits generated artifacts to `main` |
| `Deploy website` (`pages.yml`) | Push to `main` on dataset, site, or guide paths; daily schedule; `workflow_dispatch` | `contents: read`, `pages: write`, `id-token: write` | Uploads and deploys the generated site artifact to GitHub Pages |
| `Refresh metrics` (`refresh-metrics.yml`) | Daily schedule and `workflow_dispatch` | `contents: write`, `issues: write` | Commits metrics and generated artifacts; opens or updates a failure issue |
| `Discover papers` (`discover.yml`) | Daily schedule and `workflow_dispatch` | `contents: write`, `pull-requests: write`, `issues: write` | Force-pushes `bot/discover`, creates or updates one PR, optionally squash-merges it |

All schedules use UTC. GitHub may delay scheduled jobs during periods of high load. Concurrency groups prevent overlapping runs for dataset publishing, metric refreshes, and discovery; validation cancels an older run for the same pull request when a newer commit arrives.

## Validate PR

The validation workflow runs for changes under `data/entries/**`, `data/taxonomy.yml`, `src/**`, `tests/**`, `docs/**`, `templates/**`, `pyproject.toml`, `mkdocs.yml`, and `.github/workflows/**`. It:

1. Checks out full history so the validator can compare against the pull request's base commit.
2. Installs the package with development and documentation dependencies.
3. Runs `ruff check src tests scripts` and `pytest -q`.
4. Runs `python -m rua_awesome validate --base-ref <base-sha> --report .validation/report.md --labels .validation/labels.json` even if an earlier step failed, capturing the exit code without losing the report.
5. Appends the report to the job summary. When validation passed, rebuilds the dataset and runs `python -m mkdocs build --strict` to catch broken website links before merge.
6. Fails the job when validation returned nonzero or another step failed.

A final `if: always()` step creates a minimal fallback report if an earlier failure prevented validation from writing one, so the artifact is available to PR Bot.

## PR Bot

`workflow_run` runs PR Bot in the base repository after **Validate PR** completes, including for pull requests from forks. The job does not check out or execute pull-request code. It downloads the `validation-report` artifact from the triggering run and uses the repository's write token to:

- Resolve the pull request from `workflow_run.pull_requests`, falling back to the open pull request associated with the triggering commit.
- Read `.validation/report.md`. If the artifact is missing, post a fallback message with the workflow conclusion and run URL.
- Update the existing comment authored by `github-actions[bot]` that contains `<!-- rua-awesome-pr-bot -->`, or create one.
- Read `.validation/labels.json` when present, create missing repository labels with `issues.createLabel`, and apply them with `issues.addLabels`.

See [BOT.md](BOT.md) for the exact label set and security model.

## Publish Dataset

A push to `main` that changes entries, taxonomy, Python source, entry templates, project metadata, or docs runs:

1. `python -m rua_awesome validate`
2. `python -m rua_awesome build`
3. `pytest -q`

Only when all steps pass does it commit changes to `data/rua.sqlite`, `data/exports/`, `README.md`, and `docs/TAGS.md`. The commit message is `chore(data): rebuild dataset artifacts [skip ci]`, which prevents the generated commit from retriggering the push workflow. If `main` has advanced, the job rebases before pushing. If there are no generated changes, it exits successfully without committing.

## Deploy Website

**Deploy website** publishes the public interactive catalogue at <https://ztxtech.github.io/awesome-rua-paper/>. It runs on relevant pushes to `main`, every day at **08:10 UTC**, and through `workflow_dispatch`. Pages must use **GitHub Actions** as its source.

The workflow:

1. Installs the package with the pinned `.[docs]` dependency set.
2. Validates the curated data and runs `python -m rua_awesome build` to generate SQLite, exports, README, tag reference, and website Markdown.
3. Runs `mkdocs build --strict`. Missing pages, navigation errors, and broken internal links fail the build.
4. Uploads `site/` as the Pages artifact and deploys it with the `github-pages` environment.

Generated pages remain ignored in Git. Every deployment is rebuilt from canonical YAML, maintained guides, and `mkdocs.yml`, so the website cannot drift from the database snapshot. The graph build hook merges duplicate links and normalizes node sizes before the upstream browser plugin renders the network.

## Refresh Metrics

The daily refresh runs at **06:17 UTC** and can be started manually with an optional `only` entry id. From the Actions tab, choose **Refresh metrics** > **Run workflow** and enter `only` when one record should be refreshed.

The command is:

```bash
python -m rua_awesome refresh --max-workers 4
# with a manual entry id:
python -m rua_awesome refresh --max-workers 4 --only example-entry-id
```

The job then validates, runs tests, and commits only `data/metrics.yml`, `data/rua.sqlite`, `data/exports/`, `README.md`, and `docs/TAGS.md` with `chore(metrics): refresh citations and social heat`. The commit deliberately has no `[skip ci]` marker because `Deploy website` listens to `data/metrics.yml`; pushing the refreshed snapshot immediately rebuilds the public site instead of waiting for the next daily deployment. It rebases and pushes `main`; if nothing changed, it exits successfully.

If the workflow fails, a final `if: failure()` step ensures the `automation-failure` label exists and opens or updates one open issue carrying `<!-- rua-awesome-automation-failure -->`. The issue includes the run URL, trigger, and commit. A later failure updates that issue instead of creating duplicates.

### Metric Sources

The refresh pipeline combines citation data with public engagement signals:

| Signal family | Source | Data collected |
| --- | --- | --- |
| Citations | Semantic Scholar Graph API, OpenAlex fallback when `OPENALEX_API_KEY` is configured, and Crossref for remaining DOI-bearing entries | Citation count for entries with an arXiv id or DOI |
| Code popularity | GitHub REST API | Stars and forks for repository links |
| Discussion | Hacker News Algolia API | Points and comments for an explicit HN item or a matching story |
| Discussion | Reddit JSON endpoint | Score and comments for explicit Reddit thread URLs |
| Social reach | FxTwitter API | Likes, reposts, replies, bookmarks, and views for X/Twitter status URLs |
| Video | YouTube watch page | Views for video URLs |
| Video | Bilibili web API | Views, likes, and comments for BV video URLs |
| Model artifacts | Hugging Face API | Likes and downloads for model or dataset URLs |

Semantic Scholar requests are batched in groups of at most 500 identifiers, and OpenAlex fallback requests are grouped in batches of up to 50 DOI queries. Crossref handles remaining DOI-bearing entries that still lack a citation result. Social fetchers run concurrently across entries, with the concurrency capped by `--max-workers`.

Citation results follow the fixed priority `semantic_scholar > openalex > crossref > none`.
A refresh may replace a stored count only with an equal- or higher-priority source, so a
temporary fallback to Crossref cannot downgrade an existing Semantic Scholar count.
Maintainer corrections with source `manual` are never replaced by an automated refresh.
The citation snapshot date advances only when a fetched result is accepted.

### Heat Formula

For citation count `C` and supported signal values `v_i` with weights `w_i`:

```text
heat = round(2.0 * log10(1 + C) + sum(w_i * log10(1 + v_i)), 1)
```

Negative inputs are treated as zero, unknown source/metric pairs are ignored, and the score is rounded to one decimal. The thresholds are:

| Level | Score range |
| --- | --- |
| `cold` | Below 5.0 |
| `warm` | 5.0 to 11.9 |
| `hot` | 12.0 to 19.9 |
| `blazing` | 20.0 and above |

The complete weight table is in [DATA_MODEL.md](DATA_MODEL.md#supported-signals-and-weights). Heat is a transparent engagement heuristic, not a quality rating.

## Discover Papers

The daily discovery run executes at **07:43 UTC** and accepts manual `days` and `limit` inputs. The defaults are 14 days and 25 entries:

```bash
python -m rua_awesome discover --days 14 --limit 25
```

Discovery queries the arXiv API with these keyword families:

- `all:"robot-use agent"`, `all:"robot-use agents"`, `all:"robot use agent"`, and `all:"robot use agents"`
- `all:"agentic robot"`, `all:"agentic robots"`, and `all:"agentic robotics"`
- `all:"robot harness"`, `all:"robot harnesses"`, and `all:"coding agent" AND all:robot`
- `all:"full-duplex" AND (all:robot OR all:"voice agent" OR all:omni OR all:interaction)`

Each query is sorted by submitted date, requests at most 100 records, and filters to `cs.RO`, `cs.AI`, `cs.CL`, `cs.LG`, `cs.HC`, `cs.CV`, `cs.SE`, `eess.SY`, and `eess.AS`. Records whose titles or abstracts match withdrawal language are skipped, and a keyword relevance check rejects unrelated results.

Incoming papers are deduplicated against existing entries and against each other by:

- arXiv base identifier with the version suffix removed,
- normalized canonical URL, and
- normalized title tokens.

New entries are created under `data/entries/journal/` as `journal`/`paper` entries with `venue: arXiv`, `venue_type: preprint`, the first public date, up to 20 authors plus `et al.`, a cleaned abstract contribution sentence as TLDR, and heuristic tags selected from the existing taxonomy. Tags always include a `topic/*` tag plus `artifact/paper` and `platform/arxiv`; additional tags, capped at seven total, may cover full-duplex interaction, real-time or streaming behavior, scheduling, cloud-edge routing, safety monitoring, VLA policies, manipulation, navigation, harnesses, code, datasets, benchmarks, surveys, or open-source releases. Default metrics records are added before the command rebuilds artifacts.

If new or modified files exist, the workflow creates a local `bot/discover` branch, commits all generated discovery changes, force-pushes that branch, and creates or updates one pull request titled `chore(discover): add auto-discovered RUA papers (<UTC date>)`. The PR body links the workflow run, reports changed and total entry counts, states that validation and tests passed, warns reviewers to check TLDRs and tags, and is labeled `auto-discovered`, `source:journal`, `needs:review`, and `needs:metrics`. If no files changed, the job exits successfully.

### Auto-Merge Variable

Set the repository variable `RUA_AUTO_MERGE_DISCOVERED` to the exact string `true` to let the discovery workflow run:

```bash
gh pr merge bot/discover --squash --delete-branch
```

If the variable is absent or has any other value, the PR stays open for manual review. Merge failures caused by branch protection, required reviews, or merge conflicts produce a warning and do not fail the discovery run.

### GITHUB_TOKEN Pull Requests

Pull requests opened with the repository `GITHUB_TOKEN` do not trigger `pull_request` workflows. For that reason, an automated discovery PR already contains built artifacts, and the **Discover papers** workflow validates and tests the generated dataset before creating or updating the PR. A reviewer can inspect the linked run, the PR diff, and the included artifact changes; rerunning **Validate PR** on a manual copy of the branch is optional.

## Rate Limits and Graceful Fallbacks

Network fetchers use the project user agent, bounded timeouts, and a small retry window for transient failures. HTTP 429, 500, 502, 503, and 504 responses are retried up to three attempts with short bounded backoff. arXiv discovery retries once per endpoint, with an HTTP fallback after an HTTPS failure. Individual source or entry failures are recorded without discarding existing metrics: if GitHub or YouTube is unavailable, the previous signals and citations remain in `data/metrics.yml` and the refresh reports an error count. Reddit may return a login wall or HTTP 403; this is handled as an empty result rather than a crash. OpenAlex is used only when `OPENALEX_API_KEY` is configured; Crossref is the final fallback for DOI-bearing entries. Discovery returns an empty result list with errors when the arXiv API is unavailable.

Optional repository secrets:

- `SEMANTIC_SCHOLAR_API_KEY` for higher Semantic Scholar limits.
- `OPENALEX_API_KEY` to enable the OpenAlex fallback.
- `HF_TOKEN` for Hugging Face API authentication.

`GITHUB_TOKEN` is provided by Actions automatically. Basic validation, building, testing, and the workflows themselves need no additional secrets; optional keys improve rate limits and enable fallbacks. Never put tokens in entry YAML, issue text, pull-request bodies, or repository files.

## Manual Runs and Re-runs

`Refresh metrics` and `Discover papers` define `workflow_dispatch`, so maintainers can run them manually from **Actions** with optional inputs. `Validate PR` runs on pull-request events; to repeat it, push a new commit or use **Re-run jobs** on an existing run from the Actions page. `PR Bot` runs automatically after a validation run completes and can also be re-run from its own workflow run. `Publish dataset` runs on qualifying pushes to `main`.

## Adding a Fetcher

To add a new public metric source:

1. Read `src/rua_awesome/heat.py` and add one or more `(source, metric)` weights to `WEIGHT_BY_SIGNAL`.
2. Add a crawler module under `src/rua_awesome/crawlers/` with pure parsing helpers, an injectable HTTP session or response fixture, deterministic signal ordering, and a bounded timeout/retry path.
3. Emit signals in the validated shape `{"source": ..., "metric": ..., "value": ..., "url": ..., "collected_at": ...}`. Preserve existing signals when a request fails.
4. Register the module in `src/rua_awesome/crawlers/metrics.py` and document the new weight in [DATA_MODEL.md](DATA_MODEL.md).
5. Add offline tests for parsing, failure handling, and heat recomputation; do not call live networks in unit tests.
6. Run `pytest -q`, `python -m rua_awesome validate`, and a bounded refresh against a temporary repository or selected entry before merging.
