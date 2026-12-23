import ael
import ael.impl
import ael.ref

ael.Interface("cli_contract") {
    mechanism = "api"
    compatibility = "CLI subcommands, flags, and exit codes remain stable for documented workflows."
    title = "CLI contract"
    statement = "The CLI exposes build, validate, stats, query, new, refresh, and discover commands with stable exit codes."
    description = "argparse defines the command surface and flags; commands return zero on success and nonzero on validation or operational errors."
}

ael.Interface("entry_format") {
    mechanism = "format"
    compatibility = "schema_version 1 entry YAML and taxonomy YAML"
    title = "Entry format"
    statement = "Curated entries and taxonomy use versioned YAML formats with strict field compatibility rules."
    description = "Entry fields are validated against source, kind, and venue compatibility tables; unknown fields and unknown tags are rejected."
    preserves = [ref.invariant("unique_entries")]
}

ael.Interface("metrics_format") {
    mechanism = "format"
    compatibility = "schema_version 1 metrics YAML"
    title = "Metrics format"
    statement = "Metrics snapshots store citations, signals, heat, and update dates under one schema version."
    description = "Records are keyed by entry id and serialized in stable id and signal order."
    preserves = [
        ref.invariant("manual_citation_priority"),
        ref.invariant("heat_matches_signals"),
        ref.invariant("optimistic_metrics_merge"),
    ]
}

ael.Interface("sqlite_schema") {
    mechanism = "format"
    compatibility = "schema_version 1 SQLite layout with optional FTS5 index"
    title = "SQLite schema"
    statement = "The SQLite database exposes entries, tags, entry_tags, metrics, meta, and an optional FTS5 table."
    description = "Foreign keys, checks, indexes, and the meta schema version are rebuilt from validated data on each build."
    preserves = [ref.invariant("numeric_storage_bounds")]
}

ael.Interface("crawler_transport") {
    mechanism = "api"
    title = "Crawler transport"
    statement = "Fetchers share a user-agent session and bounded request helpers with retry and error semantics."
    description = "request_text and request_json raise CrawlerError after exhausted retries or permanent HTTP errors."
}

ael.Component("domain") {
    runtime = "in_process_python"
    title = "Domain schema"
    statement = "The domain component defines entry validation, URL normalization, taxonomy loading, and repository paths."
    description = "models.py validates entries and duplicates; taxonomy.py loads namespaced tag definitions; config.py defines shared paths, constants, and schema versions; __init__.py records package metadata."
    implements = [ref.interface("entry_format")]
    satisfies = [ref.requirement("curated_dataset"), ref.requirement("schema_validation")]
    preserves = [ref.invariant("unique_entries")]
    forbids = [
        ael.Forbid(ref.component("cli")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("build")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("validation")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("render")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("site")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("store")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("metrics_store")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("metrics_refresh")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("discovery")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("source_fetchers")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("crawler_http")) { per = [ref.decision("layered_foundations")] }
    ]
}

ael.Component("heat") {
    runtime = "in_process_python"
    title = "Heat scoring"
    statement = "The heat component computes weighted logarithmic heat scores and validates engagement signals."
    description = "WEIGHT_BY_SIGNAL fixes per-source weights; compute_heat ignores unknown signals and rejects non-finite or out-of-range values."
    satisfies = [ref.requirement("metrics_collection")]
    preserves = [ref.invariant("heat_matches_signals"), ref.invariant("numeric_storage_bounds")]
    forbids = [
        ael.Forbid(ref.component("cli")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("build")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("metrics_store")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("store")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("render")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("source_fetchers")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("metrics_refresh")) { per = [ref.decision("layered_foundations")] }
    ]
}

ael.Component("atomic_io") {
    runtime = "in_process_python"
    title = "Atomic IO"
    statement = "The atomic IO component performs durable text replacement and cross-process repository locking."
    description = "Temporary siblings use unique names and umask-derived permissions; repository_lock uses fcntl on POSIX and msvcrt on Windows."
    satisfies = [ref.requirement("deterministic_build")]
    preserves = [ref.invariant("atomic_artifact_replace"), ref.invariant("serialized_repository_writes")]
    forbids = [
        ael.Forbid(ref.component("cli")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("build")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("metrics_store")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("store")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("site")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("metrics_refresh")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("discovery")) { per = [ref.decision("layered_foundations")] }
    ]
}

