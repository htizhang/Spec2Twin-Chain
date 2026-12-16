from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Iterator
from pathlib import Path

import pytest

from spec2twin.spec import FAMILIES, PARAMETERS, Architecture, NumericRange
from spec2twin.twin import (
    BlockOverride,
    InvalidTheta,
    TraceRow,
    _percentile,
    block_capacity,
    run_twin,
    trace_twin,
)
from spec2twin.values import Number

MIGRATION_PATH = Path(__file__).parent / "data" / "twin_migration.json"
MODULE_BRANCH_CASES = {
    "oracles_and_agents": frozenset({"oracles", "agents"}),
    "agents_alone": frozenset({"agents"}),
    "mev_pbs_alone": frozenset({"mev_pbs"}),
    "all_runtime_modules": frozenset({"oracles", "agents", "mev_pbs"}),
}
# sha256 of the run_twin KPI vectors of _random_cases(2000), recorded with the
# twin before the per-block trace extension was added.
RANDOM_CASES_KPI_SHA256 = (
    "8568d1b876330153f0095a37c819e382831dc95650002b24d4df55ee0b76896a"
)
# A gas-bound twin without jitter, oracles or agents: each block includes all
# 138 arrivals (block_capacity(THETA) is 138), so the pool is empty after it.
THETA: dict[str, Number] = {
    "block_interval_sec": 14.825,
    "base_tx_per_tick": 138.09,
    "mempool_max_size": 2064,
    "block_gas_limit": 6055796,
    "gas_per_tx": 43721,
    "network_latency_ms": 1800.0,
    "block_size_bytes": 198229,
    "bytes_per_tx": 164,
    "execution_tx_multiplier": 1.0144,
    "execution_jitter": 0.0,
}
ARCHITECTURE = Architecture(
    "evm_pow",
    FAMILIES["evm_pow"].required_modules,
    {name: NumericRange(value, value) for name, value in THETA.items()},
)
BLOCK = 4  # the overridden block of a 10-block trace
POOL_FIELDS = frozenset(
    {
        "refused",
        "pending_before",
        "executed",
        "honest_executed",
        "pending_after",
        "gas_used",
    }
)
RANDOM_FIELDS = frozenset({"latency_ms", "uncles", "interval_sec", "timestamp_sec"})


def _random_cases(
    count: int,
) -> Iterator[tuple[Architecture, dict[str, Number], int, int]]:
    """Seeded cases over every family and module subset, using uniform draws only."""

    rng = random.Random(20261215)
    for _ in range(count):
        family = rng.choice(sorted(FAMILIES))
        definition = FAMILIES[family]
        modules = definition.required_modules | {
            module for module in definition.optional_modules if rng.random() < 0.5
        }
        theta: dict[str, Number] = {}
        for name, parameter in PARAMETERS.items():
            lower = float(parameter.hard_limits.lower)
            upper = float(parameter.hard_limits.upper)
            draw = rng.random()
            value = lower + (upper - lower) * draw * draw * draw  # mostly small values
            theta[name] = int(value) if parameter.kind == "integer" else value
        if rng.random() < 0.5:
            theta["execution_jitter"] = 0.0
        bounds = {name: NumericRange(value, value) for name, value in theta.items()}
        yield (
            Architecture(family, modules, bounds),
            theta,
            rng.randint(1, 60),
            rng.randrange(2**31),
        )


def _architecture(case: dict[str, object]) -> Architecture:
    theta = case["theta"]
    assert isinstance(theta, dict)
    return Architecture(
        family=str(case["family"]),
        modules=frozenset(case["modules"]),
        bounds={name: NumericRange(value, value) for name, value in theta.items()},
    )


def _kpis(
    architecture: Architecture,
    theta: dict[str, Number],
    rows: list[TraceRow],
) -> dict[str, object]:
    """The run_twin KPI vector, recomputed from trace rows."""

    horizon = len(rows)
    times = [row["timestamp_sec"] for row in rows]
    differences = [times[index + 1] - times[index] for index in range(horizon - 1)]
    tx_total = float(sum(row["executed"] for row in rows))
    span = max(1.0, float(horizon) * max(0.1, float(theta["block_interval_sec"])))
    kpis: dict[str, object] = {
        "blocks": horizon,
        "tx_total": tx_total,
        "tx_avg_per_block": tx_total / float(horizon),
        "tps": tx_total / span,
        "block_time_avg": (
            sum(differences) / float(len(differences)) if differences else None
        ),
        "block_time_p95": _percentile(differences, 0.95) if differences else None,
        "block_time_p99": _percentile(differences, 0.99) if differences else None,
        # Integer-valued gas, so the sum is exact in any order.
        "total_gas_used": sum(row["gas_used"] for row in rows),
    }
    if architecture.family == "evm_pow":
        uncles = float(sum(row["uncles"] for row in rows))
        kpis["uncle_count_total"] = uncles
        kpis["uncle_rate"] = uncles / float(horizon)
    return kpis


