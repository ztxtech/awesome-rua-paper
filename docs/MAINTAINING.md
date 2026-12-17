# Maintaining the Repository

This guide is for maintainers who review entries, resolve validation failures, update the taxonomy, and operate the GitHub automation.

## Local Setup

Use Python 3.11 or newer. The workflows use Python 3.12.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev,docs]'
python -m rua_awesome validate
pytest -q
ruff check src tests scripts
python -m rua_awesome build
mkdocs build --strict
```

The package is installed in editable mode, so changes under `src/rua_awesome/` take effect immediately. `Makefile` provides the same common tasks:

```bash
make install
make validate
make build
make site
make test
make lint
make refresh
make discover DAYS=14 LIMIT=25
make query QUERY_ARGS='--source journal --sort heat --limit 10'
make clean-caches
```

`make` uses `.venv/bin/python` when it exists and otherwise falls back to `PYTHON` (default `python3`). Do not use `make build` or `make refresh` as part of a data-only pull request unless you intentionally want to regenerate local artifacts; automation rebuilds them after merge.

## Daily and Weekly Routine

Daily:

- Check the latest **Refresh metrics** run and its commit for unexpected failures or large metric drops.
- Check the latest **Discover papers** run and review the `bot/discover` pull request if one was opened.
- Check the latest **Deploy website** run and confirm the public landing page and one entry page load.
- Triage new submission and correction issues. Verify the primary source before converting an issue to a PR.

Weekly:

- Review open PR validation reports and apply editorial fixes for TLDR, date, venue, and tag quality.
- Review open `automation-failure` issues and re-run the affected workflow after resolving the cause.
- Skim taxonomy usage in `docs/TAGS.md`; merge near-duplicates and remove unused or misleading tags when there is a clear reason.
- Review dependency updates opened by Dependabot for `pip` and GitHub Actions, including the pinned website stack.

## Adding, Removing, and Renaming Entries

### Adding an Entry

1. Copy the matching file from `templates/` into `data/entries/<source_type>/`.
2. Set `id` to a unique slug and rename the file to `<id>.yml`. The filename stem must equal `id`.
3. Fill in verified metadata and an editorial TLDR. Use tags that already exist in `data/taxonomy.yml`.
4. Run `python -m rua_awesome validate`; optionally run `python -m rua_awesome validate --check-urls` for a link sanity check.
5. Open a pull request that changes only the entry YAML and, when necessary, taxonomy or docs.

`python -m rua_awesome new --source-type journal --title "..." --url "..."` can create a draft with defaults and a placeholder TLDR. It is a starting point only; edit every field before validation. A new entry does not need a `data/metrics.yml` record in the PR. Validation reports `needs:metrics`, and the general refresh or discovery flow creates default or current metrics.

### Removing an Entry

1. Delete the YAML file under `data/entries/<source_type>/`.
2. Run `python -m rua_awesome validate` and `python -m rua_awesome build`.
3. Open a pull request with the removal and a short reason in the description.

The metrics record for the removed id becomes a stale record. Validation emits a non-blocking warning and ignores it in generated output. A maintainer may delete the orphan `entries.<id>` block from `data/metrics.yml` in a maintenance change, or leave it untouched if the entry may return. Do not remove a record unless the id is no longer needed; `refresh` preserves records for unknown ids and repeats the warning.

### Renaming or Re-identifying an Entry

The `id` is a stable public identifier and is used in URLs, the SQLite primary key, and metrics keys. Rename only when the old id is misleading or conflicts.

1. Rename the YAML file and update `id` inside it.
2. Update any internal links or references if that entry is mentioned elsewhere.
3. Move its metrics key from the old id to the new id in a maintainer metrics change, or remove the old record and let discovery/refresh populate the new one.
4. Run `python -m rua_awesome validate` and `python -m rua_awesome build`.

If both the old and new ids exist during the transition, duplicate URL and arXiv checks still fail. Do not leave both files.

## Taxonomy Changes

Edit `data/taxonomy.yml` only when an existing tag cannot express the distinction cleanly. For every change:

1. Keep dimension keys and tag slugs lowercase and hyphenated.
2. Provide a short display `name` and a one-sentence `description`.
3. Check whether adding the tag requires changes to entries or templates.
4. Run `python -m rua_awesome validate` and `python -m rua_awesome build` if you want to inspect generated tag counts locally.
5. Do not edit `docs/TAGS.md`; the publish workflow regenerates it.

Renaming or removing a tag is a data migration: update every entry that references the old tag and the templates in the same pull request. Validation will fail while an entry references a missing tag.

## Regenerating Artifacts

The canonical build command is:

```bash
python -m rua_awesome build
```

It validates the repository, then writes:

- `data/rua.sqlite`
- `data/exports/entries.json`
- `data/exports/entries.csv`
- `data/exports/stats.json`
- `README.md`
- `docs/TAGS.md`
- `docs/index.md`, `docs/explore.md`, `docs/topics.md`, `docs/data.md`, and `docs/SUMMARY.md`
- `docs/entries/`, `docs/sources/`, and `docs/tags/`

`build` does not write `data/metrics.yml`. If a newly added entry has no metrics record, the build uses zeroed defaults and warns. Metrics are updated by `python -m rua_awesome refresh --max-workers 4` (or `--offline` for heat-only recomputation without network calls). The **Refresh metrics** workflow runs the full refresh daily, and **Publish dataset** rebuilds artifacts after merges. Never hand-edit generated files in a normal data PR; the generator overwrites them.

### Website Preview

The website is generated from the same validated YAML data. Run:

```bash
make site
```

The target rebuilds the dataset and then runs `mkdocs build --strict`, writing the production site to `site/`. The generated Markdown pages under `docs/entries/`, `docs/sources/`, and `docs/tags/`, together with `docs/index.md`, `docs/explore.md`, `docs/topics.md`, `docs/data.md`, and `docs/SUMMARY.md`, are not committed. Keep maintained pages such as `docs/graph.md`, `docs/contributing.md`, and `docs/THIRD_PARTY.md` in Git. The branded 404 page is a Material template under `docs/templates/site/404.html`; the template directory is excluded from published documentation pages.

The **Deploy website** workflow builds and publishes the same output to GitHub Pages after dataset, guide, configuration, or theme changes. Repository Settings > Pages must use **GitHub Actions** as the source. The graph is produced by `scripts/mkdocs_graph.py` from links in the generated pages; do not add custom browser JavaScript to adjust it.

## Troubleshooting Failed Workflows

| Symptom | Likely cause | Action |
| --- | --- | --- |
| `Validate PR` fails on schema, date, tags, or duplicates | Entry does not satisfy the validator | Read `.validation/report.md`, fix the YAML, push a new commit. Use `python -m rua_awesome validate --changed <path>` locally to iterate. |
| `Validate PR` fails on lint, tests, or the strict site build | Code, workflow, or documentation changed and broke the project checks | Run `ruff check src tests scripts`, `pytest -q`, and `make site` locally, fix the failure, and rerun. |
| `validation-report` artifact missing | An earlier step failed before validation wrote a file | Open the run logs. The workflow's fallback step should still upload a minimal report; if not, check Actions storage and permissions. |
| `PR Bot` did not comment | Artifact unavailable, no associated open PR, or bot token permissions changed | Open **PR Bot** runs, inspect the workflow-run event and logs, and verify `pull-requests: write`, `issues: write`, and `actions: read`. |
| `Refresh metrics` fails | Upstream API outage, rate limit, invalid `only` id, validation failure after refresh, or push conflict | Open the `automation-failure` issue and run logs. Fix the cause, then use **Re-run jobs** or run the workflow manually. Existing metrics are preserved on individual source failures. |
| `Publish dataset` fails | Validation failure, test failure, or generated changes conflict with a concurrent commit | Inspect the run, reproduce locally with `validate` and `build`, and rerun after the conflicting change lands. Do not force-push `main`. |
| `Deploy website` fails | Strict MkDocs validation failed, a page link is missing, or Pages is not configured for GitHub Actions | Run `make site` locally, fix the reported page or link, and confirm Settings > Pages > Source is GitHub Actions. |
| `Discover papers` created no PR | No new relevant papers were returned | Confirm the run succeeded and check its log summary. An empty result is a successful no-op. |
| `Discover papers` cannot create a PR | `GITHUB_TOKEN` is not allowed to create pull requests, or the branch cannot be pushed | Enable "Allow GitHub Actions to create and approve pull requests" in repository settings and verify `contents: write` and `pull-requests: write`. |
| `Discover papers` PR is open but no `Validate PR` check appears | PRs opened with `GITHUB_TOKEN` do not trigger `pull_request` workflows | Review the discovery run log and the PR's included validation/build output. Manually copy the branch and open a normal PR only if a separate validation run is required. |
| Auto-merge did not run | `RUA_AUTO_MERGE_DISCOVERED` is not exactly `true`, or branch protection blocks it | Check repository variables and branch protection. The failure is intentionally non-fatal; merge manually after review. |

When a workflow has a concurrency group, check whether an earlier run is still active. Publishing and metric refreshes do not cancel each other's in-progress work; discovery serializes its own runs. Do not delete workflow artifacts or generated commits just to make a check green; fix the source data and rerun.

## Repository Settings Recommendations

Configure the GitHub repository with:

- Default branch: `main`.
- Actions > General > Workflow permissions: allow read and write permissions so job-level `permissions:` blocks can grant writes; keep the default token permission as restrictive as the workflows allow.
- Enable "Allow GitHub Actions to create and approve pull requests" if the automated discovery PR should be created by `GITHUB_TOKEN`.
- Enable auto-merge for the repository if maintainers want eligible discovery PRs to merge after checks pass.
- Configure Pages with **GitHub Actions** as the source; the **Deploy website** workflow supplies the artifact.
- Enable Issues and issue forms; `blank_issues_enabled: false` in `.github/ISSUE_TEMPLATE/config.yml` directs users to the two templates.
- License display: keep the MIT `LICENSE` for code and the CC0-1.0 `LICENSES/CC0-1.0.txt` for curated data visible in the repository license metadata.
- Suggested repository topics: `awesome-list`, `awesome`, `robot-use-agents`, `full-duplex`, `sqlite`, `embodied-ai`.
- Optional repository variable `RUA_AUTO_MERGE_DISCOVERED`: set to `true` only when the automated discovery PRs have been reviewed and branch protection allows the workflow to merge them.
- Optional secrets: `SEMANTIC_SCHOLAR_API_KEY`, `OPENALEX_API_KEY`, and `HF_TOKEN`. Basic operation does not require them.

Enable branch protection on `main` that requires the **Validate PR** check for human pull requests. Be aware that a `bot/discover` PR created with `GITHUB_TOKEN` does not receive a separate `Validate PR` event; the discovery workflow performs validation and tests before opening it. If branch protection requires a status check that this PR cannot receive, leave auto-merge disabled and merge after reviewing the discovery run.

## Rollback and Recovery

- For a bad data commit, revert the entry or taxonomy change with `git revert <commit>` rather than rewriting public `main` history.
- For a bad generated-artifact commit, revert it or let the next **Publish dataset** run rebuild from the corrected canonical sources. Generated files are derived and can be regenerated.
- For a bad metrics refresh, revert the metrics commit if necessary; the next daily refresh will fetch current values again. A manual rerun can target one entry with the `only` input.
- For a failed or unwanted discovery PR, close it. The next run force-pushes the same `bot/discover` branch and updates or recreates the PR.
- After any rollback, run the local checks and confirm the next workflow run completes. Do not use force-push on `main` as a recovery shortcut.

## Repository Structure

```text
.github/                  Workflows, issue forms, PR template, Dependabot
assets/                   Repository artwork, including the README banner
data/entries/             Canonical entry YAML files by source type
data/taxonomy.yml         Canonical tag vocabulary
data/metrics.yml          Automated citation and engagement snapshot
data/rua.sqlite           Generated SQLite database
data/exports/             Generated JSON, CSV, and statistics exports
docs/                     Generated pages and tag reference, maintained guides, and static website assets
mkdocs.yml                Website navigation, theme, plugins, and strict validation settings
scripts/                  MkDocs graph build hook
src/rua_awesome/          Package source, CLI, validation, rendering, crawlers
templates/                Copyable entry examples for each source type
tests/                    Offline unit and regression tests
README.md                 Generated catalog
CONTRIBUTING.md           Contributor workflow and schema rules
Makefile                  Local task shortcuts
```
