from __future__ import annotations

import dataclasses
import itertools
import json
import shutil
from pathlib import Path

import pytest

from spec2twin.spec import NumericRange
from spec2twin.tasks.congestion import (
    evaluate_congestion,
    generate_fixtures,
    load_congestion_scenarios,
)
from spec2twin.twin import load_calibrated_twin

ROOT = Path(__file__).parents[1]
EXPERIMENT = ROOT / "experiments" / "part2_1a_congestion"
TWIN = load_calibrated_twin(
    ROOT / "experiments" / "part1_calibration" / "results" / "calibrated_twin.json"
)
NAMES = json.loads((EXPERIMENT / "config.json").read_text(encoding="utf-8"))["task"][
    "scenarios"
]
HAND_THETA = {
    "congestion_traffic_rate_multiplier": 1.0,
    "congestion_queue_threshold": 5_000.0,
    "congestion_backpressure_coeff": 1.0,
    "congestion_elasticity_exponent": 1.0,
    "congestion_latency_sensitivity": 0.1,
}


def _experiment_copy(directory: Path) -> Path:
    (directory / "fixtures").mkdir(parents=True)
    shutil.copy(EXPERIMENT / "config.json", directory / "config.json")
    return directory


def test_committed_fixtures_regenerate_byte_for_byte(tmp_path: Path) -> None:
    for run in ("first", "second"):
        experiment = _experiment_copy(tmp_path / run)
        generate_fixtures(TWIN, experiment)
        for name in NAMES:
            assert (experiment / name).read_bytes() == (EXPERIMENT / name).read_bytes()


def test_loader_ignores_description_and_provenance(tmp_path: Path) -> None:
    for name in NAMES:
        payload = json.loads((EXPERIMENT / name).read_text(encoding="utf-8"))
        assert payload["provenance"]["identifies"] == [
            "congestion_traffic_rate_multiplier"
        ]
        del payload["description"], payload["provenance"]
        stripped = tmp_path / Path(name).name
        stripped.write_text(json.dumps(payload), encoding="utf-8")

        assert load_congestion_scenarios((stripped,)) == load_congestion_scenarios(
            (EXPERIMENT / name,)
        )


def test_twin_fixtures_fit_exactly_at_traffic_multiplier_one() -> None:
    scenarios = load_congestion_scenarios(tuple(EXPERIMENT / name for name in NAMES))
    for threshold, coeff, exponent, sensitivity in itertools.product(
        (100.0, 5_000.0), (0.0, 1.0), (0.5, 3.0), (0.1, 5.0)
    ):
        corner = evaluate_congestion(
            scenarios,
            {
                **HAND_THETA,
                "congestion_queue_threshold": threshold,
                "congestion_backpressure_coeff": coeff,
                "congestion_elasticity_exponent": exponent,
                "congestion_latency_sensitivity": sensitivity,
            },
        )
        assert corner.objectives["J_fit"] == 0.0
        assert corner.violations == ()

    result = evaluate_congestion(scenarios, HAND_THETA)

    assert result.objectives["J_fit"] == 0.0
    assert result.guardrails_satisfied
    assert result.runtime_metrics["congestion_diverged"] is False
    assert result.runtime_metrics["congestion_eviction_rate"] == 0.0
    # Breakdown is the demand of the first block in which the twin leaves
    # transactions pending; the blocks before it are pre-stress with zero queue.
    first_pending = [
        next(
            tick
            for tick, point in enumerate(scenario.reference_curve)
            if point["queue_depth_txs"] > 0.0
        )
        for scenario in scenarios
    ]
    assert first_pending == [2, 2, 1]
    assert [row["breakdown_threshold_tps"] for row in result.scenario_thresholds] == [
        round(float(scenario.load_profile[tick]["demand_tps"]), 6)
        for scenario, tick in zip(scenarios, first_pending, strict=True)
    ]
    for multiplier in (0.999, 1.001):
        shifted = evaluate_congestion(
            scenarios,
            {**HAND_THETA, "congestion_traffic_rate_multiplier": multiplier},
        )
        assert shifted.objectives["J_fit"] > 5e-5


def test_generator_refuses_a_twin_that_leaves_block_room_unused(
    tmp_path: Path,
) -> None:
    twin = dataclasses.replace(
        TWIN,
        bounds={**TWIN.bounds, "execution_tx_multiplier": NumericRange(0.75, 1.35)},
        theta={**TWIN.theta, "execution_tx_multiplier": 0.9},
    )
    experiment = _experiment_copy(tmp_path)

    with pytest.raises(ValueError, match=r"peak_load_tps_spike: at blocks \[0, 1\]"):
        generate_fixtures(twin, experiment)
    assert not any((experiment / "fixtures").iterdir())