def _trace(overrides: dict[int, BlockOverride] | None = None) -> list[TraceRow]:
    return trace_twin(ARCHITECTURE, THETA, horizon=10, seed=0, overrides=overrides)


def _changes(base: list[TraceRow], other: list[TraceRow]) -> set[tuple[int, str]]:
    return {
        (int(row["block"]), name)
        for row, new in zip(base, other, strict=True)
        for name in row
        if row[name] != new[name]
    }


def test_run_twin_outputs_on_random_thetas_are_unchanged() -> None:
    outputs = [
        run_twin(architecture, theta, horizon=horizon, seed=seed)
        for architecture, theta, horizon, seed in _random_cases(2000)
    ]

    text = json.dumps(outputs, sort_keys=True)

    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == RANDOM_CASES_KPI_SHA256


@pytest.mark.parametrize("explicit_neutral", (False, True))
def test_trace_twin_reproduces_run_twin(explicit_neutral: bool) -> None:
    for architecture, theta, horizon, seed in _random_cases(400):
        overrides = (
            {block: BlockOverride() for block in range(horizon)}
            if explicit_neutral
            else None
        )

        rows = trace_twin(
            architecture, theta, horizon=horizon, seed=seed, overrides=overrides
        )

        kpis = run_twin(architecture, theta, horizon=horizon, seed=seed)
        assert _kpis(architecture, theta, rows) == kpis
        pending, time = 0, 0.0
        for block, row in enumerate(rows):
            time += row["interval_sec"]
            assert (row["block"], row["timestamp_sec"]) == (block, time)
            assert row["pending_before"] == pending + row["arrivals"] - row["refused"]
            assert row["pending_after"] == row["pending_before"] - row["executed"]
            assert row["executed"] <= min(
                row["service_capacity"], row["pending_before"]
            )
            assert row["service_capacity"] <= row["capacity"]
            assert row["honest_executed"] == row["executed"]
            assert row["offpool_executed"] == 0
            pending = row["pending_after"]


@pytest.mark.parametrize(
    ("override", "fields_at_block", "fields_later"),
    (
        (BlockOverride(demand_scale=2.0), POOL_FIELDS | {"arrivals"}, POOL_FIELDS),
        (
            BlockOverride(gas_per_tx_scale=1.5),
            POOL_FIELDS | {"capacity", "service_capacity"},
            POOL_FIELDS,
        ),
        (
            BlockOverride(gas_limit_scale=0.5),
            POOL_FIELDS | {"capacity", "service_capacity"},
            POOL_FIELDS,
        ),
        # A changed uncle probability can change the number of uncle draws.
        (BlockOverride(added_latency_ms=500.0), RANDOM_FIELDS, RANDOM_FIELDS),
        (
            BlockOverride(interval_scale=3.0),
            {"interval_sec", "timestamp_sec"},
            {"timestamp_sec"},
        ),
        (BlockOverride(adversarial_tx=50), POOL_FIELDS | {"arrivals"}, POOL_FIELDS),
        (BlockOverride(priority_tx=5), POOL_FIELDS | {"arrivals"}, POOL_FIELDS),
        (
            BlockOverride(priority_tx=5, priority_private=True),
            POOL_FIELDS | {"offpool_executed"},
            POOL_FIELDS,
        ),
        (BlockOverride(orphaned_blocks=2), {"uncles"}, frozenset()),
    ),
)
def test_each_override_changes_only_what_it_acts_on(
    override: BlockOverride,
    fields_at_block: frozenset[str],
    fields_later: frozenset[str],
) -> None:
    changes = _changes(_trace(), _trace({BLOCK: override}))

    assert {name for block, name in changes if block == BLOCK} <= fields_at_block
    assert {name for block, name in changes if block > BLOCK} <= fields_later
    assert all(block >= BLOCK for block, _ in changes)
    assert changes


def test_overrides_act_on_the_overridden_block() -> None:
    base = _trace()[BLOCK]

    def at(**values: object) -> TraceRow:
        return _trace({BLOCK: BlockOverride(**values)})[BLOCK]

    assert base["executed"] == base["capacity"] == block_capacity(THETA) == 138
    assert at(demand_scale=2.0)["arrivals"] == 2 * base["arrivals"]
    flood = at(demand_scale=20.0)
    assert (flood["pending_before"], flood["refused"]) == (2064, 20 * 138 - 2064)
    heavy = at(gas_per_tx_scale=1.5)
    assert heavy["capacity"] == block_capacity(THETA, gas_per_tx_scale=1.5) == 92
    assert heavy["gas_used"] == heavy["executed"] * (THETA["gas_per_tx"] * 1.5)
    tight = at(gas_limit_scale=0.5)
    assert tight["capacity"] == block_capacity(THETA, gas_limit_scale=0.5) == 69
    assert tight["gas_used"] == tight["executed"] * THETA["gas_per_tx"]
    slow = at(added_latency_ms=500.0)["latency_ms"]
    assert slow == pytest.approx(base["latency_ms"] + 500.0)
    late = at(interval_scale=3.0)["interval_sec"]
    assert late == pytest.approx(3.0 * base["interval_sec"])
    assert at(orphaned_blocks=2)["uncles"] == base["uncles"] + 2
    # Priority transactions displace pool transactions, which stay pending.
    # Public replacements are seen as arrivals; private bundles as off-pool.
    for private, arrivals, offpool in ((False, 143, 0), (True, 138, 5)):
        row = at(priority_tx=5, priority_private=private)
        assert (row["arrivals"], row["offpool_executed"]) == (arrivals, offpool)
        assert (row["executed"], row["honest_executed"]) == (138, 133)
        assert row["pending_after"] == base["pending_after"] + 5


