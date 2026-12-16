from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from spec2twin.spec import FAMILIES, PARAMETERS, NumericRange
from spec2twin.tasks.adversarial import (
    PARAMETER_LIMITS as ADVERSARIAL_LIMITS,
)
from spec2twin.tasks.adversarial import AdversarialTask, load_adversarial_scenarios
from spec2twin.tasks.calibration import CalibrationTask
from spec2twin.tasks.congestion import (
    PARAMETER_LIMITS as CONGESTION_LIMITS,
)
from spec2twin.tasks.congestion import CongestionTask, load_congestion_scenarios
from spec2twin.tasks.inclusion import PARAMETER_LIMITS as INCLUSION_LIMITS
from spec2twin.tasks.inclusion import InclusionTask, load_inclusion_scenarios
from spec2twin.tasks.interface import BoundedTask
from spec2twin.tasks.mev import PARAMETER_LIMITS as MEV_LIMITS
from spec2twin.tasks.mev import MevTask, load_mev_scenarios

ROOT = Path(__file__).parents[1]


def _scenarios(part: str) -> tuple[Path, ...]:
    root = ROOT / "experiments" / part
    config = json.loads((root / "config.json").read_text(encoding="utf-8"))
    return tuple(root / name for name in config["task"]["scenarios"])


def _midpoint(bounds: Mapping[str, tuple[float, float]]) -> dict[str, float]:
    return {name: (lower + upper) / 2.0 for name, (lower, upper) in bounds.items()}


@pytest.mark.parametrize(
    "task",
    (
        CongestionTask(
            load_congestion_scenarios(_scenarios("part2_1a_congestion")),
            CONGESTION_LIMITS,
        ),
        AdversarialTask(
            load_adversarial_scenarios(_scenarios("part2_1b_adversarial")),
            ADVERSARIAL_LIMITS,
        ),
        MevTask(
            load_mev_scenarios(_scenarios("part2_2a_mev")),
            MEV_LIMITS,
        ),
        InclusionTask(
            load_inclusion_scenarios(_scenarios("part2_2b_inclusion")),
            INCLUSION_LIMITS,
        ),
    ),
)
def test_downstream_task_adapters_expose_finite_space_and_explicit_objectives(
    task: BoundedTask,
) -> None:
    raw = task.finite_space()[0]
    architecture, violations = task.parse(raw)

    assert violations == ()
    assert architecture is not None
    theta = _midpoint(architecture.bounds)
    result = task.evaluate(architecture, theta)
    assert tuple(result.objectives) == task.objective_names
    assert result.diagnostics


def test_downstream_task_rejects_proposal_bounds_outside_experiment_range() -> None:
    task = CongestionTask(
        load_congestion_scenarios(_scenarios("part2_1a_congestion")),
        CONGESTION_LIMITS,
    )
    raw = task.finite_space()[0]
    raw["bounds"]["congestion_queue_threshold"] = [99.0, 5_000.0]

    architecture, violations = task.parse(raw)

    assert architecture is None
    assert violations == (
        "bound congestion_queue_threshold is outside the experiment range",
    )


def test_calibration_rejects_family_that_cannot_produce_evidence_kpi() -> None:
    experiment_ranges = {
        name: NumericRange(
            definition.hard_limits.lower,
            definition.hard_limits.upper,
        )
        for name, definition in PARAMETERS.items()
    }
    task = CalibrationTask(
        {"uncle_rate": 0.1},
        experiment_ranges,
        horizon=2,
        seed=1,
    )
    bitcoin = next(
        candidate
        for candidate in task.finite_space()
        if candidate["family"] == "bitcoin"
    )
    evm_pow = next(
        candidate
        for candidate in task.finite_space()
        if candidate["family"] == "evm_pow"
    )

    invalid_architecture, invalid_violations = task.parse(bitcoin)
    valid_architecture, valid_violations = task.parse(evm_pow)

    assert invalid_architecture is None
    assert invalid_violations == ("unsupported_evidence_kpi:uncle_rate",)
    assert valid_architecture is not None
    assert valid_architecture.modules >= FAMILIES["evm_pow"].required_modules
    assert valid_violations == ()


def test_calibration_rejects_a_repeated_module() -> None:
    experiment_ranges = {
        name: NumericRange(
            definition.hard_limits.lower,
            definition.hard_limits.upper,
        )
        for name, definition in PARAMETERS.items()
    }
    task = CalibrationTask(
        {"tps": 1.0},
        experiment_ranges,
        horizon=2,
        seed=1,
    )
    candidate = task.finite_space()[0]
    candidate["modules"].append(candidate["modules"][0])

    architecture, violations = task.parse(candidate)

    assert architecture is None
    assert "modules must not contain duplicates" in violations


def test_candidate_schemas_avoid_keywords_that_strict_schema_providers_reject() -> None:
    # Some LLM providers reject uniqueItems and prefixItems in strict output schemas;
    # each task's parse() enforces those constraints instead.
    experiment_ranges = {
        name: NumericRange(definition.hard_limits.lower, definition.hard_limits.upper)
        for name, definition in PARAMETERS.items()
    }
    tasks = (
        CalibrationTask({"tps": 1.0}, experiment_ranges, horizon=2, seed=1),
        CongestionTask(
            load_congestion_scenarios(_scenarios("part2_1a_congestion")),
            CONGESTION_LIMITS,
        ),
        AdversarialTask(
            load_adversarial_scenarios(_scenarios("part2_1b_adversarial")),
            ADVERSARIAL_LIMITS,
        ),
        MevTask(load_mev_scenarios(_scenarios("part2_2a_mev")), MEV_LIMITS),
        InclusionTask(
            load_inclusion_scenarios(_scenarios("part2_2b_inclusion")),
            INCLUSION_LIMITS,
        ),
    )
    for task in tasks:
        text = json.dumps(task.candidate_schema)
        assert "uniqueItems" not in text, type(task).__name__
        assert "prefixItems" not in text, type(task).__name__


def test_calibration_space_description_carries_evidence_and_notes() -> None:
    experiment_ranges = {
        name: NumericRange(definition.hard_limits.lower, definition.hard_limits.upper)
        for name, definition in PARAMETERS.items()
    }
    task = CalibrationTask({"tps": 9.3}, experiment_ranges, horizon=33, seed=0)

    description = task.space_description

    assert description["evidence"] == {"horizon_blocks": 33, "kpis": {"tps": 9.3}}
    assert set(description["parameter_notes"]) == set(PARAMETERS)
    optional = {name for d in FAMILIES.values() for name in d.optional_modules}
    assert set(description["module_notes"]) >= optional & set(
        FAMILIES["evm_pow"].optional_modules
    )