ael.Component("crawler_http") {
    runtime = "in_process_python"
    title = "Crawler HTTP"
    statement = "The crawler HTTP component provides shared sessions, timeouts, retries, and transport errors for external fetches."
    description = "Requests retry 429 and 5xx statuses and connection failures up to three attempts, then raise CrawlerError."
    implements = [ref.interface("crawler_transport")]
    uses = [
        ael.Use(ref.component("domain")) { purpose = "Reads the shared user agent and repository constants." }
    ]
    forbids = [
        ael.Forbid(ref.component("source_fetchers")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("metrics_refresh")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("discovery")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("build")) { per = [ref.decision("layered_foundations")] }
        ael.Forbid(ref.component("cli")) { per = [ref.decision("layered_foundations")] }
    ]
}

ael.Component("metrics_store") {
    runtime = "in_process_python"
    title = "Metrics store"
    statement = "The metrics store validates, serializes, and optimistically commits citation, signal, and heat snapshots."
    description = "load_metrics checks schema and heat; save_metrics compares content digests under a repository lock and writes sorted ids."
    implements = [ref.interface("metrics_format")]
    satisfies = [ref.requirement("metrics_collection")]
    uses = [
        ael.Use(ref.component("atomic_io")) {
            purpose = "Locks and atomically replaces the metrics file."
            parts = [ref.component("atomic_io").operation("write_text_atomic"), ref.component("atomic_io").operation("repository_lock")]
        }
        ael.Use(ref.component("heat")) {
            purpose = "Validates signals and recomputes stored heat."
            parts = [ref.component("heat").operation("compute_heat"), ref.component("heat").operation("validate_signal")]
        }
        ael.Use(ref.component("domain")) { purpose = "Uses entry validation errors and repository paths." }
    ]
    preserves = [
        ref.invariant("optimistic_metrics_merge"),
        ref.invariant("manual_citation_priority"),
        ref.invariant("heat_matches_signals"),
        ref.invariant("default_metrics_for_missing"),
        ref.invariant("numeric_storage_bounds"),
    ]
}

ael.Component("store") {
    runtime = "in_process_python"
    title = "SQLite store"
    statement = "The SQLite store rebuilds the queryable database atomically and provides read-only query helpers."
    description = "write_database validates numeric values, creates schema and indexes, populates tags and FTS5 rows, vacuums, and replaces the target."
    implements = [ref.interface("sqlite_schema")]
    uses = [
        ael.Use(ref.component("atomic_io")) {
            purpose = "Creates a temporary database sibling and replaces the target atomically."
            parts = [ref.component("atomic_io").operation("replace_atomic")]
        }
        ael.Use(ref.component("heat")) { purpose = "Shares numeric maxima for citations, signals, and heat." }
        ael.Use(ref.component("metrics_store")) { purpose = "Persists validated metrics records alongside entries." }
        ael.Use(ref.component("domain")) { purpose = "Builds tables from validated entries and taxonomy." }
    ]
    satisfies = [ref.requirement("deterministic_build"), ref.requirement("sqlite_access")]
    preserves = [ref.invariant("numeric_storage_bounds"), ref.invariant("atomic_artifact_replace")]
}

ael.Component("render") {
    runtime = "in_process_python"
    title = "Markdown rendering"
    statement = "The render component turns validated entries, metrics, and taxonomy into README, tag, and validation Markdown."
    description = "Escaping helpers neutralize free text and link destinations while preserving trusted entry and resource links."
    uses = [
        ael.Use(ref.component("heat")) { purpose = "Renders heat thresholds and legend text." }
        ael.Use(ref.component("metrics_store")) { purpose = "Reads citation, signal, and heat records for tables." }
        ael.Use(ref.component("domain")) { purpose = "Renders validated entries, taxonomy tags, and source sections." }
    ]
    satisfies = [ref.requirement("safe_rendering"), ref.requirement("deterministic_build")]
    preserves = [ref.invariant("markdown_escaping")]
}

