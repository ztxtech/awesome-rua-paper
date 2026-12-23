import ael
import ael.ref

ael.Requirement("curated_dataset") {
    title = "Curated YAML dataset"
    statement = "Maintainers curate one reviewable YAML entry per item and a shared tag taxonomy."
    description = "Entries live under data/entries/<source-type>/<id>.yml and taxonomy tags live in data/taxonomy.yml."
}

ael.Requirement("schema_validation") {
    title = "Strict schema validation"
    statement = "Validation rejects malformed entries, unknown tags, duplicate identities, and stale heat snapshots."
    description = "Validation reports schema, compatibility, URL, date, TLDR, tag, duplicate, and heat-snapshot errors without modifying data."
}

ael.Requirement("deterministic_build") {
    title = "Deterministic artifact build"
    statement = "A build validates every source and regenerates SQLite, exports, README, tag docs, and site pages consistently."
    description = "build_all loads the repository once, computes statistics, writes the database and exports, and renders docs from the same snapshot."
}

ael.Requirement("metrics_collection") {
    title = "Metrics collection and heat"
    statement = "Refresh collects citation and social signals, recomputes heat, and preserves manual or prior stored values."
    description = "Supported sources are Semantic Scholar, OpenAlex, Crossref, GitHub, Hacker News, Reddit, FxTwitter, YouTube, Bilibili, and Hugging Face."
}

ael.Requirement("paper_discovery") {
    title = "arXiv paper discovery"
    statement = "Discovery queries arXiv, filters relevant recent papers, and writes draft entries with default metrics for review."
    description = "Discovery deduplicates against existing entries and candidates, enforces a lookback window and limit, and creates arXiv preprints."
}

ael.Requirement("draft_creation") {
    title = "Draft entry creation"
    statement = "Contributors can create draft entry files from the CLI with validated identifiers, known tags, and source defaults."
    description = "The new command derives a slug or validates an explicit id, applies compatible defaults, refuses to overwrite an existing file, and leaves full schema validation to the validate command."
}

ael.Requirement("validation_reporting") {
    title = "Validation reporting"
    statement = "Validation emits a Markdown report and suggested labels that the PR bot publishes for reviewers."
    description = "The report summarizes changed entry files, blocking errors, warnings, and whether metrics are pending."
}

ael.Requirement("sqlite_access") {
    title = "SQLite dataset access"
    statement = "Consumers query the generated SQLite database with filters, sorting, full-text search, and JSON output."
    description = "The database exposes entries, tags, entry_tags, metrics, meta, and an optional FTS5 table."
}

ael.Requirement("site_publication") {
    title = "Interactive site publication"
    statement = "The MkDocs site presents entry pages, tag pages, sources, data, related links, and BibTeX from validated data."
    description = "Generated Markdown is rebuilt from canonical YAML on each deploy, and the graph hook normalizes the rendered knowledge graph."
}

ael.Requirement("automated_publishing") {
    title = "Automated publishing workflows"
    statement = "GitHub workflows validate pull requests, rebuild artifacts, refresh metrics, discover papers, and deploy the site."
    description = "Publishing, refresh, and discovery workflows open or update bot pull requests; the site workflow deploys a strict MkDocs build."
}

ael.Requirement("safe_rendering") {
    title = "Safe Markdown rendering"
    statement = "Generated Markdown renders free text literally and restricts links to validated HTTP(S) destinations."
    description = "Escaping protects README tables, validation reports, and generated site pages from injected markup, images, or extra cells."
}

ael.Constraint("python_runtime") {
    title = "Python runtime floor"
    statement = "The package requires Python 3.11 or newer, and CI runs checks on Python 3.12."
    category = "platform"
    scope = [ref.component("cli"), ref.component("build"), ref.component("discovery"), ref.component("metrics_refresh")]
    description = "pyproject.toml sets requires-python >=3.11; GitHub workflows install Python 3.12."
}

ael.Constraint("canonical_sources") {
    title = "Canonical source files"
    statement = "Entry YAML and taxonomy files are human-edited sources, while generated artifacts are rebuilt and never hand-edited."
    category = "compatibility"
    scope = [ref.component("domain"), ref.component("build"), ref.component("store"), ref.component("render"), ref.component("site")]
    description = "data/rua.sqlite, data/exports/*, README.md, docs/TAGS.md, and generated site pages are outputs of rua_awesome build."
}

