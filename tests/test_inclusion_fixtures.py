from __future__ import annotations

import hashlib
import json
import math
import shutil
import statistics
from pathlib import Path

import pytest

from spec2twin.cli import main
from spec2twin.tasks import inclusion
from spec2twin.tasks.inclusion import evaluate_inclusion, load_inclusion_scenarios
from spec2twin.twin import load_calibrated_twin

ROOT = Path(__file__).parents[1]
EXPERIMENT = ROOT / "experiments" / "part2_2b_inclusion"
TWIN = ROOT / "experiments" / "part1_calibration" / "results" / "calibrated_twin.json"


def _names() -> list[str]:
    config = json.loads((EXPERIMENT / "config.json").read_text(encoding="utf-8"))
    return config["task"]["scenarios"]


def _experiment_copy(root: Path) -> Path:
    experiment = root / "part2_2b_inclusion"
    (experiment / "fixtures").mkdir(parents=True)
    shutil.copy(EXPERIMENT / "config.json", experiment)
    (root / "part1_calibration" / "results").mkdir(parents=True)
    shutil.copy(TWIN, root / "part1_calibration" / "results")
    return experiment


def test_generate_rewrites_the_committed_fixtures_byte_for_byte(
    tmp_path: Path,
) -> None:
    experiment = _experiment_copy(tmp_path)

    for _ in range(2):
        assert main(["generate", str(experiment)]) == 0
        for name in _names():
            expected = (EXPERIMENT / name).read_bytes()
            assert (experiment / name).read_bytes() == expected, name


def test_fixtures_follow_the_twin_rows_and_the_loader_ignores_provenance(
    tmp_path: Path,
) -> None:
    twin = load_calibrated_twin(TWIN)
    spec = inclusion.FIXTURE_SPEC
    spec_sha256 = hashlib.sha256(
        json.dumps(spec, sort_keys=True).encode("utf-8")
    ).hexdigest()
    prices = statistics.NormalDist(
        inclusion.GAS_PRICE_LOG_MEAN, inclusion.GAS_PRICE_LOG_SD
    )

    for name in _names():
        payload = json.loads((EXPERIMENT / name).read_text(encoding="utf-8"))
        provenance = payload.pop("provenance")
        bare = tmp_path / Path(name).name
        bare.write_text(json.dumps(payload), encoding="utf-8")
        (scenario,) = load_inclusion_scenarios((EXPERIMENT / name,))
        assert load_inclusion_scenarios((bare,)) == (scenario,)

        assert provenance["fixture_spec_sha256"] == spec_sha256
        assert provenance["twin"] == {
            "family": twin.family,
            "modules": sorted(twin.modules),
            "theta": dict(twin.theta),
            "horizon": twin.horizon,
            "seed": twin.seed,
        }
        horizon = scenario.time_horizon_blocks
        blocks = provenance["twin_blocks"]
        assert blocks["first_block"] == spec["warmup_blocks"] - 1
        counts = list(zip(blocks["pending_before"], blocks["executed"], strict=True))
        assert len(counts) == horizon + 1
        for index, (pending, executed) in enumerate(counts[:-1]):
            clearing = math.exp(
                prices.inv_cdf((pending - executed + 1) / (pending + 1))
            )
            assert scenario.base_fee_gwei_trace[index] == round(clearing, 4)
        assert scenario.mempool_pressure_trace == tuple(
            round((pending - executed) / pending, 4) for pending, executed in counts[1:]
        )
        curve = [
            point.inclusion_probability for point in scenario.reference_inclusion_curve
        ]
        assert curve == sorted(curve)
        # One retry per block after the first: the bumps the evaluator credits.
        assert scenario.replacement_rule is not None
        assert scenario.replacement_rule.max_retries == horizon - 1


def test_naive_fails_conservative_passes_and_a_cheaper_policy_passes() -> None:
    scenarios = load_inclusion_scenarios(tuple(EXPERIMENT / name for name in _names()))
    results = [
        evaluate_inclusion(
            scenarios,
            "adaptive_urgency",
            {
                "inclusion_base_fee_multiplier": 1.0 + 0.05 * step,
                "inclusion_urgency_gain": gain,
                "inclusion_replacement_bump_pct": bump,
                "inclusion_target_horizon_blocks": 8.0,
            },
        )
        for step in range(21)
        for gain in (0.0, 1.0)
        for bump in (10.0, 30.0, 50.0)
    ]

    naive = results[0].baselines["naive_low_fee"]
    conservative = results[0].baselines["conservative_high_fee"]
    assert naive["target_horizon_satisfied_rate"] < 1.0
    assert conservative["target_horizon_satisfied_rate"] == 1.0
    assert conservative["replacement_invalid_count_total"] == 0
    # Guardrails: every target met, no invalid replacement, fee below conservative.
    assert any(result.guardrails_satisfied for result in results)


def test_generate_rejects_a_twin_block_without_inclusions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    experiment = _experiment_copy(tmp_path)
    monkeypatch.setitem(inclusion.FIXTURE_SPEC["scenarios"][0], "utilization", [0.0])

    with pytest.raises(ValueError, match="includes no transaction"):
        main(["generate", str(experiment)])