ael.Component("site") {
    runtime = "in_process_python"
    title = "Site generator"
    statement = "The site generator writes MkDocs pages for entries, tags, sources, data, related links, and BibTeX."
    description = "Generated directories are synchronized, stale marked pages are removed, and maintained files remain untouched."
    uses = [
        ael.Use(ref.component("atomic_io")) {
            purpose = "Writes generated Markdown through atomic replacement."
            parts = [ref.component("atomic_io").operation("write_text_atomic")]
        }
        ael.Use(ref.component("metrics_store")) { purpose = "Displays citations, heat, and signals on site pages." }
        ael.Use(ref.component("render")) { purpose = "Reuses resource grouping, citation formatting, and display sorting." }
        ael.Use(ref.component("domain")) { purpose = "Renders validated entries, taxonomy tags, and source sections." }
    ]
    satisfies = [ref.requirement("site_publication"), ref.requirement("safe_rendering")]
    preserves = [ref.invariant("generated_site_sync"), ref.invariant("markdown_escaping")]
}

ael.Component("graph_hook") {
    runtime = "mkdocs_hook"
    title = "MkDocs graph hook"
    statement = "The graph hook removes the navigation source after literate-nav runs and normalizes the generated graph."
    description = "Duplicate and reciprocal links collapse, invalid links drop, node sizes stay between 7.0 and 27.0, and SUMMARY.md leaves the rendered files."
    satisfies = [ref.requirement("site_publication")]
    preserves = [ref.invariant("graph_normalization")]
}

ael.Component("metrics_refresh") {
    runtime = "in_process_python"
    title = "Metrics refresh"
    statement = "The metrics refresh component fetches citations and social signals, merges them safely, and recomputes heat."
    description = "Refresh preserves manual citations and higher-priority sources, isolates per-source failures, and commits under a repository lock with baseline conflict checks."
    uses = [
        ael.Use(ref.component("build")) {
            purpose = "Loads curated entries before refresh."
            parts = [ref.component("build").operation("load_entries")]
        }
        ael.Use(ref.component("metrics_store")) {
            purpose = "Loads and saves metrics snapshots and validates strict heat."
            parts = [ref.component("metrics_store").operation("load_metrics"), ref.component("metrics_store").operation("save_metrics")]
        }
        ael.Use(ref.component("atomic_io")) {
            purpose = "Serializes the metrics commit with other repository writers."
            parts = [ref.component("atomic_io").operation("repository_lock")]
        }
        ael.Use(ref.component("crawler_http")) {
            purpose = "Creates a shared HTTP session for fetchers."
            parts = [ref.component("crawler_http").operation("build_session")]
        }
        ael.Use(ref.component("source_fetchers")) {
            purpose = "Fetches citation and social engagement data."
            parts = [
                ref.component("source_fetchers").operation("fetch_citations"),
                ref.component("source_fetchers").operation("fetch_social_signals"),
            ]
        }
        ael.Use(ref.component("heat")) {
            purpose = "Recomputes heat after merging signals."
            parts = [ref.component("heat").operation("compute_heat")]
        }
        ael.Use(ref.component("domain")) { purpose = "Uses entry models, taxonomy, and validation errors." }
    ]
    satisfies = [ref.requirement("metrics_collection")]
    preserves = [
        ref.invariant("manual_citation_priority"),
        ref.invariant("heat_matches_signals"),
        ref.invariant("optimistic_metrics_merge"),
        ref.invariant("source_failure_isolation"),
        ref.invariant("default_metrics_for_missing"),
        ref.invariant("offline_refresh_no_network"),
        ref.invariant("serialized_repository_writes"),
    ]
}

ael.Component("source_fetchers") {
    runtime = "in_process_python"
    title = "Source fetchers"
    statement = "Source fetchers parse citation and social API payloads into validated engagement signals."
    description = "Each platform module separates pure payload parsing from network fetching and ignores unrelated or unsupported URLs."
    uses = [
        ael.Use(ref.component("crawler_http")) {
            via = [ref.interface("crawler_transport")]
            purpose = "Uses shared sessions and bounded retry helpers for external APIs."
            parts = [
                ref.component("crawler_http").operation("request_text"),
                ref.component("crawler_http").operation("request_json"),
                ref.component("crawler_http").operation("build_session"),
            ]
        }
        ael.Use(ref.component("heat")) {
            purpose = "Validates fetched engagement signals before returning them."
            parts = [ref.component("heat").operation("validate_signal")]
        }
        ael.Use(ref.component("metrics_store")) { purpose = "Uses UTC collection timestamps for signal records." }
        ael.Use(ref.component("domain")) { purpose = "Reads validated entry URLs, links, arXiv ids, and DOIs." }
    ]
    satisfies = [ref.requirement("metrics_collection")]
    preserves = [ref.invariant("source_failure_isolation")]
}

