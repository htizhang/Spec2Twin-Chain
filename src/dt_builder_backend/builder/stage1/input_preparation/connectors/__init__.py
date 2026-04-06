"""Data-plane connector exports."""

from .baseline import compute_baseline_kpis, infer_duration_ticks
from .files import load_spec_from_inputs
from .requirements import load_requirements
from .trace import compute_trace_stats, count_trace_blocks

__all__ = [
    "load_spec_from_inputs",
    "load_requirements",
    "compute_baseline_kpis",
    "infer_duration_ticks",
    "compute_trace_stats",
    "count_trace_blocks",
]
