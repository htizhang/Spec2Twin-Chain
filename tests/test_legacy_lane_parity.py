from __future__ import annotations

import warnings
from pathlib import Path
from types import SimpleNamespace

import pytest

from dt_builder_backend.contracts.input_bundle import InputBundle
from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.packages import compile_skeleton_package
from dt_builder_backend.packages.compiler import (
    authored_package_from_skeleton_contract,
    authored_package_from_skeleton_payload,
    authored_package_from_stage1,
)
from dt_builder_backend.packages.pipeline import (
    run_stage1_package_pipeline,
    run_structured_stage1_pipeline,
)
from tests.conftest import make_minimal_skeleton_package


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _bundle(tmp_path: Path) -> InputBundle:
    return InputBundle(
        blocksim_spec_path=_write(tmp_path / "inputs" / "blocksim_spec.json", "{}"),
        inputs_config_path=_write(
            tmp_path / "inputs" / "inputs_config.py", "MODEL = 1\n"
        ),
        trace_path=_write(tmp_path / "inputs" / "trace.jsonl", "{}\n"),
        requirements_path=_write(tmp_path / "inputs" / "requirements.json", "{}"),
        baseline_kpis_path=_write(tmp_path / "inputs" / "baseline_kpis.json", "{}"),
        duration=1,
        skip_calibration=False,
        use_llm=False,
    )


def _fake_stage1(package_payload: dict[str, object]) -> SimpleNamespace:
    skeleton = SkeletonContract.from_dict(package_payload)
    return SimpleNamespace(
        skeleton_contract=skeleton,
        execution_context={},
        baseline_kpis={},
        requirements={},
        duration_ticks=1,
        calibration_overrides={},
        calibration_summary={},
        skeleton_authoring_contract={"default_execution_schema": "btc_block_v1"},
        skeleton_resolution_report={"effective_parameter_surface": []},
    )


def test_legacy_authoring_helpers_warn_and_preserve_compatibility_metadata(
    tmp_path: Path,
) -> None:
    package = make_minimal_skeleton_package()
    bundle = _bundle(tmp_path)
    stage1 = _fake_stage1(package.skeleton_contract)

    with pytest.deprecated_call(match="legacy_structured_stage1_authoring_deprecated"):
        structured_package = authored_package_from_stage1(
            stage1=stage1,
            input_bundle=bundle,
            manifest_path="manifest.json",
        )
    assert structured_package.metadata["compatibility_lane"] is True
    structured_envelope = structured_package.request_envelope
    assert structured_envelope is not None
    assert structured_envelope.metadata["compatibility_lane"] is True

    with pytest.deprecated_call(match="legacy_optimize_skeleton_authoring_deprecated"):
        optimize_package = authored_package_from_skeleton_payload(
            skeleton_payload=package.skeleton_contract
        )
    assert optimize_package.metadata["compatibility_lane"] is True
    optimize_envelope = optimize_package.request_envelope
    assert optimize_envelope is not None
    assert optimize_envelope.metadata["compatibility_lane"] is True


def test_stage1_package_facade_matches_structured_pipeline_without_warning(
    tmp_path: Path,
) -> None:
    bundle = _bundle(tmp_path)
    authored_package = make_minimal_skeleton_package(lineage_id="legacy-parity")
    compiled_artifacts = compile_skeleton_package(authored_package)
    fake_stage1 = SimpleNamespace(marker="structured-stage1")

    def stage1_runner(bundle, worker_client=None):
        return fake_stage1

    def package_author(*, stage1, input_bundle, manifest_path):
        assert stage1 is fake_stage1
        assert input_bundle is bundle
        assert manifest_path == "manifest.json"
        return authored_package

    def compiler(package):
        assert package is authored_package
        return compiled_artifacts

    with pytest.deprecated_call(match="legacy_structured_stage1_pipeline_deprecated"):
        legacy = run_structured_stage1_pipeline(
            bundle=bundle,
            manifest_path="manifest.json",
            stage1_runner=stage1_runner,
            package_author=package_author,
            compiler=compiler,
        )

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        facade = run_stage1_package_pipeline(
            bundle=bundle,
            manifest_path="manifest.json",
            stage1_runner=stage1_runner,
            package_author=package_author,
            compiler=compiler,
        )

    assert caught == []
    assert facade == legacy


def test_request_native_skeleton_rehydration_avoids_compatibility_lane() -> None:
    package = make_minimal_skeleton_package(lineage_id="request-native-rehydrate")

    rehydrated = authored_package_from_skeleton_contract(
        skeleton_contract=package.skeleton_contract,
        baseline_kpis={"blocksim_fit_error": 0.1},
        requirements={"execution_profile": "deterministic_opt"},
    )

    assert rehydrated.metadata.get("compatibility_lane", False) is False
    assert rehydrated.metadata["request_native"] is True
    request_envelope = rehydrated.request_envelope
    assert request_envelope is not None
    assert request_envelope.metadata["request_native"] is True
    assert (
        request_envelope.metadata["rehydrated_from_skeleton_contract"]
        is True
    )

    compiled = compile_skeleton_package(rehydrated)
    assert compiled.compiled_package.runtime_requirements["request_native"] is True


