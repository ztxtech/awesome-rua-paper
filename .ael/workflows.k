import ael
import ael.ref

ael.Flow("publish_workflow") {
    title = "Publish dataset workflow"
    statement = "Publishing validates and rebuilds changed data or source, then proposes generated artifacts through a review pull request."
    description = "A main-branch push runs validation, build, and tests, commits only database, exports, README, and tag reference changes to bot/publish, and opens or updates one pull request instead of writing main."
    mode = "pipeline"
    trigger = "Push to main for curated data, package source, templates, configuration, or docs."
    steps = [
        ref.component("validation").operation("validate_repository"),
        ref.flow("build_workflow"),
        "Run pytest and stage only generated artifacts.",
        "Force-push changed artifacts to bot/publish and open or update a review pull request.",
    ]
    effects = ["io"]
    preserves = [
        ref.invariant("build_validation_gate"),
        ref.invariant("serialized_repository_writes"),
    ]
    satisfies = [
        ref.requirement("automated_publishing"),
        ref.requirement("deterministic_build"),
    ]
}

ael.Flow("refresh_workflow") {
    title = "Refresh metrics workflow"
    statement = "Scheduled or manual metric refresh updates the snapshot, rebuilds artifacts, checks the repository, and proposes reviewable changes."
    description = "The workflow invokes the online refresh command, validates and tests the result, pushes changed metrics and generated artifacts to bot/refresh-metrics, opens or updates its pull request, and maintains one automation-failure issue when a run fails."
    mode = "pipeline"
    trigger = "Daily schedule or workflow_dispatch with an optional entry id."
    steps = [
        ref.flow("online_metrics_refresh_flow"),
        ref.flow("build_workflow"),
        ref.component("validation").operation("validate_repository"),
        "Run pytest and commit refreshed metrics plus generated artifacts to bot/refresh-metrics.",
        "Open or update the review pull request, and update the automation-failure issue on failure.",
    ]
    effects = ["io"]
    preserves = [
        ref.invariant("manual_citation_priority"),
        ref.invariant("optimistic_metrics_merge"),
        ref.invariant("atomic_artifact_replace"),
    ]
    satisfies = [
        ref.requirement("automated_publishing"),
        ref.requirement("metrics_collection"),
    ]
}

ael.Flow("discover_workflow") {
    title = "Discover papers workflow"
    statement = "Scheduled or manual discovery proposes newly found papers through a review pull request with explicit gate labels."
    description = "The workflow discovers papers, rebuilds artifacts, validates and tests, pushes bot/discover, and opens or updates a pull request. It squash-merges only when the repository variable RUA_AUTO_MERGE_DISCOVERED is true and warns instead when merge is unavailable."
    mode = "pipeline"
    trigger = "Daily schedule or workflow_dispatch with lookback days and entry limit."
    steps = [
        ref.flow("paper_discovery_flow"),
        ref.flow("build_workflow"),
        ref.component("validation").operation("validate_repository"),
        "Run pytest and push changed entries and generated artifacts to bot/discover.",
        "Open or update the review pull request, then squash-merge only when RUA_AUTO_MERGE_DISCOVERED is true.",
    ]
    effects = ["io"]
    preserves = [
        ref.invariant("discovery_filter_dedupe"),
        ref.invariant("discovery_rollback"),
    ]
    satisfies = [
        ref.requirement("automated_publishing"),
        ref.requirement("paper_discovery"),
    ]
}

ael.Flow("validate_pr_workflow") {
    title = "Validate pull request workflow"
    statement = "Pull request automation lints, tests, validates, rebuilds, checks the strict site, and publishes validation evidence."
    description = "Ruff and pytest run before repository validation. When validation succeeds, the workflow rebuilds artifacts and runs mkdocs build --strict; it always uploads a report and fails the job when validation reported blocking errors."
    mode = "pipeline"
    trigger = "Pull request touching data, source, scripts, tests, documentation, templates, configuration, or workflows."
    steps = [
        "Run Ruff and pytest.",
        ref.component("validation").operation("validate_repository"),
        ref.flow("build_workflow"),
        "Run mkdocs build --strict after successful validation and build.",
        "Upload the validation report and fail the job when validation reported errors.",
    ]
    effects = ["io"]
    preserves = [
        ref.invariant("build_validation_gate"),
        ref.invariant("unique_entries"),
    ]
    satisfies = [
        ref.requirement("schema_validation"),
        ref.requirement("validation_reporting"),
    ]
}

ael.Flow("site_deploy_workflow") {
    title = "Deploy site workflow"
    statement = "Website automation rebuilds generated pages and deploys a strict MkDocs build to GitHub Pages."
    description = "On relevant main-branch pushes, daily schedule, or manual dispatch, the workflow validates, rebuilds data and site sources, builds MkDocs strictly, uploads the Pages artifact, and deploys it with Pages permissions."
    mode = "pipeline"
    trigger = "Push to main for data, source, scripts, templates, documentation, assets, configuration, or workflow changes; daily schedule; or workflow_dispatch."
    steps = [
        ref.component("validation").operation("validate_repository"),
        ref.flow("build_workflow"),
        "Build MkDocs strictly and upload the generated site artifact.",
        "Deploy the uploaded artifact to GitHub Pages.",
    ]
    effects = ["io"]
    preserves = [
        ref.invariant("generated_site_sync"),
        ref.invariant("markdown_escaping"),
        ref.invariant("graph_normalization"),
    ]
    satisfies = [
        ref.requirement("site_publication"),
        ref.requirement("safe_rendering"),
        ref.requirement("automated_publishing"),
    ]
}
