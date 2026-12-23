import ael.impl
import ael.ref

impl.Bind(ref.component("atomic_io").operation("repository_lock")) {
    code = [impl.symbol("repository_lock")]
    verified_by = [
        impl.symbol("test_repository_lock_serializes_processes", purpose = "Starts competing processes and asserts that lock ownership is serialized."),
        impl.symbol("test_concurrent_full_builds_leave_one_consistent_snapshot", purpose = "Runs concurrent builds and asserts one complete consistent artifact set."),
    ]
    unverified = [impl.Gap { reason = "Windows locking is exercised through a simulated backend on this host, not a native Windows process run." }]
}

impl.Bind(ref.component("atomic_io").operation("write_text_atomic")) {
    code = [impl.symbol("write_text_atomic")]
    verified_by = [
        impl.symbol("test_atomic_text_write_preserves_permissions_and_respects_umask", purpose = "Checks complete atomic text output, retained mode bits, and temporary-file cleanup."),
        impl.symbol("test_concurrent_writes_use_unique_temp_files", purpose = "Concurrent writes use distinct siblings and leave a complete destination."),
    ]
    unverified = [impl.Gap { reason = "No test injects a crash between fsync and replacement to prove power-loss durability." }]
}

impl.Bind(ref.component("atomic_io").operation("replace_atomic")) {
    code = [impl.symbol("replace_atomic")]
    verified_by = [
        impl.symbol("test_build_preserves_existing_artifact_permissions", purpose = "Build replacement retains the permissions of existing generated artifacts."),
    ]
    unverified = [impl.Gap { reason = "No direct test forces chmod or os.replace to fail and inspects both source and target cleanup." }]
}

impl.Bind(ref.component("heat").operation("compute_heat")) {
    code = [impl.symbol("compute_heat")]
    verified_by = [
        impl.symbol("test_compute_heat_example", purpose = "Checks the weighted logarithmic score against a hand-computed example."),
        impl.symbol("test_heat_level_thresholds", purpose = "Checks cold, warm, hot, and blazing boundaries."),
        impl.symbol("test_compute_heat_rejects_non_finite_values", purpose = "Checks that non-finite citations and signals fail validation."),
    ]
}

impl.Bind(ref.component("heat").operation("validate_signal")) {
    code = [impl.symbol("validate_signal")]
    verified_by = [
        impl.symbol("test_validate_signal_rejects_bad_values", purpose = "Checks malformed, unknown, and negative signal rejection."),
        impl.symbol("test_validate_signal_rejects_values_above_sqlite_real_range", purpose = "Checks upper numeric storage bounds."),
    ]
}

impl.Bind(ref.component("metrics_store").operation("load_metrics")) {
    code = [impl.symbol("load_metrics")]
    verified_by = [
        impl.symbol("test_build_rejects_stale_heat_snapshot", purpose = "Checks strict loading rejects stored heat that no longer matches signals."),
        impl.symbol("test_validate_metrics_record_rejects_non_finite_signal_value", purpose = "Checks strict metrics validation rejects unsafe numeric values."),
    ]
}

impl.Bind(ref.component("metrics_store").operation("merge_default_records")) {
    code = [impl.symbol("merge_default_records")]
    verified_by = [
        impl.symbol("test_build_synthesizes_zero_metrics_with_warning", purpose = "Checks missing entries receive cold zero defaults and a warning."),
    ]
}

impl.Bind(ref.component("metrics_store").operation("save_metrics")) {
    code = [impl.symbol("save_metrics")]
    verified_by = [
        impl.symbol("test_save_metrics_rejects_stale_whole_file_snapshot", purpose = "Checks a changed on-disk digest blocks stale replacement."),
        impl.symbol("test_refresh_atomic_write_failure_leaves_original_file", purpose = "Checks replacement failure preserves the original missing or existing file state and removes temporary siblings."),
    ]
}

