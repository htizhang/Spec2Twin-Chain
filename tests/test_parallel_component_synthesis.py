from __future__ import annotations

from dataclasses import replace
import json
import threading

import dt_builder_backend.packages.components as components_module
from dt_builder_backend.interfaces import WorkerResponse
from dt_builder_backend.runtime.custom_components.contracts import (
    ComponentValidationOutcome,
    ComponentValidationReport,
)

from tests.conftest import make_minimal_skeleton_package


_COMPONENT_NAMES = ("overlay_a", "overlay_b")


def _build_design_brief():
    package = make_minimal_skeleton_package()
    design_brief = replace(
        package.design_brief,
        component_intents=tuple(
            {
                "name": component_name,
                "intent": f"Track {component_name} telemetry",
                "mode": "overlay",
                "insert_after": "execution",
            }
            for component_name in _COMPONENT_NAMES
        ),
        metadata={},
    )
    return package, design_brief


def _fake_validate_component_handler_code(**kwargs):
    verdict = kwargs.get("verifier_verdict", {}) or {}
    if hasattr(verdict, "verdict"):
        verdict_value = str(verdict.verdict)
    else:
        verdict_value = str(dict(verdict).get("verdict", "PASS"))
    valid = verdict_value == "PASS"
    component_name = str(kwargs["component_name"])
    runtime_prefix = str(kwargs["runtime_prefix"])
    return ComponentValidationOutcome(
        report=ComponentValidationReport(
            component_name=component_name,
            runtime_prefix=runtime_prefix,
            valid=valid,
            errors=[] if valid else [f"verifier_verdict_not_pass:{verdict_value}"],
        ),
        handler=(
            (lambda state, *, rng=None, profile=None, **kwargs: state)
            if valid
            else None
        ),
    )


def _artifact_bodies(artifacts) -> list[dict[str, object]]:
    return [artifact.body_dict() for artifact in artifacts]


class _DeterministicWorkerClient:
    def __init__(
        self,
        *,
        component_names: tuple[str, ...],
        require_parallel_generate: bool = False,
        require_all_generates_before_verify: bool = False,
    ) -> None:
        self.component_names = component_names
        self.require_all_generates_before_verify = require_all_generates_before_verify
        self._lock = threading.Lock()
        self._generate_barrier = (
            threading.Barrier(len(component_names), timeout=1.0)
            if require_parallel_generate and len(component_names) > 1
            else None
        )
        self.generate_order: list[str] = []
        self.verify_order: list[str] = []
        self.completed_generates = 0
        self.active_generates = 0
        self.max_active_generates = 0
        self.active_verifies = 0

    def invoke(self, request):
        component_name = str(request.metadata.get("component_name", "")).strip()
        if "generate" in request.task_id:
            with self._lock:
                self.generate_order.append(component_name)
                self.active_generates += 1
                self.max_active_generates = max(
                    self.max_active_generates, self.active_generates
                )
            try:
                if self._generate_barrier is not None:
                    self._generate_barrier.wait()
                return WorkerResponse(
                    worker=request.worker,
                    text=json.dumps(
                        {
                            "description": f"{component_name} overlay",
                            "source_code": (
                                "def run(state, *, rng=None, profile=None, **kwargs):\n"
                                f"    state.runtime['{component_name}_signal'] = 1.0\n"
                                "    return state\n"
                            ),
                        }
                    ),
                    success=True,
                    session_id=f"writer-session-{component_name}",
                )
            finally:
                with self._lock:
                    self.active_generates -= 1
                    self.completed_generates += 1
        if "verify" in request.task_id:
            with self._lock:
                if (
                    self.require_all_generates_before_verify
                    and self.completed_generates != len(self.component_names)
                ):
                    raise AssertionError(
                        "verifier_started_before_authoring_fanout_completed"
                    )
                self.active_verifies += 1
                if self.active_verifies != 1:
                    raise AssertionError("verifier_invoked_concurrently")
                self.verify_order.append(component_name)
            try:
                return WorkerResponse(
                    worker=request.worker,
                    text=json.dumps(
                        {
                            "verdict": "PASS",
                            "confidence": 0.9,
                            "required_fixes": [],
                            "strengths": [f"verified:{component_name}"],
                            "metadata": {},
                        }
                    ),
                    success=True,
                    session_id=f"verifier-session-{component_name}",
                )
            finally:
                with self._lock:
                    self.active_verifies -= 1
        raise AssertionError(f"unexpected task id: {request.task_id}")


def test_synthesize_custom_components_explicit_max_workers_one_matches_default(
    monkeypatch,
) -> None:
    package, design_brief = _build_design_brief()
    monkeypatch.setattr(
        components_module,
        "validate_component_handler_code",
        _fake_validate_component_handler_code,
    )

    default_client = _DeterministicWorkerClient(component_names=_COMPONENT_NAMES)
    explicit_client = _DeterministicWorkerClient(component_names=_COMPONENT_NAMES)

    default_artifacts = components_module.synthesize_custom_components(
        design_brief=design_brief,
        worker_client=default_client,
        worker_name="codex",
        bundle_paths=(),
        runtime_capability_contract=package.runtime_capability_contract,
    )
    explicit_artifacts = components_module.synthesize_custom_components(
        design_brief=design_brief,
        worker_client=explicit_client,
        worker_name="codex",
        bundle_paths=(),
        runtime_capability_contract=package.runtime_capability_contract,
        max_workers=1,
    )

    assert _artifact_bodies(explicit_artifacts) == _artifact_bodies(default_artifacts)
    assert default_client.verify_order == list(_COMPONENT_NAMES)
    assert explicit_client.verify_order == list(_COMPONENT_NAMES)


def test_synthesize_custom_components_parallel_authoring_matches_serial_parity(
    monkeypatch,
) -> None:
    package, design_brief = _build_design_brief()
    monkeypatch.setattr(
        components_module,
        "validate_component_handler_code",
        _fake_validate_component_handler_code,
    )

    serial_client = _DeterministicWorkerClient(component_names=_COMPONENT_NAMES)
    serial_artifacts = components_module.synthesize_custom_components(
        design_brief=design_brief,
        worker_client=serial_client,
        worker_name="codex",
        bundle_paths=(),
        runtime_capability_contract=package.runtime_capability_contract,
        max_workers=1,
    )

    parallel_client = _DeterministicWorkerClient(
        component_names=_COMPONENT_NAMES,
        require_parallel_generate=True,
        require_all_generates_before_verify=True,
    )
    parallel_artifacts = components_module.synthesize_custom_components(
        design_brief=design_brief,
        worker_client=parallel_client,
        worker_name="codex",
        bundle_paths=(),
        runtime_capability_contract=package.runtime_capability_contract,
        max_workers=2,
    )

    assert _artifact_bodies(parallel_artifacts) == _artifact_bodies(serial_artifacts)
    assert parallel_client.verify_order == list(_COMPONENT_NAMES)
    assert parallel_client.max_active_generates == 2
