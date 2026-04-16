from __future__ import annotations

from pathlib import Path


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