impl.Bind(ref.component("store").operation("write_database")) {
    code = [impl.symbol("write_database")]
    verified_by = [
        impl.symbol("test_write_database_rejects_unrepresentable_metrics_before_creation", purpose = "Checks numeric bounds fail before a temporary database is created."),
        impl.symbol("test_build_all_creates_sqlite_exports_readme_and_tags", purpose = "Checks the built database contains the expected queryable tables and rows."),
    ]
}

impl.Bind(ref.component("render").operation("render_readme")) {
    code = [impl.symbol("render_readme")]
    verified_by = [
        impl.symbol("test_entry_table_keeps_escaped_venue_text_in_one_cell", purpose = "Checks hostile venue text cannot add Markdown table cells."),
        impl.symbol("test_entry_table_preserves_trusted_links_with_hostile_free_text", purpose = "Checks trusted links survive while free text stays literal."),
    ]
}

impl.Bind(ref.component("render").operation("render_tags_doc")) {
    code = [impl.symbol("render_tags_doc")]
    verified_by = [
        impl.symbol("test_build_all_creates_sqlite_exports_readme_and_tags", purpose = "Checks the tag reference is generated alongside other artifacts."),
    ]
}

impl.Bind(ref.component("render").operation("render_validation_report")) {
    code = [impl.symbol("render_validation_report")]
    verified_by = [
        impl.symbol("test_cli_build_query_validate", purpose = "Checks the validate command writes a Markdown report with a passing status."),
    ]
}

impl.Bind(ref.component("site").operation("write_site")) {
    code = [impl.symbol("write_site")]
    verified_by = [
        impl.symbol("test_build_creates_linked_and_graph_ready_site_pages", purpose = "Checks generated entry, source, tag, and data pages link from the build snapshot."),
        impl.symbol("test_site_sync_removes_only_stale_generated_pages", purpose = "Checks cleanup removes marked stale pages while preserving maintained files."),
    ]
}

impl.Bind(ref.component("build").operation("load_entries")) {
    code = [impl.symbol("load_entries")]
    verified_by = [
        impl.symbol("test_load_repository_ignores_non_yaml_files", purpose = "Checks loading accepts YAML entries without treating unrelated files as entries."),
    ]
}

impl.Bind(ref.component("build").operation("load_repository")) {
    code = [impl.symbol("load_repository")]
    verified_by = [
        impl.symbol("test_build_rejects_non_finite_metrics_before_exporting", purpose = "Checks invalid metrics are collected before any export is written."),
        impl.symbol("test_build_synthesizes_zero_metrics_with_warning", purpose = "Checks repository loading reports missing metrics and supplies defaults."),
    ]
}

impl.Bind(ref.component("build").operation("write_entry_file")) {
    code = [impl.symbol("write_text_atomic")]
    verified_by = [
        impl.symbol("test_discover_dry_run_and_metrics_defaults", purpose = "Checks a real discovery run writes a valid entry through the build wrapper while dry-run writes none."),
    ]
}

impl.Bind(ref.component("build").operation("write_exports")) {
    code = [impl.symbol("write_exports")]
    verified_by = [
        impl.symbol("test_build_all_creates_sqlite_exports_readme_and_tags", purpose = "Checks JSON, CSV, and statistics exports are created from the build snapshot."),
        impl.symbol("test_build_export_is_strict_json", purpose = "Checks exports never serialize non-finite JSON numbers."),
    ]
}

impl.Bind(ref.component("build").operation("build_all")) {
    code = [impl.symbol("build_all")]
    verified_by = [
        impl.symbol("test_build_all_creates_sqlite_exports_readme_and_tags", purpose = "Checks all artifact families are generated from one successful build."),
        impl.symbol("test_build_rejects_stale_heat_snapshot", purpose = "Checks validation failure prevents artifact replacement."),
        impl.symbol("test_build_rejects_non_finite_metrics_before_exporting", purpose = "Checks invalid metrics fail before export output."),
        impl.symbol("test_concurrent_full_builds_leave_one_consistent_snapshot", purpose = "Checks concurrent full builds produce one internally consistent generation."),
    ]
    unverified = [impl.Gap { reason = "No test injects a failure after the database or exports are replaced but before site generation, so cross-artifact rollback is not promised." }]
}