ael.Component("discovery") {
    runtime = "in_process_python"
    title = "Paper discovery"
    statement = "The discovery component queries arXiv, selects relevant papers, and writes draft entries with default metrics."
    description = "Selection deduplicates against existing entries and candidates, enforces limits and relevance, and rolls back newly written entries if metrics saving fails."
    uses = [
        ael.Use(ref.component("build")) {
            purpose = "Loads existing entries and atomically writes new entry files."
            parts = [
                ref.component("build").operation("load_entries"),
                ref.component("build").operation("write_entry_file"),
            ]
        }
        ael.Use(ref.component("metrics_store")) {
            purpose = "Reads existing metrics, adds defaults, and saves the merged snapshot."
            parts = [ref.component("metrics_store").operation("load_metrics"), ref.component("metrics_store").operation("save_metrics")]
        }
        ael.Use(ref.component("atomic_io")) {
            purpose = "Serializes discovery commits with other repository writers."
            parts = [ref.component("atomic_io").operation("repository_lock")]
        }
        ael.Use(ref.component("crawler_http")) {
            purpose = "Queries arXiv through bounded HTTP retries."
            parts = [ref.component("crawler_http").operation("request_text"), ref.component("crawler_http").operation("build_session")]
        }
        ael.Use(ref.component("domain")) { purpose = "Uses entry models, slug and URL helpers, and taxonomy validation." }
    ]
    satisfies = [ref.requirement("paper_discovery")]
    preserves = [
        ref.invariant("unique_entries"),
        ref.invariant("discovery_filter_dedupe"),
        ref.invariant("discovery_dry_run_no_writes"),
        ref.invariant("discovery_rollback"),
        ref.invariant("optimistic_metrics_merge"),
        ref.invariant("default_metrics_for_missing"),
        ref.invariant("serialized_repository_writes"),
    ]
}

ael.Component("build") {
    runtime = "in_process_python"
    title = "Build pipeline"
    statement = "The build pipeline validates the repository, computes statistics, and writes exports, README, tags, and site pages."
    description = "build_all holds the repository lock, loads state once, and delegates SQLite, export, Markdown, and site generation to dedicated components."
    uses = [
        ael.Use(ref.component("atomic_io")) {
            purpose = "Locks the repository and writes exports atomically."
            parts = [ref.component("atomic_io").operation("repository_lock"), ref.component("atomic_io").operation("write_text_atomic")]
        }
        ael.Use(ref.component("metrics_store")) {
            purpose = "Loads metrics snapshots and fills missing records with defaults."
            parts = [ref.component("metrics_store").operation("load_metrics"), ref.component("metrics_store").operation("merge_default_records")]
        }
        ael.Use(ref.component("render")) {
            purpose = "Renders README and generated tag reference."
            parts = [ref.component("render").operation("render_readme"), ref.component("render").operation("render_tags_doc")]
        }
        ael.Use(ref.component("site")) {
            purpose = "Writes generated MkDocs pages from the build snapshot."
            parts = [ref.component("site").operation("write_site")]
        }
        ael.Use(ref.component("store")) {
            purpose = "Rebuilds the SQLite database from the validated snapshot."
            parts = [ref.component("store").operation("write_database")]
        }
        ael.Use(ref.component("domain")) { purpose = "Loads and validates entries, taxonomy, and repository paths." }
    ]
    satisfies = [ref.requirement("deterministic_build")]
    preserves = [
        ref.invariant("build_validation_gate"),
        ref.invariant("atomic_artifact_replace"),
        ref.invariant("serialized_repository_writes"),
        ref.invariant("default_metrics_for_missing"),
        ref.invariant("numeric_storage_bounds"),
        ref.invariant("unique_entries"),
    ]
}

ael.Component("validation") {
    runtime = "in_process_python"
    title = "Repository validation"
    statement = "The validation component evaluates repository state and produces reports, changed-entry summaries, and labels."
    description = "Optional URL checks issue bounded HTTP requests and report unreachable links as warnings rather than blocking errors."
    uses = [
        ael.Use(ref.component("build")) {
            purpose = "Loads validated repository state for reporting."
            parts = [ref.component("build").operation("load_repository")]
        }
        ael.Use(ref.component("domain")) { purpose = "Uses entry path patterns, source types, and validation errors." }
    ]
    satisfies = [ref.requirement("schema_validation"), ref.requirement("validation_reporting")]
    preserves = [ref.invariant("unique_entries")]
}

