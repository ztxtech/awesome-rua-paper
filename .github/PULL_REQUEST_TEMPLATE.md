## What changed

Describe the entries, taxonomy, code, or documentation changed in this pull request.

## Entry file paths

List each new or changed entry file, for example:

- `data/entries/journal/example-entry.yml`

## Checklist

- [ ] I added or changed one YAML file per entry, under `data/entries/<source-type>/`.
- [ ] I ran `python -m rua_awesome validate` locally and there are no blocking errors.
- [ ] Every TLDR is one neutral sentence ending with a period (30–450 characters).
- [ ] Every date uses quoted `YYYY-MM-DD` format.
- [ ] Every tag exists in `data/taxonomy.yml`; social and video entries include a `platform/*` tag.
- [ ] I did not manually edit generated files (`README.md`, `docs/TAGS.md`, `data/rua.sqlite`, `data/exports/*`, or `data/metrics.yml`).
- [ ] I did not add citation or social-heat fields to entry YAML files.
- [ ] I reviewed the source URL, title, authors, date, venue, and tags against a primary source.

## Notes for the bot and reviewers

The **Validate PR** workflow checks the YAML schema, taxonomy, duplicates, changed entries, lint, and tests. When it completes, **PR Bot** posts or updates one validation comment with the marker `<!-- rua-awesome-pr-bot -->` and applies suggested labels such as `source:*`, `kind:*`, `needs:review`, and `needs:metrics`.

Generated artifacts and metrics are rebuilt after merge by repository automation. You do not need to commit generated outputs in a data pull request.