ael.Constraint("metrics_separation") {
    title = "Metrics stay separate"
    statement = "Entry YAML rejects unknown fields, so citation, signal, and heat data live only in metrics.yml."
    category = "compatibility"
    scope = [ref.component("domain"), ref.component("metrics_store"), ref.component("build")]
    description = "Curated entries omit volatile metrics; data/metrics.yml is refreshed by automation and loaded separately."
}

ael.Constraint("entry_schema_limits") {
    title = "Entry schema limits"
    statement = "Entry ids, dates, TLDRs, tags, links, and venue pairs must satisfy documented bounds before publication."
    category = "compatibility"
    scope = [ref.component("domain"), ref.component("build"), ref.component("validation"), ref.component("discovery")]
    description = "Ids are 3-80 character slugs matching the filename; dates are quoted YYYY-MM-DD; TLDRs are 30-450 characters ending in a period; tags are 1-10 known ids with a topic tag."
}

ael.Constraint("crawler_io_bounds") {
    title = "Bounded crawler requests"
    statement = "Crawler HTTP requests use a fifteen-second timeout, at most three attempts, and capped retry backoff."
    category = "resource"
    scope = [ref.component("crawler_http"), ref.component("source_fetchers")]
    description = "The shared session retries HTTP 429, 500, 502, 503, and 504 responses and connection errors with one- and two-second delays."
}

ael.Constraint("secret_handling") {
    title = "Secret handling"
    statement = "Optional API tokens come from environment variables and never appear in artifacts, logs, or reports."
    category = "security"
    scope = [ref.component("source_fetchers"), ref.component("metrics_refresh"), ref.component("discovery")]
    description = "GITHUB_TOKEN, SEMANTIC_SCHOLAR_API_KEY, OPENALEX_API_KEY, and HF_TOKEN authorize requests when present without being serialized."
}

ael.Constraint("workflow_permissions") {
    title = "Workflow review gates"
    statement = "Automation uses least-privilege tokens and publishes dataset, metric, and discovery changes through review pull requests."
    category = "security"
    scope = [ref.flow("publish_workflow"), ref.flow("refresh_workflow"), ref.flow("discover_workflow"), ref.flow("validate_pr_workflow")]
    description = "Publishing and refresh workflows force-push bot branches and create or update pull requests; discovery auto-merges only when RUA_AUTO_MERGE_DISCOVERED is true."
}

ael.Constraint("offline_refresh_contract") {
    title = "Offline refresh contract"
    statement = "Offline refresh performs no network calls and rebuilds heat only from stored citations and signals."
    category = "policy"
    scope = [ref.component("metrics_refresh"), ref.component("source_fetchers")]
    when = [ael.ConfigGate { config = ref.component("metrics_refresh").config("refresh_mode"), any_of = ["offline"] }]
}

ael.Invariant("unique_entries") {
    title = "Unique entry identities"
    statement = "Entry ids, normalized URLs, and arXiv base identifiers are unique across the repository."
    category = "consistency"
    scope = [ref.component("domain"), ref.component("build"), ref.component("validation"), ref.component("discovery")]
    description = "parse_entry enforces filename and directory matching; find_duplicate_errors rejects duplicate ids, normalized URLs, and version-stripped arXiv ids; discovery deduplicates candidates and existing entries."
}

ael.Invariant("build_validation_gate") {
    title = "Validation gates builds"
    statement = "A build rejects invalid entries, metrics, duplicates, or stale heat before replacing any generated artifact."
    category = "safety"
    scope = [ref.component("build"), ref.component("store")]
    description = "build_all raises ValidationError from load_repository before writing; write_database validates numeric ranges before creating its temporary SQLite file."
}

