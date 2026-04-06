"""Build Stage-1 setup context from user inputs."""

from __future__ import annotations

from typing import Any, Dict

from dt_builder_backend.builder.stage1.input_preparation.connectors.baseline import (
    compute_baseline_kpis,
    infer_duration_ticks,
)
from dt_builder_backend.builder.stage1.input_preparation.connectors.requirements import (
    load_requirements,
)
from dt_builder_backend.builder.stage1.input_preparation.connectors.trace import (
    compute_trace_stats,
    count_trace_blocks,
)
from dt_builder_backend.builder.stage1.input_preparation.connectors.files import (
    load_spec_from_inputs,
)
from dt_builder_backend.catalog.spec.blocksim_spec import infer_chain_profile
from dt_builder_backend.builder.stage1.compiler.calibration_adapter import (
    run_calibration,
)
from dt_builder_backend.contracts.input_bundle import InputBundle
from dt_builder_backend.contracts.spec_load_result import SpecLoadResult


def build_stage1_context(inputs: InputBundle) -> Dict[str, Any]:
    """Build normalized Stage-1 context with setup artifacts."""
    inputs.validate()
    spec_result: SpecLoadResult = load_spec_from_inputs(inputs)
    requirements = load_requirements(inputs)
    baseline_kpis = compute_baseline_kpis(inputs)
    trace_stats = compute_trace_stats(inputs.trace_path)
    trace_block_count = count_trace_blocks(inputs.trace_path)
    duration_ticks = infer_duration_ticks(
        inputs=inputs,
        trace_block_count=trace_block_count,
        spec_sim_time=spec_result.blocksim_spec.sim_time_sec,
        requirements=requirements,
    )
    calibration_overrides, calibration_summary = run_calibration(
        baseline_kpis=baseline_kpis,
        trace_stats=trace_stats,
        skip_calibration=inputs.skip_calibration,
    )

    chain_profile = requirements.get("chain_profile")
    if not chain_profile:
        chain_profile = infer_chain_profile(spec_result.blocksim_spec)

    return {
        "inputs": inputs,
        "blocksim_spec_result": spec_result,
        "blocksim_spec": spec_result.blocksim_spec,
        "requirements": requirements,
        "baseline_kpis": baseline_kpis,
        "trace_stats": trace_stats,
        "duration_ticks": duration_ticks,
        "calibration_overrides": calibration_overrides,
        "calibration_summary": calibration_summary,
        "chain_profile": chain_profile,
        "use_llm": bool(inputs.use_llm),
    }
