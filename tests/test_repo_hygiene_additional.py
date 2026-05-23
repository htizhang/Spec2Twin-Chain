from __future__ import annotations

from pathlib import Path
import re
import tomllib


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_repo_root_markdown_surface_is_intentional() -> None:
    local_planning_files = {"findings.md", "progress.md", "task_plan.md"}
    actual = {
        path.name
        for path in PROJECT_ROOT.glob("*.md")
        if path.name not in local_planning_files
    }

    assert actual == {
        "README.md",
        "CONTRIBUTING.md",
        "METHODOLOGY.md",
        "architecture.md",
    }


def _read(path: str) -> str:
    return (PROJECT_ROOT / path).read_text(encoding="utf-8")


def test_core_ownership_readmes_exist_and_share_boundary_sections() -> None:
    required_sections = {
        "## What this folder owns",
        "## What this folder does not own",
        "## Canonical entry points",
        "## Important subfolders / files",
        "## How this connects to METHODOLOGY.md",
        "## How this connects to architecture.md",
    }
    readme_paths = [
        "src/dt_builder_backend/README.md",
        "src/dt_builder_research/README.md",
        "app_bundle/README.md",
    ]

    for relative in readme_paths:
        path = PROJECT_ROOT / relative
        assert path.is_file(), relative
        content = path.read_text(encoding="utf-8")
        for section in required_sections:
            assert section in content, f"{relative} missing {section}"
        assert "METHODOLOGY.md" in content
        assert "architecture.md" in content


def test_core_ownership_readmes_label_cross_layer_non_ownership() -> None:
    backend = _read("src/dt_builder_backend/README.md").lower()
    research = _read("src/dt_builder_research/README.md").lower()
    bundle = _read("app_bundle/README.md").lower()

    assert "concrete codex app-server orchestration" in backend
    assert "research-run ledgers" in backend
    assert "paper-specific experiment claims" in backend
    assert "hand-authored app-bundle source assets" in backend

    assert "backend package compilation rules" in research
    assert "deterministic runtime semantics" in research
    assert "app-bundle source-of-truth assets" in research
    assert "frozen formal methodology text" in research

    assert "runtime execution logic" in bundle
    assert "optimizer behavior" in bundle
    assert "methodology semantics" in bundle
    assert "paper result claims" in bundle


def test_root_readme_links_core_ownership_readmes_without_expanding_root_docs() -> None:
    readme = _read("README.md")

    assert "## Core ownership READMEs" in readme
    assert "src/dt_builder_backend/README.md" in readme
    assert "src/dt_builder_research/README.md" in readme
    assert "app_bundle/README.md" in readme


def test_retired_revision_plans_are_preserved_only_as_maintenance_note() -> None:
    assert not (PROJECT_ROOT / "revision_plans_4_21").exists()
    assert (
        PROJECT_ROOT / "docs" / "maintenance" / "revision_plans_4_21_archive.md"
    ).is_file()


def test_custom_runtime_docs_describe_guardrail_not_hardened_sandbox() -> None:
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    architecture = (PROJECT_ROOT / "architecture.md").read_text(encoding="utf-8")
    validator = (
        PROJECT_ROOT
        / "src"
        / "dt_builder_backend"
        / "runtime"
        / "custom_components"
        / "validator.py"
    ).read_text(encoding="utf-8")

    combined = readme + "\n" + architecture + "\n" + validator
    assert "not a hardened adversarial sandbox" in combined
    assert "guardrail" in combined


def test_invalid_sample_attachment_is_not_at_repo_root() -> None:
    assert not (PROJECT_ROOT / "sample_review_attachment.pdf").exists()
    invalid_fixture = (
        PROJECT_ROOT
        / "tests"
        / "fixtures"
        / "invalid_pdf"
        / "sample_review_attachment.not_pdf.txt"
    )
    assert invalid_fixture.is_file()
    assert invalid_fixture.read_text(encoding="utf-8") == "not numeric"


def test_large_function_backlog_is_tracked_explicitly() -> None:
    backlog = (
        PROJECT_ROOT / "docs" / "maintenance" / "large-function-backlog.md"
    ).read_text(encoding="utf-8")
    assert "_register_all_kpis" in backlog
    assert "_build_candidate_v2" in backlog
    assert "run_build" in backlog