impl.Bind(ref.component("validation").operation("validate_repository")) {
    code = [impl.symbol("validate_repository")]
    verified_by = [
        impl.symbol("test_validate_repository_reports_changed_labels_and_errors", purpose = "Checks changed entries, labels, warnings, and blocking errors are reported."),
        impl.symbol("test_cli_validate_reports_failure_for_invalid_entry", purpose = "Checks an invalid entry produces a failing CLI validation result."),
    ]
    unverified = [impl.Gap { reason = "Reachable URL and timeout behavior is not covered by an automated network test; the suite verifies URL syntax and reporting only." }]
}

impl.Bind(ref.component("cli").operation("query_dataset")) {
    code = [impl.symbol("query_rows")]
    verified_by = [
        impl.symbol("test_cli_query_preserves_phrases_operators_and_hyphen_terms", purpose = "Checks FTS5 phrases and operators survive query preparation while hyphenated terms are quoted."),
        impl.symbol("test_cli_query_reports_malformed_search_as_error", purpose = "Checks malformed full-text syntax exits nonzero with an error message."),
        impl.symbol("test_cli_query_filters_sort_limit_and_json", purpose = "Checks filters, sorting, limits, and JSON output against the built database."),
    ]
    unverified = [impl.Gap { reason = "No test attempts a write through the CLI connection to prove SQLite mode=ro rejects mutation." }]
}

impl.Bind(ref.component("cli").operation("create_draft")) {
    code = [impl.symbol("command_new")]
    verified_by = [
        impl.symbol("test_cli_new_creates_valid_draft", purpose = "Checks a valid new command creates a parseable draft with compatible defaults."),
        impl.symbol("test_cli_new_rejects_invalid_explicit_id", purpose = "Checks malformed explicit ids fail before writing."),
        impl.symbol("test_cli_new_rejects_absolute_explicit_id", purpose = "Checks a path-like absolute id is rejected."),
    ]
    unverified = [impl.Gap { reason = "No test covers all unknown-tag and existing-destination branches together with a real CLI invocation." }]
}

impl.Bind(ref.component("crawler_http").operation("build_session")) {
    code = [impl.symbol("build_session")]
}

impl.Bind(ref.component("crawler_http").operation("request_text")) {
    code = [impl.symbol("request_text")]
    unverified = [impl.Gap { reason = "Fetcher tests replace the HTTP helper, so no test exercises request_text retries, timeout, delay sequence, or CrawlerError propagation." }]
}

impl.Bind(ref.component("crawler_http").operation("request_json")) {
    code = [impl.symbol("request_json")]
    unverified = [impl.Gap { reason = "Fetcher tests replace the HTTP helper, so no test exercises request_json retries, timeout, delay sequence, or decoding errors." }]
}

impl.Bind(ref.component("source_fetchers").operation("fetch_citations")) {
    code = [impl.symbol("fetch_citations")]
    verified_by = [
        impl.symbol("test_citation_batch_mapping_and_crossref_fallback", purpose = "Checks Semantic Scholar batch mapping and Crossref fallback values."),
        impl.symbol("test_semantic_scholar_mapping_uses_batch_ids", purpose = "Checks fetched papers map back to the requesting arXiv and DOI identifiers."),
        impl.symbol("test_crossref_when_semantic_scholar_batch_fails", purpose = "Checks one failed citation provider still yields fallback counts and records an error."),
    ]
}

