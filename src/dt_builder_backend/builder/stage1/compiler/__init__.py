"""Stage-1 compiler package."""

from dt_builder_backend.builder.stage1.input_preparation.connectors.baseline import (
    compute_baseline_kpis,
    infer_duration_ticks,
)
from dt_builder_backend.builder.stage1.input_preparation.connectors.trace import (
    compute_trace_stats,
)
from .calibration_adapter import run_calibration
from .context_builder import build_stage1_context
from dt_builder_backend.builder.stage1.input_preparation.connectors.requirements import (
    load_requirements,
)
from .skeleton_compiler import compile_skeleton_contract
from .skeleton_validator import validate_skeleton_contract
from dt_builder_backend.builder.stage1.input_preparation.connectors.files import (
    load_spec_from_inputs,
)

__all__ = [
    "load_spec_from_inputs",
    "load_requirements",
    "compute_baseline_kpis",
    "compute_trace_stats",
    "infer_duration_ticks",
    "run_calibration",
    "build_stage1_context",
    "compile_skeleton_contract",
    "validate_skeleton_contract",
]
