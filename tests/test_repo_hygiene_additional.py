from __future__ import annotations

from pathlib import Path
import tomllib


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_custom_runtime_docs_describe_guardrail_not_hardened_sandbox() -> None:
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    design = (PROJECT_ROOT / "DESIGN.md").read_text(encoding="utf-8")
    validator = (
        PROJECT_ROOT
        / "src"
        / "dt_builder_backend"
        / "runtime"
        / "custom_components"
        / "validator.py"
    ).read_text(encoding="utf-8")

    combined = readme + "\n" + design + "\n" + validator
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


def test_pyproject_registers_asset_exec_marker() -> None:
    pyproject = tomllib.loads(
        (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    markers = pyproject["tool"]["pytest"]["ini_options"]["markers"]

    assert any(str(item).startswith("asset_exec:") for item in markers)


def test_contributing_documents_pre_commit_setup() -> None:
    contributing = (PROJECT_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")

    assert "pre-commit install" in contributing
    assert "pre-commit run --all-files" in contributing


def test_architecture_audit_records_post_phase5_methodology_graduation() -> None:
    audit = (PROJECT_ROOT / "architecture_audit.md").read_text(encoding="utf-8")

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