ael.Component("cli") {
    runtime = "subprocess_cli"
    title = "CLI entry point"
    statement = "The CLI resolves the repository root and dispatches build, validate, stats, query, new, refresh, and discover commands."
    description = "Queries read SQLite directly in read-only mode; refresh and discover delegate to their pipelines and then rebuild by default."
    implements = [ref.interface("cli_contract")]
    uses = [
        ael.Use(ref.component("build")) {
            purpose = "Runs full repository builds."
            parts = [ref.component("build").operation("build_all")]
        }
        ael.Use(ref.component("render")) {
            purpose = "Formats query rows and validation reports."
            parts = [ref.component("render").operation("render_validation_report")]
        }
        ael.Use(ref.component("validation")) {
            purpose = "Runs dataset validation and emits reports and labels."
            parts = [ref.component("validation").operation("validate_repository")]
        }
        ael.Use(ref.component("domain")) { purpose = "Resolves paths, taxonomy tags, entry ids, and status constants." }
        ael.Use(ref.component("store")) {
            via = [ref.interface("sqlite_schema")]
            purpose = "Reads the generated SQLite schema for read-only query commands."
            parts = [ref.component("store").state("database")]
        }
        ael.Use(ref.component("metrics_refresh")) {
            purpose = "Runs the metrics refresh command."
            parts = [ref.component("metrics_refresh").operation("refresh_metrics")]
        }
        ael.Use(ref.component("discovery")) {
            purpose = "Runs the arXiv discovery command."
            parts = [ref.component("discovery").operation("discover")]
        }
    ]
    satisfies = [ref.requirement("draft_creation"), ref.requirement("sqlite_access")]
    preserves = [ref.invariant("read_only_queries")]
}

ael.State(ref.component("domain"), "catalog") {
    form = "store"
    persistence = "disk"
    access = "shared_write"
    concurrency = "atomic"
    title = "Curated catalog"
    statement = "The catalog stores curated entry YAML files and the tag taxonomy as the canonical dataset."
    description = "Contributors and discovery write entries; builds, validation, and fetchers read them."
    preserves = [ref.invariant("unique_entries")]
}

ael.State(ref.component("metrics_store"), "metrics_snapshot") {
    form = "store"
    persistence = "disk"
    access = "shared_write"
    concurrency = "mutex"
    consistency = "optimistic digest check under a repository lock"
    title = "Metrics snapshot"
    statement = "The metrics snapshot stores citation counts, engagement signals, and derived heat for curated entries."
    description = "Records are keyed by entry id; refresh and discovery replace the whole file only when its digest still matches."
    preserves = [
        ref.invariant("optimistic_metrics_merge"),
        ref.invariant("manual_citation_priority"),
        ref.invariant("heat_matches_signals"),
    ]
}

ael.State(ref.component("store"), "database") {
    form = "store"
    persistence = "disk"
    access = "shared_read"
    concurrency = "atomic"
    consistency = "rebuilt atomically from one validated repository snapshot"
    title = "SQLite database"
    statement = "The SQLite database is a read-only-queryable projection of entries, tags, and metrics."
    description = "Builds create a temporary database, populate tables and FTS5, vacuum, and atomically replace data/rua.sqlite."
    preserves = [ref.invariant("numeric_storage_bounds")]
}

ael.State(ref.component("build"), "exports") {
    form = "store"
    persistence = "disk"
    access = "owner_only"
    concurrency = "atomic"
    consistency = "generated from one build snapshot and timestamp"
    title = "Generated exports"
    statement = "The build writes JSON, CSV, and statistics exports from the same snapshot as other generated artifacts."
    description = "Files under data/exports are replaced atomically and never read back as inputs."
    preserves = [ref.invariant("atomic_artifact_replace")]
}

ael.State(ref.component("build"), "generated_docs") {
    form = "store"
    persistence = "disk"
    access = "shared_read"
    concurrency = "atomic"
    consistency = "rendered from the same validated snapshot and timestamp as the database"
    title = "Generated docs"
    statement = "The build writes the root README and generated tag reference from the validated snapshot."
    description = "README.md and docs/TAGS.md are derived artifacts and are replaced atomically alongside exports and site pages."
    preserves = [ref.invariant("atomic_artifact_replace"), ref.invariant("markdown_escaping")]
}