impl.Bind(ref.component("source_fetchers").operation("fetch_social_signals")) {
    code = [
        impl.symbol("fetch_github"),
        impl.symbol("fetch_hackernews"),
        impl.symbol("fetch_reddit"),
        impl.symbol("fetch_x"),
        impl.symbol("fetch_youtube"),
        impl.symbol("fetch_bilibili"),
        impl.symbol("fetch_huggingface"),
    ]
    verified_by = [
        impl.symbol("test_github_url_extraction", purpose = "Checks the repository parser ignores reserved and non-repository paths."),
        impl.symbol("test_hn_matching_and_parsing", purpose = "Checks Hacker News selection and engagement signal parsing."),
        impl.symbol("test_fxtwitter_mapping", purpose = "Checks X engagement fields map to weighted signal names."),
        impl.symbol("test_youtube_html_parsing", purpose = "Checks YouTube view parsing falls back safely."),
        impl.symbol("test_bilibili_json_parsing", purpose = "Checks Bilibili JSON maps views, likes, and comments."),
        impl.symbol("test_huggingface_json_parsing", purpose = "Checks Hugging Face JSON maps likes and downloads."),
        impl.symbol("test_reddit_json_parsing", purpose = "Checks Reddit JSON maps score and comments."),
    ]
    unverified = [impl.Gap { reason = "Platform tests exercise pure extraction and parsing helpers with injected payloads; no test asserts every fetch function wires HTTP retrieval, collected_at, validation, and returned signals together." }]
}

impl.Bind(ref.component("metrics_refresh").operation("refresh_metrics")) {
    code = [impl.symbol("refresh_metrics")]
    verified_by = [
        impl.symbol("test_heat_integration_and_offline_refresh", purpose = "Checks offline refresh preserves stored signals, defaults missing entries, and recomputes heat."),
        impl.symbol("test_manual_citations_and_non_targets_are_preserved", purpose = "Checks manual citations and non-target records remain unchanged."),
        impl.symbol("test_citation_refresh_upgrades_but_never_downgrades_source", purpose = "Checks citation priority upgrades weaker records and refuses downgrade."),
        impl.symbol("test_overlapping_only_refreshes_preserve_both_targets", purpose = "Checks concurrent selective refreshes retain both targeted updates."),
        impl.symbol("test_refresh_preserves_non_target_edit_made_during_fetch", purpose = "Checks a non-target edit committed during fetch survives."),
        impl.symbol("test_refresh_conflicts_when_target_changes_during_fetch", purpose = "Checks a target edit committed during fetch causes a conflict instead of overwrite."),
        impl.symbol("test_refresh_rejects_invalid_merged_snapshot_without_writing", purpose = "Checks invalid merged metrics leave the original file byte-for-byte unchanged."),
    ]
    unverified = [impl.Gap { reason = "No test forces one social fetcher to raise while other platforms and entries continue, so the full per-source recovery branch is not directly proven." }]
}

impl.Bind(ref.component("discovery").operation("discover")) {
    code = [impl.symbol("discover")]
    verified_by = [
        impl.symbol("test_discover_dry_run_and_metrics_defaults", purpose = "Checks dry-run writes nothing while a real run adds an entry and default metrics."),
        impl.symbol("test_discover_rolls_back_entries_when_metrics_save_fails", purpose = "Checks defaults-save failure removes every newly written entry."),
        impl.symbol("test_discover_conflicts_when_target_metrics_change_after_snapshot", purpose = "Checks a targeted metrics change after baseline aborts without partial commit."),
        impl.symbol("test_discover_preserves_non_target_metrics_change_after_snapshot", purpose = "Checks a concurrent non-target metrics edit survives discovery."),
        impl.symbol("test_concurrent_discovers_preserve_both_entries_and_metrics", purpose = "Checks overlapping discovery commits retain both sets of entries and metrics."),
    ]
    unverified = [impl.Gap { reason = "No direct test independently asserts withdrawn, category, and lookback-window filtering; deduplication and commit safety have separate regressions." }]
}

