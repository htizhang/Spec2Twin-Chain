from __future__ import annotations

TELEMETRY_EVENT_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Phase1TelemetryEvent",
    "type": "object",
    "required": ["kind", "timestamp_utc"],
    "properties": {
        "kind": {"type": "string", "minLength": 1},
        "timestamp_utc": {"type": "string", "minLength": 1},
        "command": {"type": "string"},
        "status": {"type": "string"},
        "run_dir": {"type": "string"},
        "output_dir": {"type": "string"},
        "bench_root": {"type": "string"},
        "seed": {"type": "integer"},
        "candidate_budget": {"type": "integer"},
        "stage2_max_iterations": {"type": "integer"},
        "event_count": {"type": "integer"},
        "kinds": {"type": "object", "additionalProperties": {"type": "integer"}},
    },
    "additionalProperties": True,
}
