"""File-based connectors for Stage-1 source inputs."""

from __future__ import annotations

import json
from pathlib import Path

from dt_builder_backend.contracts.input_bundle import InputBundle
from dt_builder_backend.contracts.spec_load_result import SpecLoadResult
from dt_builder_backend.catalog.spec.blocksim_spec import (
    load_blocksim_spec,
    parse_inputs_config,
)


def load_spec_from_inputs(inputs: InputBundle) -> SpecLoadResult:
    """Load BlockSim spec from JSON or InputsConfig.py."""
    if inputs.blocksim_spec_path:
        candidate = Path(inputs.blocksim_spec_path)
        if candidate.exists():
            return SpecLoadResult(load_blocksim_spec(candidate), candidate)
        if inputs.inputs_config_path:
            parsed = parse_inputs_config(Path(inputs.inputs_config_path))
            try:
                candidate.write_text(
                    json.dumps(parsed.to_dict(), indent=2),
                    encoding="utf-8",
                )
            except Exception:
                pass
            return SpecLoadResult(parsed, candidate)
        raise ValueError(f"BlockSim spec not found: {candidate}")

    if inputs.inputs_config_path:
        inputs_path = Path(inputs.inputs_config_path)
        parsed = parse_inputs_config(inputs_path)
        derived_spec = inputs_path.with_name("blocksim_spec.json")
        if not derived_spec.exists():
            try:
                derived_spec.write_text(
                    json.dumps(parsed.to_dict(), indent=2),
                    encoding="utf-8",
                )
            except Exception:
                pass
        return SpecLoadResult(parsed, derived_spec)

    raise ValueError("Provide a BlockSim spec path or InputsConfig path.")