impl.Bind(ref.component("graph_hook").operation("normalize_graph")) {
    code = [impl.symbol("_normalise_graph"), impl.symbol("on_post_build")]
    verified_by = [
        impl.symbol("test_normalise_graph_deduplicates_reciprocal_edges_and_caps_sizes", purpose = "Checks duplicate edges collapse, invalid links drop, and node sizes stay bounded."),
        impl.symbol("test_post_build_rewrites_existing_graph_file", purpose = "Checks the post-build hook replaces an existing generated graph file."),
    ]
}

impl.Bind(ref.component("graph_hook").operation("remove_navigation_source")) {
    code = [impl.symbol("on_files")]
    verified_by = [
        impl.symbol("test_on_files_removes_only_generated_summary_after_literate_nav", purpose = "Checks only the generated SUMMARY.md navigation source leaves the file list."),
    ]
}

impl.Bind(ref.flow("publish_workflow")) {
    code = [impl.file(".github/workflows/publish.yml", "Main-branch artifact rebuild and review pull request workflow.")]
}

impl.Bind(ref.flow("refresh_workflow")) {
    code = [impl.file(".github/workflows/refresh-metrics.yml", "Scheduled and manual metrics refresh workflow.")]
}

impl.Bind(ref.flow("discover_workflow")) {
    code = [impl.file(".github/workflows/discover.yml", "Scheduled and manual paper discovery workflow.")]
}

impl.Bind(ref.flow("validate_pr_workflow")) {
    code = [impl.file(".github/workflows/validate.yml", "Pull request lint, test, validation, build, and site workflow.")]
}

impl.Bind(ref.flow("site_deploy_workflow")) {
    code = [impl.file(".github/workflows/pages.yml", "Strict MkDocs build and GitHub Pages deployment workflow.")]
}

impl.Bind(ref.invariant("unique_entries")) {
    verified_by = [
        impl.symbol("test_find_duplicate_errors", purpose = "Checks duplicate ids, normalized URLs, and arXiv base identifiers are reported."),
        impl.symbol("test_validate_entry_rejects_bad_links_and_id_mismatch", purpose = "Checks filename, directory, and entry identity mismatches are rejected."),
        impl.symbol("test_dedupe_across_existing_and_candidates", purpose = "Checks discovery skips existing, repeated, and title-duplicate papers."),
    ]
}

impl.Bind(ref.invariant("build_validation_gate")) {
    verified_by = [
        impl.symbol("test_build_rejects_stale_heat_snapshot", purpose = "Checks stale heat fails a build before artifact output."),
        impl.symbol("test_build_rejects_non_finite_metrics_before_exporting", purpose = "Checks invalid numeric metrics fail before exports exist."),
        impl.symbol("test_write_database_rejects_unrepresentable_metrics_before_creation", purpose = "Checks the database writer rejects unsafe numeric values before temporary-file creation."),
    ]
    unverified = [impl.Gap { reason = "The suite does not inject every invalid entry class and assert that every pre-existing artifact remains byte-for-byte unchanged." }]
}

impl.Bind(ref.invariant("atomic_artifact_replace")) {
    verified_by = [
        impl.symbol("test_atomic_text_write_preserves_permissions_and_respects_umask", purpose = "Checks atomic replacement preserves mode bits and leaves no temporary sibling."),
        impl.symbol("test_concurrent_writes_use_unique_temp_files", purpose = "Checks concurrent replacement uses unique siblings and leaves one complete file."),
        impl.symbol("test_build_preserves_existing_artifact_permissions", purpose = "Checks generated artifact replacement preserves existing permissions."),
        impl.symbol("test_refresh_atomic_write_failure_leaves_original_file", purpose = "Checks a failed replacement preserves the original bytes and cleans temporary siblings."),
    ]
    unverified = [impl.Gap { reason = "No test simulates a machine crash between fsync and atomic rename, so power-loss behavior depends on the recorded filesystem assumption." }]
}

