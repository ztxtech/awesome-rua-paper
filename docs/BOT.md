# Repository Bot

The repository uses two workflows for pull-request feedback: **Validate PR** runs untrusted data and code checks with read-only permissions, and **PR Bot** publishes the result in the base repository after the validation run completes.

## Architecture

```mermaid
sequenceDiagram
    participant PR as Pull request
    participant V as Validate PR
    participant A as validation-report artifact
    participant B as PR Bot
    participant G as GitHub PR
    PR->>V: pull_request event (read-only token)
    V->>A: report.md + labels.json
    V-->>B: workflow_run completed
    B->>A: download artifact by run id
    B->>G: create or update one comment + labels
```

The validation job checks the repository with `contents: read`, runs lint and tests, and writes `.validation/report.md` and `.validation/labels.json`. The artifact is retained for seven days. A fallback `if: always()` step creates a minimal report if validation could not write one, so an earlier failure still leaves a readable artifact.

PR Bot is triggered by `workflow_run` for the `Validate PR` workflow. It runs in the repository that owns the base branch, so a pull request from a fork does not receive the base repository's write token while its code is executing. PR Bot never checks out the pull-request head; it downloads the artifact and uses the write token only for comments, labels, and the associated-pull lookup.

## Comment Behavior

PR Bot resolves the pull request from `workflow_run.pull_requests[0]`. When that list is empty, it queries:

```text
GET /repos/{owner}/{repo}/commits/{head_sha}/pulls
```

and selects the first open pull request associated with the triggering head commit. If no open pull request exists, it exits successfully without commenting.

The comment body starts with the exact marker:

```html
<!-- rua-awesome-pr-bot -->
```

The bot searches the pull request's issue comments for an existing comment authored by `github-actions[bot]` whose body contains that marker. It updates that comment in place. If no matching comment exists, it creates one. The comment contains `.validation/report.md` and a link to the validation run. When the artifact is missing, the bot posts a fallback report with the workflow conclusion and the run URL instead of failing.

The download step uses `continue-on-error: true`, so a missing artifact or unavailable retention window does not prevent the bot from producing the fallback comment.

## Label Behavior

The bot reads `.validation/labels.json` when present. The validator produces a JSON array such as:

```json
[
  "kind:paper",
  "needs:metrics",
  "needs:review",
  "source:journal"
]
```

Before applying labels, PR Bot ensures each known label exists with `issues.createLabel`, ignores the HTTP 422 "already exists" response, and filters labels to the repository's known label families. It then calls `issues.addLabels`. A malformed or missing labels file is ignored rather than blocking the comment. Labels already present on a pull request are preserved.

### Label List

Source labels:

- `source:journal`
- `source:conference`
- `source:blog`
- `source:social`
- `source:video`

Kind labels:

- `kind:paper`
- `kind:blog`
- `kind:report`
- `kind:project`
- `kind:model`
- `kind:news`
- `kind:post`
- `kind:video`

Workflow and review labels:

- `needs:review` — a changed entry needs a maintainer to inspect the content and metadata.
- `needs:metrics` — at least one changed entry has no metrics record yet; the bot will populate metrics after merge.
- `area:taxonomy` — `data/taxonomy.yml` changed.
- `area:docs` — documentation changed.
- `area:code` — source or test files changed.
- `area:automation` — workflow or repository automation files changed.
- `auto-discovered` — opened by the **Discover papers** workflow.
- `automation-failure` — an automation failure issue opened by a scheduled or manual workflow.

`source:*`, `kind:*`, `area:*`, and `needs:*` labels are suggestions; maintainers should correct the labels and the entry when needed. The bot does not approve, review, or merge a pull request.

## Re-running Checks

Validation runs when a pull request is opened or updated. To rerun after a fix:

1. Push a new commit to the pull request; this starts a new **Validate PR** run and cancels the older run for the same PR.
2. Or open **Actions** > **Validate PR** > choose the run > **Re-run jobs**.