ael.State(ref.component("site"), "generated_pages") {
    form = "store"
    persistence = "disk"
    access = "owner_only"
    concurrency = "atomic"
    consistency = "generated Markdown synchronized against the current validated dataset"
    title = "Generated site pages"
    statement = "The site generator owns generated Markdown pages for entries, sources, tags, and overview routes."
    description = "Only files in entries, sources, and tags carry the generated marker and are eligible for cleanup."
    preserves = [ref.invariant("generated_site_sync")]
}

impl.Bind(ref.component("domain")) {
    owns = [
        impl.glob("src/rua_awesome/config.py", "Repository paths and shared constants."),
        impl.glob("src/rua_awesome/models.py", "Entry schema, validation, and duplicate detection."),
        impl.glob("src/rua_awesome/taxonomy.py", "Taxonomy loading and tag helpers."),
        impl.glob("src/rua_awesome/__init__.py", "Package version metadata shared by relative imports."),
    ]
}

impl.Bind(ref.component("heat")) {
    owns = [impl.glob("src/rua_awesome/heat.py", "Weighted heat computation and signal validation.")]
}

impl.Bind(ref.component("atomic_io")) {
    owns = [impl.glob("src/rua_awesome/atomic.py", "Atomic file replacement and repository locking.")]
}

impl.Bind(ref.component("metrics_store")) {
    owns = [impl.glob("src/rua_awesome/metrics.py", "Metrics schema, loading, validation, and saving.")]
}

impl.Bind(ref.component("store")) {
    owns = [impl.glob("src/rua_awesome/store.py", "SQLite schema, rebuild, and query helpers.")]
}

impl.Bind(ref.component("render")) {
    owns = [impl.glob("src/rua_awesome/render.py", "README, tag reference, and validation-report rendering.")]
}

impl.Bind(ref.component("site")) {
    owns = [impl.glob("src/rua_awesome/site.py", "MkDocs page generation for entries, tags, sources, and data.")]
}

impl.Bind(ref.component("graph_hook")) {
    owns = [impl.glob("scripts/mkdocs_graph.py", "MkDocs hook that normalizes graph.json and removes SUMMARY.md.")]
}

impl.Bind(ref.component("build")) {
    owns = [impl.glob("src/rua_awesome/build.py", "Repository loading, statistics, exports, and build orchestration.")]
}

impl.Bind(ref.component("validation")) {
    owns = [impl.glob("src/rua_awesome/validate.py", "Validation reports, changed-file labels, and URL checks.")]
}

impl.Bind(ref.component("cli")) {
    owns = [
        impl.glob("src/rua_awesome/cli.py", "CLI parser, commands, and query implementation."),
        impl.glob("src/rua_awesome/__main__.py", "Module execution entry point."),
    ]
}

impl.Bind(ref.component("crawler_http")) {
    owns = [impl.glob("src/rua_awesome/crawlers/http.py", "Shared HTTP session, retries, timeout, and CrawlerError.")]
}

impl.Bind(ref.component("source_fetchers")) {
    owns = [
        impl.glob("src/rua_awesome/crawlers/__init__.py", "Crawler package marker."),
        impl.glob("src/rua_awesome/crawlers/bilibili.py", "Bilibili video payload parsing and fetch."),
        impl.glob("src/rua_awesome/crawlers/citations.py", "Semantic Scholar, OpenAlex, and Crossref citation fetchers."),
        impl.glob("src/rua_awesome/crawlers/github.py", "GitHub repository URL extraction and stats fetch."),
        impl.glob("src/rua_awesome/crawlers/hackernews.py", "Hacker News story matching and signal parsing."),
        impl.glob("src/rua_awesome/crawlers/huggingface.py", "Hugging Face model and dataset signal parsing."),
        impl.glob("src/rua_awesome/crawlers/reddit.py", "Reddit thread parsing and fetch."),
        impl.glob("src/rua_awesome/crawlers/x.py", "X/Twitter FxTwitter payload parsing and fetch."),
        impl.glob("src/rua_awesome/crawlers/youtube.py", "YouTube view-count parsing and fetch."),
    ]
}

impl.Bind(ref.component("metrics_refresh")) {
    owns = [impl.glob("src/rua_awesome/crawlers/metrics.py", "Metrics refresh orchestration and conflict-safe commit.")]
}

impl.Bind(ref.component("discovery")) {
    owns = [impl.glob("src/rua_awesome/crawlers/discover.py", "arXiv discovery, selection, draft writing, and rollback.")]
}