ael.Invariant("atomic_artifact_replace") {
    title = "Atomic artifact replacement"
    statement = "Text and SQLite artifacts are written to unique sibling temporary files and atomically replaced while preserving permissions."
    category = "consistency"
    scope = [ref.component("atomic_io"), ref.component("build"), ref.component("metrics_store"), ref.component("store"), ref.component("site")]
    description = "write_text_atomic flushes and fsyncs a temporary sibling; replace_atomic preserves existing mode bits; temporary_sibling cleans up before replacement on failure."
}

ael.Invariant("serialized_repository_writes") {
    title = "Serialized repository writes"
    statement = "Repository locking serializes builds, metric commits, and discovery commits so concurrent writers leave consistent artifacts."
    category = "consistency"
    scope = [ref.component("atomic_io"), ref.component("build"), ref.component("metrics_store"), ref.component("metrics_refresh"), ref.component("discovery")]
    description = "repository_lock combines a process-local mutex with fcntl or msvcrt byte-range locking and fails safely when no backend exists."
}

ael.Invariant("optimistic_metrics_merge") {
    title = "Optimistic metrics merge"
    statement = "Refresh and discovery refuse to overwrite a targeted metrics record that changed after their baseline snapshot."
    category = "consistency"
    scope = [ref.component("metrics_store"), ref.component("metrics_refresh"), ref.component("discovery")]
    description = "save_metrics compares the on-disk content digest under the repository lock; refresh and discovery reload metrics under the lock and compare each target with its baseline while preserving non-target edits."
}

ael.Invariant("manual_citation_priority") {
    title = "Manual citation authority"
    statement = "Refresh never replaces manual citations and accepts automated citation sources only at equal or higher priority."
    category = "consistency"
    scope = [ref.component("metrics_store"), ref.component("metrics_refresh")]
    description = "CITATION_SOURCE_PRIORITY ranks semantic_scholar above openalex above crossref above none; manual is immutable to refresh."
}

ael.Invariant("heat_matches_signals") {
    title = "Heat matches signals"
    statement = "Every stored heat score and level matches the weighted logarithmic formula over citations and known signals."
    category = "consistency"
    scope = [ref.component("heat"), ref.component("metrics_store"), ref.component("metrics_refresh"), ref.component("build")]
    description = "heat = round(2.0 * log10(1 + C) + sum(w_i * log10(1 + v_i)), 1); thresholds are cold below 5.0, warm 5.0-11.9, hot 12.0-19.9, blazing at 20.0 or above."
}

ael.Invariant("numeric_storage_bounds") {
    title = "Numeric storage bounds"
    statement = "Citations, signal values, and heat scores are finite and within SQLite integer or real ranges before storage."
    category = "safety"
    scope = [ref.component("heat"), ref.component("metrics_store"), ref.component("store"), ref.component("build")]
    description = "Non-finite or out-of-range numbers are rejected by metrics validation, compute_heat, and write_database so strict JSON and SQLite never receive unusable values."
}

ael.Invariant("source_failure_isolation") {
    title = "Source failure isolation"
    statement = "A failed source fetch keeps that source's stored values and reports an error without aborting the refresh."
    category = "liveness"
    scope = [ref.component("source_fetchers"), ref.component("metrics_refresh")]
    description = "Each social fetcher runs independently; failed sources contribute no signals so existing values are retained, while citation fallbacks only replace accepted higher-priority results."
}

ael.Invariant("default_metrics_for_missing") {
    title = "Default metrics for missing entries"
    statement = "Entries without a stored metrics record receive zeroed defaults and a pending-metrics warning."
    category = "liveness"
    scope = [ref.component("metrics_store"), ref.component("build"), ref.component("metrics_refresh"), ref.component("discovery")]
    description = "merge_default_records supplies cold zero records in memory; offline refresh persists them; discovery writes default records for new entries."
}

ael.Invariant("offline_refresh_no_network") {
    title = "Offline refresh skips network"
    statement = "Refresh in offline mode performs no network calls and recomputes heat from existing citations and signals."
    category = "safety"
    scope = [ref.component("metrics_refresh"), ref.component("source_fetchers")]
    when = [ael.ConfigGate { config = ref.component("metrics_refresh").config("refresh_mode"), any_of = ["offline"] }]
}

