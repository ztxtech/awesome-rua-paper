import ael
import ael.ref

ael.Config(ref.component("metrics_refresh"), "refresh_mode") {
    set_at = "boot"
    values = ["online", "offline"]
    default = "online"
    title = "Refresh mode"
    statement = "Refresh mode selects between online source collection and offline heat recomputation."
    description = "The CLI maps --offline to offline and otherwise selects online; offline mode makes no crawler requests and only persists recomputed heat and default records."
}

ael.Config(ref.component("discovery"), "discovery_write_mode") {
    set_at = "boot"
    values = ["write", "dry_run"]
    default = "write"
    title = "Discovery write mode"
    statement = "Discovery write mode selects between planning candidate papers and atomically writing them."
    description = "The CLI maps --dry-run to dry_run and otherwise selects write; dry-run returns planned ids without changing entries or metrics."
}

ael.Operation(ref.component("atomic_io"), "repository_lock") {
    title = "Lock repository writes"
    statement = "The repository lock serializes writers across threads and processes for one repository root."
    description = "repository_lock combines a process-local mutex with an fcntl or msvcrt byte-range lock and fails closed when neither backend is available."
    effects = ["io"]
    errors = {
        missing_backend = "Writes fail with RuntimeError instead of proceeding without mutual exclusion."
    }
    post = [
        "Only one repository writer holds the lock at a time.",
        "The lock is released when the context exits or raises.",
    ]
    preserves = [ref.invariant("serialized_repository_writes")]
}

ael.Operation(ref.component("atomic_io"), "write_text_atomic") {
    title = "Write text atomically"
    statement = "The atomic IO component writes complete text through a sibling file and replaces the destination."
    description = "A unique temporary sibling is flushed and fsynced before replacement; existing permission bits are preserved and the temporary file is removed after a pre-replacement failure."
    effects = ["io"]
    post = [
        "A successful write leaves a complete UTF-8 destination file.",
        "Existing permission bits survive replacement.",
    ]
    errors = {
        write_failure = "The destination retains its previous complete content and the temporary sibling is removed.",
    }
    preserves = [ref.invariant("atomic_artifact_replace")]
}

ael.Operation(ref.component("atomic_io"), "replace_atomic") {
    title = "Replace file atomically"
    statement = "The atomic IO component replaces a prepared sibling file while preserving existing target permissions."
    description = "The source must be on the destination filesystem; when the target exists its mode bits are copied before os.replace."
    effects = ["io"]
    errors = {
        replace_failure = "The existing target remains in place; the caller is responsible for cleaning up the prepared source after failure.",
    }
    preserves = [ref.invariant("atomic_artifact_replace")]
}

ael.Operation(ref.component("heat"), "compute_heat") {
    title = "Compute heat"
    statement = "The heat component computes a bounded logarithmic score from citations and known engagement signals."
    description = "The score is round(2.0 * log10(1 + citations) + sum(weight * log10(1 + value)), 1); unknown or negative signals are ignored and invalid numeric values raise ValidationError."
    errors = {
        invalid_numeric = "Non-finite or out-of-range citation and signal values are rejected before scoring.",
    }
    post = [
        "Returned score and level match the fixed weights and thresholds.",
    ]
    preserves = [ref.invariant("heat_matches_signals"), ref.invariant("numeric_storage_bounds")]
}

ael.Operation(ref.component("heat"), "validate_signal") {
    title = "Validate signal"
    statement = "The heat component rejects malformed, unknown, negative, non-finite, or out-of-range engagement signals."
    description = "validate_signal returns field-level error messages rather than raising so fetchers can report invalid payloads without crashing the refresh."
    preserves = [ref.invariant("numeric_storage_bounds")]
}