def test_adversarial_arrivals_take_a_fee_blind_share_until_all_are_included() -> None:
    rows = _trace({BLOCK: BlockOverride(adversarial_tx=50)})

    adversarial = [row["executed"] - row["honest_executed"] for row in rows]

    assert rows[BLOCK]["arrivals"] == 138 + 50
    # 50 of the 188 pending transactions are adversarial: 37 of the 138 slots.
    assert adversarial[BLOCK] == round(138 * 50 / 188) == 37
    assert sum(adversarial) == 50


@pytest.mark.parametrize(
    ("values", "message"),
    (
        ({"demand_scale": -0.5}, "demand_scale must not be negative"),
        ({"added_latency_ms": float("nan")}, "added_latency_ms must be numeric"),
        ({"interval_scale": 0.0}, "interval_scale must be positive"),
        ({"gas_limit_scale": True}, "gas_limit_scale must be numeric"),
        ({"adversarial_tx": 2.0}, "adversarial_tx must be a non-negative integer"),
        ({"orphaned_blocks": -1}, "orphaned_blocks must be a non-negative integer"),
        ({"priority_private": 1}, "priority_private must be a boolean"),
    ),
)
def test_block_override_rejects_invalid_values(
    values: dict[str, object],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        BlockOverride(**values)


def test_trace_twin_rejects_overrides_outside_the_run() -> None:
    with pytest.raises(ValueError, match="override block 10 is outside 0..9"):
        _trace({10: BlockOverride()})
    with pytest.raises(ValueError, match="must be a BlockOverride"):
        _trace({0: {"demand_scale": 2.0}})


@pytest.mark.parametrize(
    "case",
    json.loads(MIGRATION_PATH.read_text(encoding="utf-8"))["cases"],
    ids=lambda case: case["name"],
)
def test_twin_matches_v0_1_0_migration_kpis(case: dict[str, object]) -> None:
    theta = case["theta"]
    assert isinstance(theta, dict)

    kpis = run_twin(
        _architecture(case),
        theta,
        horizon=case["horizon"],
        seed=case["seed"],
    )

    assert kpis == case["kpis"]


def test_migration_fixture_reaches_every_module_dependent_branch() -> None:
    cases = {
        case["name"]: case
        for case in json.loads(MIGRATION_PATH.read_text(encoding="utf-8"))["cases"]
    }

    for name, expected_modules in MODULE_BRANCH_CASES.items():
        case = cases[name]
        optional_modules = frozenset(case["modules"]) & frozenset(
            {"oracles", "agents", "mev_pbs"}
        )
        assert optional_modules == expected_modules
        assert case["theta"]["execution_jitter"] > 0.0


def test_twin_rejects_theta_outside_architecture_without_clipping() -> None:
    case = json.loads(MIGRATION_PATH.read_text(encoding="utf-8"))["cases"][0]
    theta = dict(case["theta"])
    theta["network_latency_ms"] = 0.5

    with pytest.raises(InvalidTheta) as error:
        run_twin(
            _architecture(case),
            theta,
            horizon=case["horizon"],
            seed=case["seed"],
        )

    assert [(item.code, item.path) for item in error.value.violations] == [
        ("value_outside_architecture_range", "theta.network_latency_ms")
    ]
    assert theta["network_latency_ms"] == 0.5


def test_twin_requires_every_theta_value_and_valid_run_controls() -> None:
    case = json.loads(MIGRATION_PATH.read_text(encoding="utf-8"))["cases"][0]
    theta = dict(case["theta"])
    theta.pop("gas_per_tx")

    with pytest.raises(InvalidTheta, match="missing_value:theta.gas_per_tx"):
        run_twin(_architecture(case), theta, horizon=33, seed=7)
    with pytest.raises(ValueError, match="horizon must be a positive integer"):
        run_twin(_architecture(case), case["theta"], horizon=0, seed=7)
    with pytest.raises(ValueError, match="seed must be an integer"):
        run_twin(_architecture(case), case["theta"], horizon=33, seed=True)