ael.Invariant("discovery_filter_dedupe") {
    title = "Discovery filters and dedupes"
    statement = "Discovery skips withdrawn, out-of-window, irrelevant, and duplicate papers while honoring the configured limit."
    category = "safety"
    scope = [ref.component("discovery")]
    description = "Selection checks the lookback window, relevant categories, RUA or full-duplex relevance, withdrawn markers, arXiv ids, normalized URLs, normalized titles, and reserved ids."
}

ael.Invariant("discovery_dry_run_no_writes") {
    title = "Discovery dry run writes nothing"
    statement = "Discovery in dry-run mode returns planned ids without writing entry files or metrics records."
    category = "safety"
    scope = [ref.component("discovery")]
    when = [ael.ConfigGate { config = ref.component("discovery").config("discovery_write_mode"), any_of = ["dry_run"] }]
}

ael.Invariant("discovery_rollback") {
    title = "Discovery rollback"
    statement = "Discovery removes newly written entry files when saving their default metrics fails, leaving no partial commit."
    category = "consistency"
    scope = [ref.component("discovery")]
    description = "Entries are written atomically before save_metrics; a failure unlinks every written destination in reverse order before re-raising."
}

ael.Invariant("markdown_escaping") {
    title = "Literal Markdown rendering"
    statement = "Generated Markdown neutralizes embedded HTML, images, Markdown syntax, and unsafe targets while preserving visible text."
    category = "safety"
    scope = [ref.component("render"), ref.component("site")]
    description = "escape_cell, escape_link_target, _md_text, and _escape_nav_label escape parser-significant characters and escape link destinations."
}

ael.Invariant("generated_site_sync") {
    title = "Generated site synchronization"
    statement = "Site generation removes only stale generated pages that carry the generated marker and preserves maintained docs."
    category = "safety"
    scope = [ref.component("site")]
    description = "Only entries, sources, and tags directories are synchronized; unmarked files and maintained pages remain untouched."
}

ael.Invariant("graph_normalization") {
    title = "Graph normalization"
    statement = "The MkDocs hook merges duplicate and reciprocal graph edges, drops invalid ones, caps node sizes, and removes only SUMMARY.md."
    category = "consistency"
    scope = [ref.component("graph_hook")]
    description = "Nodes are sized from degree between 7.0 and 27.0; links are sorted and deduplicated; on_files removes SUMMARY.md only after literate-nav runs."
}

ael.Invariant("read_only_queries") {
    title = "Read-only database queries"
    statement = "SQLite query commands open the database read-only and report malformed full-text searches as errors without tracebacks."
    category = "safety"
    scope = [ref.component("cli"), ref.component("store")]
    description = "query_rows opens a mode=ro URI connection, parameterizes filters, quotes bare hyphenated FTS5 terms, and returns nonzero on operational errors."
}

ael.Decision("canonical_yaml_rebuild") {
    title = "Rebuild from canonical YAML"
    statement = "Curated YAML files are the source of truth, and every derived artifact is rebuilt deterministically from them."
    rationale = "Reviewable YAML diffs and a validation-gated build keep the published database, README, and site consistent with curated evidence."
    motivated_by = [ref.requirement("curated_dataset"), ref.requirement("deterministic_build")]
    governs = [ref.component("domain"), ref.component("build"), ref.component("store"), ref.component("render"), ref.component("site")]
    rejected_alternatives = {
        sqlite_as_source = "Binary database diffs hide editorial changes and make schema migrations harder to review."
        hand_edited_artifacts = "Manual edits to README, tags, or exports bypass validation and drift from the YAML sources."
    }
}

ael.Decision("separate_metrics_snapshot") {
    title = "Separate metrics snapshot"
    statement = "Volatile citations, engagement signals, and heat live in a separate automated snapshot keyed by entry id."
    rationale = "Keeping metrics out of curated entry files prevents refresh churn in editorial diffs and lets builds synthesize defaults for new entries."
    motivated_by = [ref.requirement("metrics_collection"), ref.requirement("curated_dataset")]
    governs = [ref.component("metrics_store"), ref.component("metrics_refresh"), ref.component("build")]
    rejected_alternatives = {
        metrics_in_entries = "Every refresh would rewrite curated entry files and create merge conflicts with contributors."
        require_metrics_first = "A new entry could not be validated or built until an online refresh completed."
    }
}