ael.Operation(ref.component("metrics_store"), "load_metrics") {
    title = "Load metrics snapshot"
    statement = "The metrics store loads strict metrics records and checks stored heat against recomputed values."
    description = "With strict_heat enabled, malformed schema fields, non-finite values, or stale heat fail with ValidationError; the loaded file retains a content digest for optimistic saving."
    reads = [ref.component("metrics_store").state("metrics_snapshot")]
    effects = ["io"]
    errors = {
        invalid_snapshot = "Malformed or stale records are rejected before the caller can merge them.",
    }
    preserves = [ref.invariant("heat_matches_signals"), ref.invariant("numeric_storage_bounds")]
}

ael.Operation(ref.component("metrics_store"), "merge_default_records") {
    title = "Merge default metrics"
    statement = "The metrics store supplies zeroed cold records for curated entries missing from the metrics snapshot."
    description = "Defaults are created in memory with citation_source none and empty signals; the returned missing ids drive build warnings and refresh persistence."
    post = [
        "Every requested entry id has a metrics record in the returned mapping.",
    ]
    preserves = [ref.invariant("default_metrics_for_missing")]
}

ael.Operation(ref.component("metrics_store"), "save_metrics") {
    title = "Save metrics snapshot"
    statement = "The metrics store validates and atomically replaces the sorted metrics snapshot when its digest is current."
    description = "save_metrics locks the repository, compares the on-disk content digest, writes stable id and signal order, and refreshes the stored digest after replacement."
    calls = [
        ref.component("atomic_io").operation("repository_lock"),
        ref.component("atomic_io").operation("write_text_atomic"),
    ]
    reads = [ref.component("metrics_store").state("metrics_snapshot")]
    writes = [ref.component("metrics_store").state("metrics_snapshot")]
    effects = ["io"]
    errors = {
        stale_snapshot = "A changed on-disk snapshot raises ValidationError and preserves the external edit.",
        invalid_record = "Malformed metrics are rejected before replacement.",
    }
    preserves = [
        ref.invariant("optimistic_metrics_merge"),
        ref.invariant("manual_citation_priority"),
        ref.invariant("numeric_storage_bounds"),
        ref.invariant("atomic_artifact_replace"),
    ]
}

ael.Operation(ref.component("store"), "write_database") {
    title = "Write SQLite database"
    statement = "The SQLite store rebuilds a validated temporary database and atomically replaces the published database."
    description = "write_database checks numeric bounds, creates tables, checks, indexes, and optional FTS5 rows, vacuums the temporary file, preserves target permissions, and replaces it."
    calls = [ref.component("atomic_io").operation("replace_atomic")]
    writes = [ref.component("store").state("database")]
    effects = ["io"]
    errors = {
        invalid_numeric = "Unrepresentable values fail before the temporary database is created.",
    }
    post = [
        "The published database is a complete snapshot of the validated input.",
    ]
    preserves = [
        ref.invariant("numeric_storage_bounds"),
        ref.invariant("atomic_artifact_replace"),
    ]
}

ael.Operation(ref.component("render"), "render_readme") {
    title = "Render README"
    statement = "The render component produces the dataset README from validated entries, metrics, and taxonomy."
    description = "Free text and link destinations are escaped for Markdown tables while trusted primary and resource links remain usable."
    reads = [
        ref.component("domain").state("catalog"),
        ref.component("metrics_store").state("metrics_snapshot"),
    ]
    post = [
        "Generated README includes a source summary and entry tables with official resource, citation, and heat columns.",
    ]
    preserves = [ref.invariant("markdown_escaping")]
    satisfies = [ref.requirement("safe_rendering")]
}

ael.Operation(ref.component("render"), "render_tags_doc") {
    title = "Render tag reference"
    statement = "The render component produces the tag reference from validated entries and the loaded taxonomy."
    description = "Tag pages group curated entries by their declared tags and escape entry-provided text before emitting table cells."
    reads = [
        ref.component("domain").state("catalog"),
    ]
    preserves = [ref.invariant("markdown_escaping")]
    satisfies = [ref.requirement("safe_rendering")]
}

