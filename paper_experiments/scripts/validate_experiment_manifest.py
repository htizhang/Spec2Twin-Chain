"""Validator for paper_experiments/manifest.json.

CLI usage::

    python paper_experiments/scripts/validate_experiment_manifest.py paper_experiments/manifest.json

Exit 0 on success, exit 1 on validation failure (error printed to stderr).

Importable::

    from paper_experiments.scripts.validate_experiment_manifest import validate_manifest
    validate_manifest("paper_experiments/manifest.json")  # raises ManifestValidationError on failure
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]

REQUIRED_TOP_LEVEL_FIELDS = (
    "manifest_version",
    "schema_version",
    "classification_whitelist",
    "entries",
)

REQUIRED_ENTRY_FIELDS = (
    "experiment_id",
    "schema_version",
    "classification",
    "substrate_dependency",
    "input_config_files",
    "runner_command",
    "extraction_command",
    "expected_artifacts",
    "objective_definitions",
    "guardrails",
    "acceptance_thresholds",
    "paper_table_outputs",
    "reproducibility_status",
    "live_data_gate",
)

# Phase 10 (manifest schema 1.1.0) additive fields. Optional under v1.0.0 for
# backward compatibility; required when manifest top-level schema_version is
# 1.1.0 or later.
PHASE10_ADDITIVE_ENTRY_FIELDS = (
    "live_data_source",
    "license_notes",
    "historical_fixture_path",
    "deterministic_fallback",
    "result_root",
    "paper_table_slot",
    "table_source_artifacts",
)

VALID_REPRODUCIBILITY_STATUSES = frozenset(
    {
        "deterministic_synthetic",
        "deterministic_historical",
        "live_historical",
    }
)

REQUIRED_OBJECTIVE_KEYS = ("J_fit", "J_stab", "J_cost")


class ManifestValidationError(ValueError):
    """Raised when the manifest fails validation.

    The message contains actionable per-entry diagnostics.
    """


def validate_manifest(path: str | Path) -> dict[str, Any]:
    """Validate the experiment manifest at *path*.

    Parameters
    ----------
    path:
        Path to the manifest JSON file.

    Returns
    -------
    dict[str, Any]
        The parsed manifest dict (for callers that want to inspect it after validation).

    Raises
    ------
    ManifestValidationError
        If any required field is missing, any ``input_config_files`` path does not
        exist in the live tree, any ``runner_command`` references a non-existent
        script, or any ``classification`` value is not in the published whitelist.
    FileNotFoundError
        If the manifest file itself does not exist.
    """
    manifest_path = Path(path)
    if not manifest_path.is_file():
        raise FileNotFoundError(f"manifest not found: {manifest_path}")

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ManifestValidationError(f"manifest is not valid JSON: {exc}") from exc

    if not isinstance(manifest, dict):
        raise ManifestValidationError("manifest root must be a JSON object")

    errors: list[str] = []

    # --- top-level required fields ---
    for field in REQUIRED_TOP_LEVEL_FIELDS:
        if field not in manifest:
            errors.append(f"[top-level] missing required field '{field}'")

    if errors:
        raise ManifestValidationError("\n".join(errors))

    # --- classification_whitelist must be a non-empty list of strings ---
    whitelist_raw = manifest.get("classification_whitelist")
    if not isinstance(whitelist_raw, list) or not whitelist_raw:
        errors.append("[top-level] 'classification_whitelist' must be a non-empty list")
        raise ManifestValidationError("\n".join(errors))
    classification_whitelist: frozenset[str] = frozenset(str(v) for v in whitelist_raw)

    # --- entries must be a list ---
    entries = manifest.get("entries")
    if not isinstance(entries, list):
        errors.append("[top-level] 'entries' must be a list")
        raise ManifestValidationError("\n".join(errors))

    if not entries:
        errors.append("[top-level] 'entries' must contain at least one entry")

    entry_ids = {
        str(entry.get("experiment_id")).strip()
        for entry in entries
        if isinstance(entry, dict)
        and isinstance(entry.get("experiment_id"), str)
        and str(entry.get("experiment_id")).strip()
    }

    # --- per-entry validation ---
    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append(f"[entry {idx}] entry must be a JSON object")
            continue

        entry_id = entry.get("experiment_id", f"<entry {idx}>")
        prefix = f"[{entry_id}]"

        # required fields present
        for field in REQUIRED_ENTRY_FIELDS:
            if field not in entry:
                errors.append(f"{prefix} missing required field '{field}'")

        if errors:
            # skip further checks for this entry if core fields are absent
            continue

        # experiment_id must be a non-empty string
        if not isinstance(entry["experiment_id"], str) or not entry["experiment_id"].strip():
            errors.append(f"{prefix} 'experiment_id' must be a non-empty string")

        # classification must be in whitelist
        classification = entry.get("classification")
        if not isinstance(classification, str) or not classification.strip():
            errors.append(f"{prefix} 'classification' must be a non-empty string")
        elif classification not in classification_whitelist:
            errors.append(
                f"{prefix} 'classification' value '{classification}' is not in the "
                f"published whitelist {sorted(classification_whitelist)}"
            )

        dependency = entry.get("substrate_dependency")
        if dependency is not None:
            if not isinstance(dependency, str) or not dependency.strip():
                errors.append(f"{prefix} 'substrate_dependency' must be null or a non-empty string")
            elif dependency not in entry_ids:
                errors.append(
                    f"{prefix} 'substrate_dependency' references unknown experiment_id '{dependency}'"
                )

        # input_config_files must be a non-empty list; all paths must exist
        config_files = entry.get("input_config_files")
        if not isinstance(config_files, list) or not config_files:
            errors.append(f"{prefix} 'input_config_files' must be a non-empty list")
        else:
            for cfg_path_str in config_files:
                cfg_path = REPO_ROOT / str(cfg_path_str)
                if not cfg_path.is_file():
                    errors.append(
                        f"{prefix} input_config_file not found in live tree: '{cfg_path_str}'"
                    )

        # runner_command must reference an existing script
        runner_cmd = entry.get("runner_command", "")
        if not isinstance(runner_cmd, str) or not runner_cmd.strip():
            errors.append(f"{prefix} 'runner_command' must be a non-empty string")
        else:
            _check_runner_script(prefix, runner_cmd, errors)

        # extraction_command must be a non-empty string (script existence check)
        extraction_cmd = entry.get("extraction_command", "")
        if not isinstance(extraction_cmd, str) or not extraction_cmd.strip():
            errors.append(f"{prefix} 'extraction_command' must be a non-empty string")
        else:
            _check_runner_script(prefix, extraction_cmd, errors, field="extraction_command")

        # expected_artifacts must be a non-empty list
        artifacts = entry.get("expected_artifacts")
        if not isinstance(artifacts, list) or not artifacts:
            errors.append(f"{prefix} 'expected_artifacts' must be a non-empty list")

        # objective_definitions must contain J_fit, J_stab, J_cost
        obj_defs = entry.get("objective_definitions")
        if not isinstance(obj_defs, dict):
            errors.append(f"{prefix} 'objective_definitions' must be a JSON object")
        else:
            for key in REQUIRED_OBJECTIVE_KEYS:
                val = obj_defs.get(key)
                if not isinstance(val, str) or not val.strip():
                    errors.append(
                        f"{prefix} 'objective_definitions.{key}' must be a non-empty string"
                    )

        # guardrails must be a non-empty list
        guardrails = entry.get("guardrails")
        if not isinstance(guardrails, list) or not guardrails:
            errors.append(f"{prefix} 'guardrails' must be a non-empty list")

        # acceptance_thresholds must be a non-empty object
        thresholds = entry.get("acceptance_thresholds")
        if not isinstance(thresholds, dict) or not thresholds:
            errors.append(f"{prefix} 'acceptance_thresholds' must be a non-empty object")

        # paper_table_outputs must be a non-empty list of non-empty strings
        table_outputs = entry.get("paper_table_outputs")
        if not isinstance(table_outputs, list) or not table_outputs:
            errors.append(f"{prefix} 'paper_table_outputs' must be a non-empty list")
        else:
            for label in table_outputs:
                if not isinstance(label, str) or not label.strip():
                    errors.append(f"{prefix} each 'paper_table_outputs' entry must be a non-empty string")

        # reproducibility_status must be a known tier
        repro = entry.get("reproducibility_status")
        if repro not in VALID_REPRODUCIBILITY_STATUSES:
            errors.append(
                f"{prefix} 'reproducibility_status' must be one of "
                f"{sorted(VALID_REPRODUCIBILITY_STATUSES)}, got '{repro}'"
            )

        # live_data_gate must be null or a non-empty string
        gate = entry.get("live_data_gate")
        if gate is not None and (not isinstance(gate, str) or not gate.strip()):
            errors.append(
                f"{prefix} 'live_data_gate' must be null or a non-empty env-var name string"
            )

    # Phase 10 additive-field enforcement: per-entry schema_version drives the
    # required-field set. Entries declaring schema_version >= 1.1.0 must carry
    # the Phase 10 additive fields; legacy 1.0.0 entries (and entries with no
    # schema_version) skip this check, preserving backward compatibility under
    # the additive evolution contract.
    paper_table_slots: list[int] = []
    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        entry_schema = str(entry.get("schema_version", "1.0.0")).strip()
        if not _semver_at_least(entry_schema, "1.1.0"):
            continue
        entry_id = entry.get("experiment_id", f"<entry {idx}>")
        prefix = f"[{entry_id}]"
        for field in PHASE10_ADDITIVE_ENTRY_FIELDS:
            if field not in entry:
                errors.append(
                    f"{prefix} schema 1.1.0+ requires additive field '{field}'"
                )
        license_notes = entry.get("license_notes")
        if (
            "license_notes" in entry
            and (not isinstance(license_notes, str) or not license_notes.strip())
        ):
            errors.append(f"{prefix} 'license_notes' must be a non-empty string")
        historical_path = entry.get("historical_fixture_path")
        if historical_path is not None:
            if not isinstance(historical_path, str) or not historical_path.strip():
                errors.append(
                    f"{prefix} 'historical_fixture_path' must be null or "
                    "a non-empty repo-relative path string"
                )
            else:
                fp = REPO_ROOT / historical_path
                if not fp.exists():
                    errors.append(
                        f"{prefix} 'historical_fixture_path' '{historical_path}' "
                        "does not exist in the live tree"
                    )
        det_fb = entry.get("deterministic_fallback")
        if "deterministic_fallback" in entry and not isinstance(det_fb, bool):
            errors.append(f"{prefix} 'deterministic_fallback' must be a bool")
        result_root = entry.get("result_root")
        if "result_root" in entry:
            if not isinstance(result_root, str) or not result_root.strip():
                errors.append(
                    f"{prefix} 'result_root' must be a non-empty repo-relative path"
                )
            # Note: result_root existence on disk is a generator-time concern,
            # not a manifest-validation concern. Result trees may not yet have
            # been generated when the manifest is first validated. The
            # generator (generate_paper_tables.py) raises
            # MissingArtifactError if a needed artifact is absent.
        slot = entry.get("paper_table_slot")
        if "paper_table_slot" in entry:
            if not isinstance(slot, int) or slot < 1 or slot > 5:
                errors.append(
                    f"{prefix} 'paper_table_slot' must be an integer in [1, 5]"
                )
            else:
                paper_table_slots.append(int(slot))
        tsa = entry.get("table_source_artifacts")
        if "table_source_artifacts" in entry:
            if not isinstance(tsa, list) or not tsa or not all(
                isinstance(a, str) and a.strip() for a in tsa
            ):
                errors.append(
                    f"{prefix} 'table_source_artifacts' must be a non-empty list "
                    "of non-empty strings"
                )
        ingestion_gate_env = entry.get("ingestion_gate_env")
        if ingestion_gate_env is not None and ingestion_gate_env != entry.get(
            "live_data_gate"
        ):
            errors.append(
                f"{prefix} 'ingestion_gate_env' must equal 'live_data_gate' "
                "when both are present"
            )
    if len(paper_table_slots) != len(set(paper_table_slots)):
        errors.append(
            "[top-level] 'paper_table_slot' values must be unique across entries; "
            f"found duplicates in {paper_table_slots}"
        )

    if errors:
        raise ManifestValidationError("\n".join(errors))

    return manifest


def _semver_at_least(actual: str, minimum: str) -> bool:
    """Return True iff ``actual`` semver >= ``minimum`` semver, comparing parts."""
    def _parts(s: str) -> tuple[int, ...]:
        return tuple(int(p) if p.isdigit() else 0 for p in s.split("."))
    return _parts(actual) >= _parts(minimum)


def _check_runner_script(
    prefix: str,
    command: str,
    errors: list[str],
    field: str = "runner_command",
) -> None:
    """Check that the first Python script token in *command* exists in the repo."""
    tokens = command.split()
    # Look for a .py token that looks like a path
    for token in tokens:
        if token.endswith(".py"):
            script_path = REPO_ROOT / token
            if not script_path.is_file():
                errors.append(
                    f"{prefix} '{field}' references script not found in live tree: '{token}'"
                )
            return  # only check the first .py token


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Validate paper_experiments/manifest.json against the live repo tree."
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=str(REPO_ROOT / "paper_experiments" / "manifest.json"),
        help="Path to manifest.json (default: paper_experiments/manifest.json)",
    )
    args = parser.parse_args()

    try:
        manifest = validate_manifest(args.path)
        entry_count = len(manifest.get("entries", []))
        print(f"OK: manifest at '{args.path}' is valid ({entry_count} entries validated)")
        sys.exit(0)
    except (ManifestValidationError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