def test_legacy_lane_inventory_tracks_current_phase1_surfaces() -> None:
    inventory = (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "maintenance"
        / "legacy_lane_inventory.md"
    ).read_text(encoding="utf-8")

    surfaces = (
        (
            "src/dt_builder_backend/packages/pipeline.py",
            "def run_request_native_stage1_pipeline(",
            1,
        ),
        (
            "src/dt_builder_backend/packages/pipeline.py",
            "def run_stage1_package_pipeline(",
            1,
        ),
        (
            "src/dt_builder_backend/packages/pipeline.py",
            "def run_structured_stage1_pipeline(",
            1,
        ),
        (
            "paper_experiments/scripts/run_part1_calibration.py",
            "stage1_runner=run_stage1_package_pipeline,",
            1,
        ),
        (
            "src/dt_builder_backend/packages/compiler.py",
            "def authored_package_from_skeleton_contract(",
            1,
        ),
        (
            "src/dt_builder_backend/packages/compiler.py",
            "def authored_package_from_stage1(",
            1,
        ),
        (
            "src/dt_builder_backend/packages/compiler.py",
            "def authored_package_from_skeleton_payload(",
            1,
        ),
        (
            "src/dt_builder_backend/packages/compiler.py",
            'compatibility_lane = bool(package.metadata.get("compatibility_lane", False))',
            1,
        ),
        (
            "src/dt_builder_backend/packages/evaluation.py",
            "elif compatibility_lane:",
            1,
        ),
        (
            "src/dt_builder_backend/packages/evaluation.py",
            "elif compatibility_lane:",
            2,
        ),
        (
            "src/dt_builder_backend/packages/evaluation.py",
            "if not compatibility_lane:",
            1,
        ),
        (
            "src/dt_builder_backend/packages/scoring.py",
            'compatibility_lane = bool(package_meta.get("compatibility_lane", False))',
            1,
        ),
        ("src/dt_builder_backend/packages/scoring.py", "if not compatibility_lane:", 1),
        (
            "src/dt_builder_backend/packages/redesign.py",
            'compatibility_lane=bool(package.metadata.get("compatibility_lane", False))',
            1,
        ),
        (
            "src/dt_builder_backend/packages/redesign.py",
            'compatibility_lane=bool(package.metadata.get("compatibility_lane", False))',
            2,
        ),
        (
            "src/dt_builder_backend/packages/authoring_contracts.py",
            "if compatibility_lane:",
            1,
        ),
        (
            "src/dt_builder_backend/packages/authoring_contracts.py",
            "if compatibility_lane:",
            7,
        ),
        (
            "src/dt_builder_backend/packages/authoring_contracts.py",
            "if compatibility_lane:",
            8,
        ),
        (
            "src/dt_builder_backend/packages/components.py",
            'compatibility_lane = bool(design_brief.metadata.get("compatibility_lane", False))',
            1,
        ),
        ("src/dt_builder_research/pipeline_compile.py", "compatibility_lane=False,", 1),
    )

    for relative_path, pattern, occurrence in surfaces:
        source = Path(relative_path).read_text(encoding="utf-8").splitlines()
        matched_lines = [
            index for index, line in enumerate(source, start=1) if pattern in line
        ]
        line_number = matched_lines[occurrence - 1]
        assert f"{relative_path}:{line_number}" in inventory

    part1_source = Path("paper_experiments/scripts/run_part1_calibration.py").read_text(
        encoding="utf-8"
    )
    assert "run_structured_stage1_pipeline(" not in part1_source


def test_no_direct_structured_stage1_callers_outside_facade() -> None:
    allowed = {
        (
            "src/dt_builder_backend/packages/pipeline.py",
            "def run_structured_stage1_pipeline(",
        ),
        (
            "src/dt_builder_backend/packages/pipeline.py",
            "return run_structured_stage1_pipeline(",
        ),
    }
    matches: list[tuple[str, str]] = []
    for root in ("src", "paper_experiments/scripts"):
        for path in (PROJECT_ROOT / root).rglob("*.py"):
            relative_path = path.relative_to(PROJECT_ROOT).as_posix()
            if "__pycache__" in path.parts:
                continue
            for line in path.read_text(encoding="utf-8").splitlines():
                if "run_structured_stage1_pipeline(" in line:
                    matches.append((relative_path, line.strip()))

    unexpected = sorted(match for match in matches if match not in allowed)
    assert unexpected == []


def test_compatibility_lane_source_matches_are_classified_in_inventory() -> None:
    inventory = (
        PROJECT_ROOT / "docs" / "maintenance" / "legacy_lane_inventory.md"
    ).read_text(encoding="utf-8")

    missing: list[str] = []
    for root in (
        PROJECT_ROOT / "src" / "dt_builder_backend",
        PROJECT_ROOT / "src" / "dt_builder_research",
    ):
        for path in root.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            relative_path = path.relative_to(PROJECT_ROOT).as_posix()
            for line_number, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(),
                start=1,
            ):
                if "compatibility_lane" not in line:
                    continue
                anchor = f"{relative_path}:{line_number}"
                if anchor not in inventory:
                    missing.append(anchor)

    assert missing == []


def test_compatibility_scope_closure_ids_are_current() -> None:
    inventory = (
        PROJECT_ROOT / "docs" / "maintenance" / "legacy_lane_inventory.md"
    ).read_text(encoding="utf-8")

    for index in range(1, 14):
        cl_id = f"CL-{index:02d}"
        assert inventory.count(f"| {cl_id} |") == 1