impl.Bind(ref.invariant("serialized_repository_writes")) {
    verified_by = [
        impl.symbol("test_repository_lock_serializes_processes", purpose = "Checks separate processes cannot enter the repository critical section concurrently."),
        impl.symbol("test_concurrent_full_builds_leave_one_consistent_snapshot", purpose = "Checks concurrent full builds leave one internally consistent generation."),
        impl.symbol("test_discover_waits_for_build_lock_and_preserves_data", purpose = "Checks discovery waits for a held build lock before writing."),
        impl.symbol("test_discover_and_refresh_preserve_both_updates", purpose = "Checks coordinated discovery and refresh commits preserve each other's work."),
    ]
    unverified = [impl.Gap { reason = "Windows byte-range locking is validated with a simulated backend, not a native Windows integration run." }]
}

impl.Bind(ref.invariant("optimistic_metrics_merge")) {
    verified_by = [
        impl.symbol("test_save_metrics_rejects_stale_whole_file_snapshot", purpose = "Checks whole-file digest mismatch prevents stale replacement."),
        impl.symbol("test_refresh_conflicts_when_target_changes_during_fetch", purpose = "Checks a changed target record causes refresh conflict."),
        impl.symbol("test_refresh_preserves_non_target_edit_made_during_fetch", purpose = "Checks a non-target edit made during fetch survives refresh."),
        impl.symbol("test_discover_conflicts_when_target_metrics_change_after_snapshot", purpose = "Checks a changed target causes discovery to abort."),
        impl.symbol("test_discover_preserves_non_target_metrics_change_after_snapshot", purpose = "Checks a non-target edit made after baseline survives discovery."),
    ]
}

impl.Bind(ref.invariant("manual_citation_priority")) {
    verified_by = [
        impl.symbol("test_manual_citations_and_non_targets_are_preserved", purpose = "Checks refresh keeps manual citation counts and sources unchanged."),
        impl.symbol("test_citation_refresh_upgrades_but_never_downgrades_source", purpose = "Checks higher-priority citations replace weaker ones while fallback never downgrades."),
    ]
}

impl.Bind(ref.invariant("heat_matches_signals")) {
    verified_by = [
        impl.symbol("test_compute_heat_example", purpose = "Checks the weighted logarithmic formula against a hand-computed score."),
        impl.symbol("test_heat_level_thresholds", purpose = "Checks the four heat-level threshold bands."),
        impl.symbol("test_build_rejects_stale_heat_snapshot", purpose = "Checks strict build validation rejects stored heat inconsistent with signals."),
        impl.symbol("test_heat_integration_and_offline_refresh", purpose = "Checks refresh stores recalculated heat accepted by strict validation."),
    ]
}

impl.Bind(ref.invariant("numeric_storage_bounds")) {
    verified_by = [
        impl.symbol("test_validate_signal_rejects_non_finite_values", purpose = "Checks signal validation rejects NaN and infinities."),
        impl.symbol("test_validate_signal_rejects_values_above_sqlite_real_range", purpose = "Checks signal values above SQLite real range are rejected."),
        impl.symbol("test_validate_metrics_record_rejects_citation_count_above_sqlite_integer", purpose = "Checks citation counts above SQLite integer range are rejected."),
        impl.symbol("test_build_rejects_non_finite_metrics_before_exporting", purpose = "Checks build rejects non-finite metrics before exports."),
        impl.symbol("test_write_database_rejects_unrepresentable_metrics_before_creation", purpose = "Checks database creation rejects values that SQLite or strict JSON cannot represent."),
    ]
}

impl.Bind(ref.invariant("source_failure_isolation")) {
    verified_by = [
        impl.symbol("test_crossref_when_semantic_scholar_batch_fails", purpose = "Checks a failed Semantic Scholar request is recorded while Crossref fallback still returns a count."),
    ]
    unverified = [impl.Gap { reason = "No test forces a citation or social fetcher to fail while preserving that source's prior stored values and completing other sources in the same refresh." }]
}