def test_license_blocker_remains_explicitly_documented() -> None:
    contributing = (PROJECT_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "deferred pending owner decision" in contributing


def test_contributing_points_to_existing_architecture_doc() -> None:
    contributing = (PROJECT_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")

    assert "architecture.md" in contributing
    assert "DESIGN.md" not in contributing


def test_paper_experiments_are_curated_public_artifacts() -> None:
    gitignore = _read(".gitignore")
    part2_summary = _read("paper_experiments/part2_results_for_paper.md")

    assert "paper_experiments/**" in gitignore
    assert "!paper_experiments/part2_results_for_paper.md" in gitignore
    assert "!paper_experiments/part2_2b_inclusion/README.md" in gitignore
    assert "paper_experiments/docs/" not in gitignore

    preferred_roots = {
        "paper_experiments/part2_1a_congestion/results/live_codex_high_budget_v2",
        "paper_experiments/part2_1b_adversarial/results/live_codex_resolved_timeout_latest",
        "paper_experiments/part2_2a_mev_12s/results/live_codex_high_budget_objective_fixed",
        "paper_experiments/part2_2b_inclusion/results/live_codex_high_budget",
    }
    for root in preferred_roots:
        assert root in part2_summary

    readme_paths = [
        "paper_experiments/part1_calibration/README.md",
        "paper_experiments/part2_1a_congestion/README.md",
        "paper_experiments/part2_1b_adversarial/README.md",
        "paper_experiments/part2_2a_mev_12s/README.md",
        "paper_experiments/part2_2b_inclusion/README.md",
    ]
    for relative in readme_paths:
        readme = _read(relative)
        assert "paper-facing evidence bundle" in readme
        assert "intentionally" in readme and "excluded" in readme


def test_pyproject_registers_asset_exec_marker() -> None:
    pyproject = tomllib.loads(
        (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    markers = pyproject["tool"]["pytest"]["ini_options"]["markers"]

    assert any(str(item).startswith("asset_exec:") for item in markers)


def test_pyproject_declares_part1_experiment_runtime_dependencies() -> None:
    pyproject = tomllib.loads(
        (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    optional_deps = pyproject["project"]["optional-dependencies"]

    def package_names(extra: str) -> set[str]:
        return {
            re.split(r"[<>=!~;\\[]", str(item).lower(), maxsplit=1)[0]
            for item in optional_deps[extra]
        }

    for extra in ("dev", "paper-experiments"):
        names = package_names(extra)
        assert "matplotlib" in names
        assert "openpyxl" in names
        assert "scikit-learn" in names


def test_contributing_documents_pre_commit_setup() -> None:
    contributing = (PROJECT_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")

    assert "pre-commit install" in contributing
    assert "pre-commit run --all-files" in contributing


def test_architecture_audit_records_post_phase5_methodology_graduation() -> None:
    audit = (
        PROJECT_ROOT / "docs" / "maintenance" / "architecture_audit_archive.md"
    ).read_text(encoding="utf-8")

    assert "## Post-Phase-5 implementation note" in audit
    assert "`three-axis=always`" in audit
    assert "`committee-mode=advisory`" in audit
    assert "archive-aware `top_k` utility selection" in audit


def test_phase5_completion_log_records_graduated_defaults_and_bounded_defers() -> None:
    log = (
        PROJECT_ROOT / "docs" / "maintenance" / "phase_5_completion_log.md"
    ).read_text(encoding="utf-8")

    assert "archive-aware utility-based `top_k`" in log
    assert "`--three-axis=always`" in log
    assert "`--committee-mode=advisory`" in log
    assert "owner-gated public license completion" in log
    assert "full B7 legacy-lane deletion" in log


def test_architecture_doc_reflects_phase5_default_graduation() -> None:
    architecture = (PROJECT_ROOT / "architecture.md").read_text(encoding="utf-8")

    assert "default no-flag behavior stays `off`" not in architecture
    assert "default-off for back-compat (`--three-axis=off`)" not in architecture
    assert (
        "Archive / exemplar / frontier-aware selection are opt-in and bounded"
        not in architecture
    )
    assert "still not the default no-flag path" not in architecture
    assert "graduated default-on three-axis rollout" in architecture


def test_default_ci_includes_live_codex_contract_job() -> None:
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "repo-hygiene.yml").read_text(
        encoding="utf-8"
    )

    assert "verify-py311-live-codex-contract" in workflow
    assert "CODEX_API_KEY" in workflow
    assert "DT_ENGINE_RUN_APP_SERVER_LIVE_TESTS" in workflow
    assert "tests/test_app_server_live.py" in workflow


def test_phase1_lint_manifest_references_existing_paths() -> None:
    manifest = PROJECT_ROOT / ".github" / "phase1-lint-files.txt"
    missing = [
        relative
        for relative in manifest.read_text(encoding="utf-8").splitlines()
        if relative.strip() and not (PROJECT_ROOT / relative).is_file()
    ]

    assert missing == []


def test_repo_hygiene_workflow_references_existing_test_files() -> None:
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "repo-hygiene.yml").read_text(
        encoding="utf-8"
    )
    test_refs = sorted(set(re.findall(r"tests/[A-Za-z0-9_./-]+\.py", workflow)))

    missing = [
        relative_path
        for relative_path in test_refs
        if not (PROJECT_ROOT / relative_path).is_file()
    ]

    assert missing == []


def test_repo_hygiene_runs_prompt_schema_snapshot_tests() -> None:
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "repo-hygiene.yml").read_text(
        encoding="utf-8"
    )

    assert "tests/test_prompts.py" in workflow
    assert "tests/test_prompt_schema_snapshots.py" in workflow


def test_app_server_live_suite_covers_full_builder_flow() -> None:
    live_tests = (PROJECT_ROOT / "tests" / "test_app_server_live.py").read_text(
        encoding="utf-8"
    )

    assert "test_live_codex_app_server_builder_flow_is_gated" in live_tests
    assert "run_build(" in live_tests


def test_repo_hygiene_coverage_data_file_avoids_package_build_tree() -> None:
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "repo-hygiene.yml").read_text(
        encoding="utf-8"
    )

    assert "--data-file=.coverage.py311-default" in workflow
    assert "--data-file=build/coverage/.coverage.py311-default" not in workflow
