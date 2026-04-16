from __future__ import annotations

import pytest

from dt_builder_research.pipeline_skeleton import _sanitize_expression


_ALLOWED_METRICS = frozenset({"block_time_avg", "blocksim_fit_error", "tps"})


@pytest.mark.parametrize(
    ("expression", "known_symbols", "allow_targets", "expected"),
    [
        ("tps", frozenset(), False, "dt_kpis.tps"),
        ("sim.block_time_avg", frozenset(), False, "dt_kpis.block_time_avg"),
        ("target.block_time_avg", frozenset(), True, "targets.block_time_avg"),
        ("baseline.block_time_avg", frozenset(), True, "targets.block_time_avg"),
        (
            "abs(tps - target.block_time_avg)",
            frozenset(),
            True,
            "abs(dt_kpis.tps - targets.block_time_avg)",
        ),
        (
            "clamp(sim.block_time_avg, 1, 10)",
            frozenset(),
            False,
            "clamp(dt_kpis.block_time_avg, 1, 10)",
        ),
        (
            "round(derived.latency_score / max(tps, 1), 2)",
            frozenset({"latency_score"}),
            False,
            "round(derived.latency_score / max(dt_kpis.tps, 1), 2)",
        ),
        (
            "sum(tps, dt_kpis.block_time_avg)",
            frozenset(),
            False,
            "sum(dt_kpis.tps, dt_kpis.block_time_avg)",
        ),
        (
            "objectives.fit_error <= min(target.block_time_avg, 12)",
            frozenset({"fit_error"}),
            True,
            "objectives.fit_error <= min(targets.block_time_avg, 12)",
        ),
    ],
)
def test_sanitize_expression_known_good_dsl_corpus(
    expression: str,
    known_symbols: frozenset[str],
    allow_targets: bool,
    expected: str,
) -> None:
    assert (
        _sanitize_expression(
            expression,
            allowed_metrics=_ALLOWED_METRICS,
            known_symbols=known_symbols,
            allow_targets=allow_targets,
        )
        == expected
    )


@pytest.mark.parametrize(
    "expression",
    [
        "raw.blocksim_fit_error",
        "__import__('os')",
        "dt_kpis.tps.real",
        "dt_kpis['tps']",
        "(lambda x: x)(1)",
        "[item for item in [1, 2, 3]]",
        "(tps := 1)",
        'f"{tps}"',
        "foo.bar",
        "sum(*[tps, 1])",
        "'hello'",
    ],
)
def test_sanitize_expression_rejects_unsupported_or_adversarial_constructs(
    expression: str,
) -> None:
    assert (
        _sanitize_expression(
            expression,
            allowed_metrics=_ALLOWED_METRICS,
            known_symbols=frozenset({"fit_error", "latency_score"}),
            allow_targets=True,
        )
        is None
    )


def test_sanitize_expression_rejects_unknown_derived_and_objective_symbols() -> None:
    assert (
        _sanitize_expression(
            "derived.unknown_metric + objectives.unknown_goal",
            allowed_metrics=_ALLOWED_METRICS,
            known_symbols=frozenset({"known_metric"}),
            allow_targets=False,
        )
        is None
    )


def test_sanitize_expression_rejects_target_aliases_without_numeric_target_evidence() -> None:
    assert (
        _sanitize_expression(
            "abs(tps - baseline.block_time_avg)",
            allowed_metrics=_ALLOWED_METRICS,
            known_symbols=frozenset(),
            allow_targets=False,
        )
        is None
    )