ael.Operation(ref.component("render"), "render_validation_report") {
    title = "Render validation report"
    statement = "The render component formats blocking errors, warnings, changed entries, labels, and pending metrics."
    description = "The report is Markdown suitable for a PR summary and includes only values supplied by repository validation."
    preserves = [ref.invariant("markdown_escaping")]
    satisfies = [ref.requirement("validation_reporting"), ref.requirement("safe_rendering")]
}

ael.Operation(ref.component("site"), "write_site") {
    title = "Write generated site"
    statement = "The site generator writes entry, source, topic, tag, data, and summary pages from one validated snapshot."
    description = "Only generated directories are synchronized; files without the generated marker and maintained guide pages remain untouched, and stale marked files are removed."
    calls = [ref.component("atomic_io").operation("write_text_atomic")]
    reads = [
        ref.component("domain").state("catalog"),
        ref.component("metrics_store").state("metrics_snapshot"),
    ]
    writes = [ref.component("site").state("generated_pages")]
    effects = ["io"]
    errors = {
        write_failure = "A failed Markdown write aborts site generation without deleting maintained files.",
    }
    preserves = [
        ref.invariant("generated_site_sync"),
        ref.invariant("markdown_escaping"),
    ]
    satisfies = [ref.requirement("site_publication"), ref.requirement("safe_rendering")]
}

ael.Operation(ref.component("build"), "load_entries") {
    title = "Load curated entries"
    statement = "The build pipeline loads curated entry files and reports per-file validation and duplicate errors."
    description = "load_entries reads YAML under data/entries, validates each file against the current taxonomy, and returns entries together with collected errors and warnings."
    reads = [ref.component("domain").state("catalog")]
    effects = ["io"]
    errors = {
        invalid_entry = "Malformed entries are reported in the returned error list rather than silently skipped.",
    }
    preserves = [ref.invariant("unique_entries")]
}

ael.Operation(ref.component("build"), "load_repository") {
    title = "Load repository snapshot"
    statement = "The build pipeline loads validated entries, taxonomy, and metrics into one consistent snapshot."
    description = "Repository loading adds default metrics for missing entries, records warnings, and collects entry, duplicate, and metrics errors before any artifact write."
    reads = [
        ref.component("domain").state("catalog"),
        ref.component("metrics_store").state("metrics_snapshot"),
    ]
    effects = ["io"]
    errors = {
        invalid_repository = "Entry, duplicate, metrics, or heat errors are returned in the repository state.",
    }
    preserves = [
        ref.invariant("build_validation_gate"),
        ref.invariant("unique_entries"),
        ref.invariant("numeric_storage_bounds"),
    ]
}

ael.Operation(ref.component("build"), "write_entry_file") {
    title = "Write entry file"
    statement = "The build pipeline writes one discovered entry YAML file through atomic text replacement."
    description = "Discovery uses this narrow wrapper so each new entry arrives as a complete file while validation and metrics commits remain separately coordinated."
    calls = [ref.component("atomic_io").operation("write_text_atomic")]
    writes = [ref.component("domain").state("catalog")]
    effects = ["io"]
    preserves = [ref.invariant("atomic_artifact_replace")]
}

ael.Operation(ref.component("build"), "write_exports") {
    title = "Write dataset exports"
    statement = "The build pipeline writes strict JSON, CSV, and statistics exports from the computed snapshot."
    description = "Exports are serialized with stable columns and ordering, reject non-strict JSON values, and replace each output atomically."
    calls = [ref.component("atomic_io").operation("write_text_atomic")]
    writes = [ref.component("build").state("exports")]
    effects = ["io"]
    preserves = [
        ref.invariant("atomic_artifact_replace"),
        ref.invariant("numeric_storage_bounds"),
    ]
    satisfies = [ref.requirement("deterministic_build")]
}

