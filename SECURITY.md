# Security Policy

## Supported Versions

Security fixes are applied to the current `main` branch and the 0.1.x package line. Older snapshots may not receive fixes.

## Reporting a Vulnerability

Do not open a public issue for a vulnerability or a credential leak. Report it privately through GitHub:

1. Open the repository's **Security** tab.
2. Choose **Report a vulnerability** and submit a GitHub security advisory.
3. If private vulnerability reporting is not enabled or unavailable, contact a repository maintainer privately through their GitHub profile rather than posting details publicly.

Include, when possible:

- the affected file, workflow, CLI command, or crawler;
- the conditions needed to reproduce the issue;
- the impact on data integrity, repository permissions, or users;
- a minimal proof of concept or reproduction step;
- any suggested mitigation.

Reports are reviewed on a best-effort basis. Please allow time for investigation and a coordinated fix before public disclosure.

## Scope

Security-relevant issues include:

- command injection, path traversal, unsafe YAML/XML parsing, or unintended file writes in the Python package;
- workflow permission mistakes, untrusted-code execution with a write token, or secret exposure in GitHub Actions;
- credential leakage in repository files, logs, issue forms, or pull-request automation;
- dependency vulnerabilities that affect the build, validation, crawlers, or published artifacts;
- repository automation that can modify files or labels beyond its documented scope.

Incorrect bibliography metadata, broken source URLs, citation disagreements, and unrelated content are not security reports. Use the submission or correction issue form and read [CONTRIBUTING.md](CONTRIBUTING.md).

## Secrets and Data

Do not put tokens, API keys, credentials, private URLs, or personal data in entry YAML, templates, issues, pull requests, workflow files, or logs. Public API credentials belong in GitHub repository or organization secrets and are referenced only by the jobs that need them:

- `SEMANTIC_SCHOLAR_API_KEY`
- `OPENALEX_API_KEY`
- `HF_TOKEN`

`GITHUB_TOKEN` is provided by GitHub Actions. If a credential is accidentally committed or exposed in a log, revoke it immediately and report the exposure privately. Removing the file in a later commit is not sufficient because Git history and caches may retain it.

The dataset contains public bibliographic and engagement metadata. Do not submit confidential documents, private links, personal contact details, or material that you do not have permission to redistribute.

## Workflow Security Notes

The repository treats pull requests as untrusted input:

- **Validate PR** runs with `contents: read` and does not receive optional API secrets.
- **PR Bot** uses a separate `workflow_run` in the base repository, downloads the validation artifact by run id, and never checks out or executes the pull-request head with a write token.
- Write-capable workflows (`Publish dataset`, `Refresh metrics`, and `Discover papers`) are driven by trusted pushes, schedules, or manual dispatch, not by pull-request code.
- Each job declares its token permissions explicitly. Optional secrets are passed only to the metrics refresh job.
- Discovery force-pushes only the dedicated `bot/discover` branch. It does not force-push `main`.

Pull-request validation may execute code from the submitted branch on an ephemeral runner, but that code has no write token and no repository secrets. Maintainers should review changes to `.github/workflows/`, crawler code, and scripts that parse network data or write files before merging.