When a validation run completes, GitHub emits another `workflow_run` event and PR Bot updates the same comment. If the comment itself failed, open **Actions** > **PR Bot** and re-run its workflow after confirming the validation artifact and token permissions. A fork pull request may need approval from a maintainer before its validation workflow is allowed to run.

## Auto-Discovered Pull Requests

The **Discover papers** workflow runs daily and on `workflow_dispatch`. When discovery writes new entries or changes generated artifacts, it:

1. Creates or resets the local `bot/discover` branch.
2. Commits the new YAML, default metrics, and rebuilt artifacts.
3. Force-pushes `origin/bot/discover`.
4. Creates or updates a single PR from `bot/discover` to `main` with labels `auto-discovered`, `source:journal`, `needs:review`, and `needs:metrics`.

The PR body links the discovery run, reports changed and total entry counts, warns that TLDRs and tags are heuristic, and states that validation and tests passed during the discovery workflow. The workflow uses `gh pr create --body-file` and `gh pr edit --body-file` to avoid shell-quoting problems in the generated body.

Because the PR is created with `GITHUB_TOKEN`, GitHub does not trigger a `pull_request` workflow for it. This is intentional: the discovery workflow runs `python -m rua_awesome discover`, which builds generated artifacts, then runs validation and `pytest -q` before pushing the branch. Review the linked run and the PR diff rather than waiting for a separate **Validate PR** comment. A maintainer who needs a separate validation event can copy the branch into an ordinary pull request.

If the repository variable `RUA_AUTO_MERGE_DISCOVERED` is exactly `true`, the workflow attempts:

```bash
gh pr merge bot/discover --squash --delete-branch
```

Merge failures are logged as a warning, not a workflow failure. Branch protection, required reviews, merge conflicts, or a disabled auto-merge setting all leave the PR open for manual handling. The variable is optional; without it, discovery never merges automatically.

## Failure Issues

The **Refresh metrics** workflow reports failure with an issue labeled `automation-failure`. The step runs only when an earlier job step failed (`if: failure()`). It:

1. Creates the `automation-failure` label if it does not already exist.
2. Lists open issues with that label and searches for the marker `<!-- rua-awesome-automation-failure -->`.
3. Updates the matching issue or creates a new one.
4. Includes the workflow run URL, trigger name, and commit in the body.

The marker prevents duplicate issues across repeated failures. After fixing the cause, re-run the failed workflow or start **Refresh metrics** manually with an optional `only` id. Close the issue after a successful run or resolution.

## Permissions and Security Model

| Workflow | Token permissions | What it may change |
| --- | --- | --- |
| `Validate PR` | `contents: read` | Uploads a validation artifact only |
| `PR Bot` | `pull-requests: write`, `issues: write`, `actions: read` | One bot comment and labels |
| `Publish dataset` | `contents: write` | Generated artifacts on `main` |
| `Refresh metrics` | `contents: write`, `issues: write` | Metrics/artifact commit and failure issue |
| `Discover papers` | `contents: write`, `pull-requests: write`, `issues: write` | `bot/discover` branch and discovery PR |

Security properties:

- Pull-request validation runs with read-only repository permissions and no repository secrets. It may execute pull-request code on an ephemeral runner, so it must not be given a write token.
- PR Bot uses a separate `workflow_run` execution in the base repository. It does not check out the untrusted branch and never receives the head repository's token.
- PR Bot parses `labels.json` defensively and applies only the known repository label families. Artifact content is treated as untrusted input.
- Write tokens remain job-scoped. The discovery and metric workflows use `GITHUB_TOKEN` only for their documented Git and GitHub operations.
- Optional API secrets (`SEMANTIC_SCHOLAR_API_KEY`, `OPENALEX_API_KEY`, `HF_TOKEN`) are passed only to the metrics refresh step, not to pull-request validation. Never add secrets to entry YAML, templates, logs, or PR text.

For vulnerability reports, follow [SECURITY.md](../SECURITY.md). For data-only corrections, use the issue form described in [CONTRIBUTING.md](../CONTRIBUTING.md).