ael.Operation(ref.component("build"), "build_all") {
    interface = ref.interface("cli_contract")
    title = "Build all artifacts"
    statement = "The build pipeline validates one repository snapshot and regenerates database, exports, documentation, and site pages."
    description = "build_all holds the repository lock from loading through writing, computes statistics once, refuses validation or stale-heat errors, and delegates each artifact family to its owning component."
    calls = [
        ref.component("build").operation("load_repository"),
        ref.component("store").operation("write_database"),
        ref.component("build").operation("write_exports"),
        ref.component("render").operation("render_readme"),
        ref.component("render").operation("render_tags_doc"),
        ref.component("site").operation("write_site"),
    ]
    reads = [
        ref.component("domain").state("catalog"),
        ref.component("metrics_store").state("metrics_snapshot"),
    ]
    writes = [ref.component("build").state("generated_docs")]
    effects = ["io"]
    errors = {
        invalid_repository = "Validation fails before any generated artifact is replaced.",
        write_failure = "Artifacts already written remain complete files; the caller must not treat the build as a consistent new snapshot.",
    }
    post = [
        "Successful output uses one validated dataset snapshot and generated timestamp.",
        "SQLite, exports, README, tag reference, and generated site pages are refreshed before success is reported.",
    ]
    preserves = [
        ref.invariant("build_validation_gate"),
        ref.invariant("atomic_artifact_replace"),
        ref.invariant("serialized_repository_writes"),
        ref.invariant("default_metrics_for_missing"),
        ref.invariant("numeric_storage_bounds"),
    ]
    satisfies = [ref.requirement("deterministic_build")]
}

ael.Operation(ref.component("validation"), "validate_repository") {
    interface = ref.interface("cli_contract")
    title = "Validate repository"
    statement = "The validation component reports entry, duplicate, metrics, heat, changed-file, and optional URL findings without modifying data."
    description = "Validation loads one repository snapshot, collects blocking errors and warnings, summarizes changed entries, suggests labels, and treats unreachable URLs as warnings."
    calls = [ref.component("build").operation("load_repository")]
    reads = [
        ref.component("domain").state("catalog"),
        ref.component("metrics_store").state("metrics_snapshot"),
    ]
    effects = ["io"]
    errors = {
        invalid_repository = "Blocking errors are returned in the report with a nonzero CLI exit when callers enforce the report.",
    }
    post = [
        "Validation leaves entries, metrics, and generated artifacts unchanged.",
    ]
    preserves = [ref.invariant("unique_entries"), ref.invariant("build_validation_gate")]
    satisfies = [ref.requirement("schema_validation"), ref.requirement("validation_reporting")]
}

ael.Operation(ref.component("cli"), "query_dataset") {
    interface = ref.interface("cli_contract")
    title = "Query dataset"
    statement = "The CLI queries the generated SQLite database read-only with filters, sorting, limits, and full-text search."
    description = "query_rows opens the database with mode=ro, parameterizes filters, quotes bare hyphenated FTS5 terms, and lets malformed searches surface as operational errors."
    reads = [ref.component("store").state("database")]
    effects = ["io"]
    errors = {
        missing_database = "The command reports that a build is required and exits nonzero.",
        invalid_search = "Malformed FTS5 syntax is reported without a traceback and exits nonzero.",
    }
    preserves = [ref.invariant("read_only_queries")]
    satisfies = [ref.requirement("sqlite_access")]
}

ael.Operation(ref.component("cli"), "create_draft") {
    interface = ref.interface("cli_contract")
    title = "Create draft entry"
    statement = "The CLI creates a schema-shaped draft entry after validating its id, destination, and known tags."
    description = "An explicit id must satisfy the slug pattern; otherwise the title is slugified, an existing destination is refused, and compatible source defaults are applied before writing."
    reads = [ref.component("domain").state("catalog")]
    writes = [ref.component("domain").state("catalog")]
    effects = ["io"]
    errors = {
        invalid_id = "An invalid or unslugifiable id is rejected before any file is created.",
        existing_destination = "An existing output path is never overwritten.",
        unknown_tag = "Unknown tag ids are rejected before writing.",
    }
    satisfies = [ref.requirement("draft_creation")]
}