ael.Decision("atomic_locked_commits") {
    title = "Atomic locked commits"
    statement = "Writers use sibling temporary files, atomic replacement, repository locks, and optimistic metrics digests."
    rationale = "Scheduled refresh, discovery, and publishing workflows can overlap; locking and digests prevent truncated files and silent last-writer-wins loss."
    motivated_by = [ref.invariant("atomic_artifact_replace"), ref.invariant("serialized_repository_writes"), ref.invariant("optimistic_metrics_merge")]
    governs = [ref.component("atomic_io"), ref.component("build"), ref.component("metrics_store"), ref.component("store"), ref.component("metrics_refresh"), ref.component("discovery")]
    rejected_alternatives = {
        in_place_writes = "A crash during a write can leave a truncated README, metrics file, or SQLite database."
        last_writer_wins = "Concurrent refresh and discovery runs would silently discard each other's target updates."
    }
}

ael.Decision("layered_foundations") {
    title = "Layered foundation components"
    statement = "Schema, heat, atomic IO, and HTTP helpers stay independent of build, CLI, and crawler orchestration."
    rationale = "Foundation modules are imported by every layer; importing application components back would create cycles and couple reusable logic to orchestration."
    motivated_by = [ref.requirement("schema_validation"), ref.requirement("deterministic_build")]
    governs = [ref.component("domain"), ref.component("heat"), ref.component("atomic_io"), ref.component("crawler_http")]
    rejected_alternatives = {
        flat_package_imports = "Any shared helper could pull build or crawler state into validation and scoring, creating import cycles."
    }
}

ael.Decision("validate_then_write") {
    title = "Validate before writing"
    statement = "Builds validate all entries and metrics, and database writes validate numeric ranges before creating output files."
    rationale = "A failed validation must leave the repository unchanged so a broken dataset is never mistaken for a published snapshot."
    motivated_by = [ref.requirement("schema_validation"), ref.invariant("build_validation_gate")]
    governs = [ref.component("build"), ref.component("store"), ref.component("validation")]
    rejected_alternatives = {
        write_then_validate = "A failed build could leave partially updated exports or a database that appears publishable."
    }
}

ael.Decision("bounded_source_isolation") {
    title = "Bounded source isolation"
    statement = "Citation and social fetchers use bounded retries and isolate per-source failures so one outage cannot fail the refresh."
    rationale = "External APIs have independent outages and rate limits; preserving prior values and reporting errors keeps scheduled refreshes useful."
    motivated_by = [ref.requirement("metrics_collection"), ref.constraint("crawler_io_bounds")]
    governs = [ref.component("crawler_http"), ref.component("source_fetchers"), ref.component("metrics_refresh"), ref.component("discovery")]
    rejected_alternatives = {
        fail_fast_refresh = "One rate-limited platform would discard healthy signals and citations from every other source."
        per_entry_citation_calls = "Per-entry citation requests multiply rate limits and latency; batch endpoints cover many identifiers."
    }
}

ael.Decision("deterministic_outputs") {
    title = "Deterministic generated output"
    statement = "Entries, records, signals, exports, and graph edges are serialized in stable orders with explicit schema versions."
    rationale = "Stable ordering keeps generated diffs reviewable and makes repeated builds idempotent for identical inputs and timestamps."
    motivated_by = [ref.requirement("deterministic_build")]
    governs = [ref.component("build"), ref.component("metrics_store"), ref.component("render"), ref.component("site"), ref.component("store"), ref.component("graph_hook")]
    rejected_alternatives = {
        input_order_output = "API and set iteration order would produce noisy artifact diffs and unstable tests."
    }
}

ael.Decision("generated_site_from_data") {
    title = "Generate site from data"
    statement = "MkDocs pages are generated from validated data at build time while maintained guides stay in source control."
    rationale = "Rebuilding generated pages on every deploy prevents the website from drifting from the database snapshot."
    motivated_by = [ref.requirement("site_publication")]
    governs = [ref.component("build"), ref.component("site"), ref.component("graph_hook")]
    rejected_alternatives = {
        committed_generated_pages = "Generated pages committed beside canonical data duplicate content and create merge conflicts."
        custom_browser_javascript = "The upstream graph plugin and normalized graph.json provide the view without maintaining custom browser code."
    }
}