impl.Bind(ref.invariant("default_metrics_for_missing")) {
    verified_by = [
        impl.symbol("test_build_synthesizes_zero_metrics_with_warning", purpose = "Checks builds synthesize cold zero defaults in memory and report missing ids."),
        impl.symbol("test_heat_integration_and_offline_refresh", purpose = "Checks offline refresh persists default records for entries missing from metrics."),
        impl.symbol("test_discover_dry_run_and_metrics_defaults", purpose = "Checks discovery persists default metrics only in a real run."),
    ]
}

impl.Bind(ref.invariant("offline_refresh_no_network")) {
    verified_by = [
        impl.symbol("test_heat_integration_and_offline_refresh", purpose = "Checks offline refresh preserves stored signals and recomputes heat without invoking online fetchers."),
    ]
    unverified = [impl.Gap { reason = "The test does not make an attempted network request fail the run, so preventing every accidental offline network call is not independently proven." }]
}

impl.Bind(ref.invariant("discovery_filter_dedupe")) {
    verified_by = [
        impl.symbol("test_dedupe_across_existing_and_candidates", purpose = "Checks existing and within-batch arXiv and title duplicates are skipped."),
    ]
    unverified = [impl.Gap { reason = "No direct regression exercises withdrawn, irrelevant-category, and out-of-window candidates independently of the deduplication selection test." }]
}

impl.Bind(ref.invariant("discovery_dry_run_no_writes")) {
    verified_by = [
        impl.symbol("test_discover_dry_run_and_metrics_defaults", purpose = "Checks dry-run returns planned ids while leaving entries and metrics absent."),
    ]
}

impl.Bind(ref.invariant("discovery_rollback")) {
    verified_by = [
        impl.symbol("test_discover_rolls_back_entries_when_metrics_save_fails", purpose = "Checks a metrics-save failure unlinks newly created entry files."),
    ]
}

impl.Bind(ref.invariant("markdown_escaping")) {
    verified_by = [
        impl.symbol("test_markdown_literal_text_neutralises_parser_syntax", purpose = "Checks hostile HTML, image, and Markdown syntax renders as literal text."),
        impl.symbol("test_entry_table_keeps_escaped_venue_text_in_one_cell", purpose = "Checks table-cell escaping prevents extra columns."),
        impl.symbol("test_entry_table_renders_free_text_literally", purpose = "Checks free-text fields cannot introduce active Markdown or HTML."),
        impl.symbol("test_entry_table_preserves_trusted_links_with_hostile_free_text", purpose = "Checks validated links remain usable while adjacent free text stays escaped."),
    ]
    unverified = [impl.Gap { reason = "Escaping behavior is covered for renderer output and generated site helpers, but no browser-level test executes every generated navigation context." }]
}

impl.Bind(ref.invariant("generated_site_sync")) {
    verified_by = [
        impl.symbol("test_site_sync_removes_only_stale_generated_pages", purpose = "Checks only stale generated-marker pages are removed and maintained pages survive."),
    ]
}

impl.Bind(ref.invariant("graph_normalization")) {
    verified_by = [
        impl.symbol("test_normalise_graph_deduplicates_reciprocal_edges_and_caps_sizes", purpose = "Checks duplicate and reciprocal links collapse and node sizes stay within bounds."),
        impl.symbol("test_post_build_rewrites_existing_graph_file", purpose = "Checks the hook rewrites an existing generated graph file."),
        impl.symbol("test_on_files_removes_only_generated_summary_after_literate_nav", purpose = "Checks only the generated navigation source is removed."),
    ]
}

impl.Bind(ref.invariant("read_only_queries")) {
    verified_by = [
        impl.symbol("test_cli_query_preserves_phrases_operators_and_hyphen_terms", purpose = "Checks valid FTS5 query syntax is preserved while hyphenated terms are quoted."),
        impl.symbol("test_cli_query_reports_malformed_search_as_error", purpose = "Checks malformed full-text queries exit nonzero without a traceback."),
    ]
    unverified = [impl.Gap { reason = "No test attempts a database mutation through the CLI connection to prove mode=ro blocks writes." }]
}