ael.Operation(ref.component("crawler_http"), "build_session") {
    title = "Build crawler session"
    statement = "The crawler HTTP component creates a requests session carrying the shared user-agent configuration."
    description = "The session is injected into request helpers and platform fetchers, allowing tests to replace transport while production uses bounded retries."
}

ael.Operation(ref.component("crawler_http"), "request_text") {
    interface = ref.interface("crawler_transport")
    title = "Request text"
    statement = "The crawler HTTP component fetches text with bounded retries, a fifteen-second timeout, and transport errors."
    description = "HTTP 429, 500, 502, 503, 504, and connection failures retry up to three attempts with one- and two-second delays before raising CrawlerError."
    effects = ["io"]
    errors = {
        transport_failure = "Permanent errors or exhausted retries raise CrawlerError so the caller can isolate the failed source.",
    }
    preserves = [ref.invariant("source_failure_isolation")]
}

ael.Operation(ref.component("crawler_http"), "request_json") {
    interface = ref.interface("crawler_transport")
    title = "Request JSON"
    statement = "The crawler HTTP component fetches and decodes JSON with bounded retries, timeouts, and transport errors."
    description = "The helper shares retry and timeout behavior with request_text and raises CrawlerError after transport or decoding failures."
    effects = ["io"]
    errors = {
        transport_failure = "Permanent HTTP or decoding failures raise CrawlerError for source-level isolation.",
    }
    preserves = [ref.invariant("source_failure_isolation")]
}

ael.Operation(ref.component("source_fetchers"), "fetch_citations") {
    title = "Fetch citations"
    statement = "Source fetchers request batch citation candidates from Semantic Scholar, OpenAlex, and Crossref."
    description = "Semantic Scholar batch lookup prefers arXiv ids and DOIs, falls back to OpenAlex or Crossref when available, and returns collected errors instead of aborting other queries."
    calls = [ref.component("crawler_http").operation("request_json")]
    effects = ["io"]
    when = [ael.ConfigGate { config = ref.component("metrics_refresh").config("refresh_mode"), any_of = ["online"] }]
    preserves = [ref.invariant("source_failure_isolation")]
    satisfies = [ref.requirement("metrics_collection")]
}

ael.Operation(ref.component("source_fetchers"), "fetch_social_signals") {
    title = "Fetch social signals"
    statement = "Source fetchers extract validated engagement signals from supported GitHub, forum, social, video, and model URLs."
    description = "Each platform parser selects only supported URLs, maps platform response fields into weighted signals, validates values, and leaves unsupported entries empty."
    calls = [
        ref.component("crawler_http").operation("request_text"),
        ref.component("crawler_http").operation("request_json"),
        ref.component("heat").operation("validate_signal"),
    ]
    effects = ["io"]
    when = [ael.ConfigGate { config = ref.component("metrics_refresh").config("refresh_mode"), any_of = ["online"] }]
    preserves = [ref.invariant("source_failure_isolation")]
    satisfies = [ref.requirement("metrics_collection")]
}