ael.Decision("automation_uses_review_prs") {
    title = "Automation uses review pull requests"
    statement = "Publishing and metric workflows push bot branches and open or update review pull requests instead of writing main."
    rationale = "Branch protection keeps human review on generated artifacts, and workflows run validation and tests themselves because GITHUB_TOKEN pull requests do not trigger pull_request workflows."
    motivated_by = [ref.requirement("automated_publishing"), ref.constraint("workflow_permissions")]
    governs = [ref.flow("publish_workflow"), ref.flow("refresh_workflow"), ref.flow("discover_workflow")]
    rejected_alternatives = {
        direct_push_main = "Automated rebuilds could bypass branch protection and human review."
        rely_on_pr_checks = "Pull requests created with GITHUB_TOKEN do not trigger pull_request workflows."
    }
}

ael.Decision("discovery_review_gate") {
    title = "Discovery review gate"
    statement = "Discovered papers enter through a draft pull request with heuristic metadata and review labels."
    rationale = "Discovery heuristics can misclassify titles, authors, dates, or tags, so maintainers review every draft unless the repository explicitly opts into auto-merge."
    motivated_by = [ref.requirement("paper_discovery")]
    governs = [ref.component("discovery"), ref.flow("discover_workflow")]
    rejected_alternatives = {
        unconditional_auto_merge = "Heuristic TLDRs and tags could enter the published dataset without maintainer review."
    }
}

ael.Decision("manual_citation_authority") {
    title = "Manual citation authority"
    statement = "Maintainer-supplied manual citations are immutable to automated refresh, and fallback sources never downgrade stored values."
    rationale = "Automated indexes can lag or misattribute counts; a priority order and manual escape hatch keep stored citations trustworthy."
    motivated_by = [ref.requirement("metrics_collection"), ref.invariant("manual_citation_priority")]
    governs = [ref.component("metrics_refresh"), ref.component("metrics_store")]
    rejected_alternatives = {
        replace_with_latest = "A temporary Crossref fallback would overwrite a better Semantic Scholar count."
        refresh_all_fields = "Automated refreshes would erase verified maintainer corrections."
    }
}

ael.Assumption("atomic_rename_semantics") {
    title = "Atomic rename semantics"
    statement = "Filesystem replacement of a same-directory sibling is atomic and preserves either the previous or new complete file."
    if_broken = "A crash during replacement could leave a truncated README, metrics snapshot, or SQLite database."
}

ael.Assumption("platform_lock_backend") {
    title = "Platform lock backend"
    statement = "Hosts provide fcntl or msvcrt byte-range locking for the repository lock file."
    if_broken = "Repository writes would fail closed with a RuntimeError instead of proceeding without mutual exclusion."
}

ael.Assumption("external_api_payloads") {
    title = "Stable external API payloads"
    statement = "Citation and social APIs retain their documented response shapes and rate-limit behavior."
    if_broken = "Fetchers raise parse or HTTP errors, leaving prior metrics unchanged and recording refresh errors."
}

ael.Assumption("mkdocs_hook_order") {
    title = "MkDocs hook ordering"
    statement = "MkDocs runs literate-nav before the hook removes SUMMARY.md and the graph plugin before graph normalization."
    if_broken = "The navigation source may remain in rendered output or the generated graph may stay unnormalized."
}

ael.Assumption("arxiv_atom_metadata") {
    title = "Accurate arXiv Atom metadata"
    statement = "arXiv Atom feeds accurately expose titles, abstracts, authors, dates, and categories for discovery."
    if_broken = "Discovered drafts may carry incorrect dates, authors, or relevance tags until maintainers correct them."
}

ael.Assumption("github_token_pr_behavior") {
    title = "GitHub token PR behavior"
    statement = "Pull requests opened with GITHUB_TOKEN do not trigger pull_request workflows or required checks."
    if_broken = "Automation could skip or duplicate validation depending on repository workflow settings."
}
