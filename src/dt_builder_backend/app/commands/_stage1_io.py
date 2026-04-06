"""Shared Stage-1 command helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from dt_builder_backend.contracts.input_bundle import InputBundle
from dt_builder_backend.builder.stage1.input_parser import (
    enrich_manifest_for_stage1,
    load_manifest_payload,
)


def make_input_bundle(args: Any) -> InputBundle:
    """Build InputBundle from argparse namespace and optional manifest overrides."""
    manifest_path = getattr(args, "input", None)
    manifest = load_manifest_payload(manifest_path)
    manifest = enrich_manifest_for_stage1(
        manifest=manifest,
        arg_overrides={
            "blocksim_spec": getattr(args, "blocksim_spec", None),
            "inputs_config": getattr(args, "inputs_config", None),
            "trace": getattr(args, "trace", None),
            "requirements": getattr(args, "requirements", None),
            "baseline_kpis": getattr(args, "baseline_kpis", None),
            "duration": getattr(args, "duration", None),
            "skip_calibration": getattr(args, "skip_calibration", None),
            "use_llm": getattr(args, "use_llm", None),
        },
        manifest_path=manifest_path,
        workspace_root=Path("."),
    )

    def _pick(name: str, default: Any = None) -> Any:
        value = getattr(args, name, None)
        if value is not None:
            return value
        return manifest.get(name, default)

    trace = _pick("trace")
    if not trace:
        raise ValueError(
            "trace is required (via --trace or structured/unstructured input manifest)."
        )
    if not (_pick("blocksim_spec") or _pick("inputs_config")):
        raise ValueError(
            "One of blocksim_spec or inputs_config is required "
            "(via args or structured/unstructured manifest)."
        )

    return InputBundle(
        blocksim_spec_path=(
            Path(_pick("blocksim_spec")) if _pick("blocksim_spec") else None
        ),
        inputs_config_path=(
            Path(_pick("inputs_config")) if _pick("inputs_config") else None
        ),
        trace_path=Path(trace),
        requirements_path=(
            Path(_pick("requirements")) if _pick("requirements") else None
        ),
        baseline_kpis_path=(
            Path(_pick("baseline_kpis")) if _pick("baseline_kpis") else None
        ),
        duration=_pick("duration", "auto"),
        skip_calibration=bool(_pick("skip_calibration", False)),
        use_llm=bool(_pick("use_llm", False)),
    )