ael.Operation(ref.component("metrics_refresh"), "refresh_metrics") {
    interface = ref.interface("cli_contract")
    title = "Refresh metrics snapshot"
    statement = "Metrics refresh updates citation and social signals, recomputes heat, and commits only when the snapshot is current."
    description = "Online mode fetches sources with per-source failure isolation; offline mode skips network calls. Both modes preserve manual citations, keep higher-priority sources, accept non-target concurrent edits, reject target conflicts, and write defaults for missing entries."
    calls = [
        ref.component("build").operation("load_entries"),
        ref.component("metrics_store").operation("load_metrics"),
        ref.component("metrics_store").operation("merge_default_records"),
        ref.component("metrics_store").operation("save_metrics"),
        ref.component("atomic_io").operation("repository_lock"),
        ref.component("crawler_http").operation("build_session"),
        ref.component("source_fetchers").operation("fetch_citations"),
        ref.component("source_fetchers").operation("fetch_social_signals"),
        ref.component("heat").operation("compute_heat"),
    ]
    reads = [
        ref.component("domain").state("catalog"),
        ref.component("metrics_store").state("metrics_snapshot"),
    ]
    writes = [ref.component("metrics_store").state("metrics_snapshot")]
    effects = ["io"]
    errors = {
        invalid_snapshot = "Malformed input or merged output raises ValidationError without replacing the snapshot.",
        stale_target = "A targeted record changed after the baseline raises ValidationError and preserves the external edit.",
        source_failure = "A failed source contributes no replacement and is reported while other sources and entries continue.",
    }
    preserves = [
        ref.invariant("manual_citation_priority"),
        ref.invariant("heat_matches_signals"),
        ref.invariant("optimistic_metrics_merge"),
        ref.invariant("source_failure_isolation"),
        ref.invariant("default_metrics_for_missing"),
        ref.invariant("offline_refresh_no_network"),
        ref.invariant("serialized_repository_writes"),
        ref.invariant("numeric_storage_bounds"),
    ]
    satisfies = [ref.requirement("metrics_collection")]
}

ael.Operation(ref.component("discovery"), "discover") {
    interface = ref.interface("cli_contract")
    title = "Discover arXiv papers"
    statement = "Discovery queries recent arXiv papers, filters and deduplicates candidates, and writes reviewable draft entries with default metrics."
    description = "The query set, category and relevance checks, lookback window, limit, heuristic tags, and TLDR cleanup constrain selection. Dry-run returns planned ids without writes; real runs hold the repository lock, write entry files atomically, save metrics, and roll back entries when saving metrics fails."
    calls = [
        ref.component("build").operation("load_entries"),
        ref.component("build").operation("write_entry_file"),
        ref.component("metrics_store").operation("load_metrics"),
        ref.component("metrics_store").operation("save_metrics"),
        ref.component("atomic_io").operation("repository_lock"),
        ref.component("crawler_http").operation("build_session"),
        ref.component("crawler_http").operation("request_text"),
    ]
    reads = [
        ref.component("domain").state("catalog"),
        ref.component("metrics_store").state("metrics_snapshot"),
    ]
    writes = [
        ref.component("domain").state("catalog"),
        ref.component("metrics_store").state("metrics_snapshot"),
    ]
    effects = ["io"]
    errors = {
        network_failure = "Network failures are returned in the summary with no candidate written.",
        stale_metrics = "A targeted metrics change after baseline raises ValidationError, removes newly written entries, and preserves external edits.",
        metrics_save_failure = "Saving default metrics fails after entry writes, and every newly written entry is unlinked before re-raising.",
    }
    preserves = [
        ref.invariant("unique_entries"),
        ref.invariant("discovery_filter_dedupe"),
        ref.invariant("discovery_dry_run_no_writes"),
        ref.invariant("discovery_rollback"),
        ref.invariant("optimistic_metrics_merge"),
        ref.invariant("default_metrics_for_missing"),
        ref.invariant("serialized_repository_writes"),
        ref.invariant("atomic_artifact_replace"),
    ]
    satisfies = [ref.requirement("paper_discovery")]
}

ael.Operation(ref.component("graph_hook"), "normalize_graph") {
    title = "Normalize graph data"
    statement = "The MkDocs graph hook merges duplicate and reciprocal edges, drops invalid links, and caps node sizes."
    description = "The post-build hook rewrites graph.json in stable node and link order while keeping node sizes between 7.0 and 27.0."
    effects = ["io"]
    preserves = [ref.invariant("graph_normalization")]
    satisfies = [ref.requirement("site_publication")]
}

ael.Operation(ref.component("graph_hook"), "remove_navigation_source") {
    title = "Remove navigation source"
    statement = "The MkDocs graph hook removes only SUMMARY.md after literate-nav consumes it."
    description = "on_files filters one generated navigation source from the rendered file list after the literate-nav plugin has run."
    preserves = [ref.invariant("graph_normalization")]
    satisfies = [ref.requirement("site_publication")]
}

