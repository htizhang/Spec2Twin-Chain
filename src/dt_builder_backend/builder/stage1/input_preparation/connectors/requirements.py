"""Requirements-file connector."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from dt_builder_backend.contracts.input_bundle import InputBundle


def load_requirements(inputs: InputBundle) -> Dict[str, Any]:
    """Load requirements JSON if provided."""
    if not inputs.requirements_path:
        return {}
    req_path = Path(inputs.requirements_path)
    if not req_path.exists():
        return {}
    with req_path.open("r", encoding="utf-8-sig") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ValueError("Requirements file must contain a JSON object.")
    return payload