ael.Flow("build_workflow") {
    title = "Build artifact pipeline"
    statement = "The build pipeline validates one snapshot and regenerates every derived artifact in dependency order."
    mode = "pipeline"
    trigger = ref.component("build").operation("build_all")
    steps = [
        ref.component("build").operation("load_repository"),
        ref.component("store").operation("write_database"),
        ref.component("build").operation("write_exports"),
        ref.component("render").operation("render_readme"),
        ref.component("render").operation("render_tags_doc"),
        ref.component("site").operation("write_site"),
    ]
    effects = ["io"]
    preserves = [
        ref.invariant("build_validation_gate"),
        ref.invariant("atomic_artifact_replace"),
        ref.invariant("serialized_repository_writes"),
        ref.invariant("default_metrics_for_missing"),
    ]
    satisfies = [
        ref.requirement("deterministic_build"),
        ref.requirement("site_publication"),
    ]
}

ael.Flow("online_metrics_refresh_flow") {
    title = "Online metrics refresh"
    statement = "Online refresh collects external signals, merges them with stored metrics, recomputes heat, and commits the snapshot."
    mode = "pipeline"
    trigger = ref.component("metrics_refresh").operation("refresh_metrics")
    steps = [
        ref.component("build").operation("load_entries"),
        ref.component("metrics_store").operation("load_metrics"),
        ref.component("source_fetchers").operation("fetch_citations"),
        ref.component("source_fetchers").operation("fetch_social_signals"),
        ref.component("heat").operation("compute_heat"),
        ref.component("metrics_store").operation("save_metrics"),
    ]
    effects = ["io"]
    when = [ael.ConfigGate { config = ref.component("metrics_refresh").config("refresh_mode"), any_of = ["online"] }]
    preserves = [
        ref.invariant("manual_citation_priority"),
        ref.invariant("heat_matches_signals"),
        ref.invariant("source_failure_isolation"),
        ref.invariant("optimistic_metrics_merge"),
    ]
    satisfies = [ref.requirement("metrics_collection")]
}

ael.Flow("offline_metrics_refresh_flow") {
    title = "Offline metrics refresh"
    statement = "Offline refresh recomputes heat and fills missing records from stored signals without making network requests."
    mode = "pipeline"
    trigger = ref.component("metrics_refresh").operation("refresh_metrics")
    steps = [
        ref.component("build").operation("load_entries"),
        ref.component("metrics_store").operation("load_metrics"),
        ref.component("metrics_store").operation("merge_default_records"),
        ref.component("heat").operation("compute_heat"),
        ref.component("metrics_store").operation("save_metrics"),
    ]
    effects = ["io"]
    when = [ael.ConfigGate { config = ref.component("metrics_refresh").config("refresh_mode"), any_of = ["offline"] }]
    preserves = [
        ref.invariant("offline_refresh_no_network"),
        ref.invariant("default_metrics_for_missing"),
        ref.invariant("heat_matches_signals"),
        ref.invariant("optimistic_metrics_merge"),
    ]
    satisfies = [ref.requirement("metrics_collection")]
}

ael.Flow("paper_discovery_flow") {
    title = "Paper discovery pipeline"
    statement = "Discovery loads existing state, queries arXiv, writes draft entries, and commits their default metrics."
    mode = "pipeline"
    trigger = ref.component("discovery").operation("discover")
    steps = [
        ref.component("build").operation("load_entries"),
        ref.component("crawler_http").operation("build_session"),
        ref.component("crawler_http").operation("request_text"),
        ref.component("build").operation("write_entry_file"),
        ref.component("metrics_store").operation("save_metrics"),
    ]
    effects = ["io"]
    preserves = [
        ref.invariant("unique_entries"),
        ref.invariant("discovery_filter_dedupe"),
        ref.invariant("discovery_rollback"),
        ref.invariant("optimistic_metrics_merge"),
    ]
    satisfies = [ref.requirement("paper_discovery")]
}
