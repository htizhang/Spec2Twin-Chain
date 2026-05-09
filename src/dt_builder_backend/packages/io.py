"""Filesystem IO helpers for authored and compiled packages."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from .compiler import CompileArtifacts, compile_skeleton_package
from .contracts import CompiledPackage, SkeletonPackage, stable_content_hash
from .runtime_capabilities import (
    build_runtime_capability_contract,
    build_runtime_capability_report,
    validate_runtime_capability_coherence,
    write_runtime_capability_contract,
    write_runtime_capability_report,
)


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def write_authored_package(package: SkeletonPackage, destination: str | Path) -> Path:
    target = Path(destination)
    target.mkdir(parents=True, exist_ok=True)
    package_payload = package.to_dict()
    _write_json(
        target / "request_envelope.json",
        dict(package_payload.get("request_envelope", {})),
    )
    _write_json(
        target / "evidence_pack.json", dict(package_payload.get("evidence_pack", {}))
    )
    _write_json(
        target / "problem_formulation.json",
        dict(package_payload.get("problem_formulation", {})),
    )
    _write_json(
        target / "evaluation_contract.json",
        dict(package_payload.get("evaluation_contract", {})),
    )
    _write_json(
        target / "evaluation_gate_report.json",
        dict(package_payload.get("metadata", {}) or {}).get(
            "evaluation_gate_report", {}
        )
        or {},
    )
    _write_json(
        target / "design_brief.json", dict(package_payload.get("design_brief", {}))
    )
    _write_json(
        target / "runtime_capability_contract.json",
        dict(package_payload.get("runtime_capability_contract", {})),
    )
    _write_json(
        target / "skeleton_contract.json",
        dict(package_payload.get("skeleton_contract", {})),
    )
    _write_json(target / "skeleton_package.json", dict(package_payload))
    _write_json(
        target / "scoring_spec.json", dict(package_payload.get("scoring_spec", {}))
    )
    _write_json(
        target / "redesign_intent.json",
        dict(package_payload.get("metadata", {}) or {}).get("redesign_intent", {})
        or {},
    )
    _write_json(
        target / "package_revision_contract.json",
        dict(package_payload.get("metadata", {}) or {}).get(
            "package_revision_contract", {}
        )
        or {},
    )

    custom_root = target / "custom_components"
    custom_root.mkdir(parents=True, exist_ok=True)
    index = []
    for component in package_payload.get("custom_components", []) or []:
        name = str(component.get("name", "")).strip()
        if not name:
            continue
        component_spec = dict(component.get("component_spec", {}) or {})
        index.append(
            {
                "name": name,
                "mode": str(component_spec.get("mode", "overlay")),
                "replaces": component_spec.get("replaces"),
            }
        )
        (custom_root / f"{name}.py").write_text(
            str(component.get("source_code", "")),
            encoding="utf-8",
        )
        _write_json(
            custom_root / f"{name}.spec.json", dict(component.get("component_spec", {}))
        )
        _write_json(
            custom_root / f"{name}.validation.json",
            dict(component.get("validation_report", {})),
        )
        _write_json(
            custom_root / f"{name}.verifier.json",
            dict(component.get("verifier_verdict", {})),
        )
    _write_json(custom_root / "index.json", {"components": index})
    return target


def write_compiled_package(
    artifacts: CompileArtifacts, destination: str | Path
) -> Path:
    target = Path(destination)
    target.mkdir(parents=True, exist_ok=True)
    _write_json(target / "compiled_package.json", artifacts.compiled_package.to_dict())
    write_runtime_capability_report(
        compiled_package=artifacts.compiled_package,
        destination=target,
    )
    compiled_root = target / "compiled"
    _write_json(compiled_root / "compile_report.json", dict(artifacts.compile_report))
    _write_json(compiled_root / "scoring_plan.json", dict(artifacts.scoring_plan))
    parameter_admission_report = dict(
        artifacts.compile_report.get("parameter_admission_report", {}) or {}
    )
    if parameter_admission_report:
        _write_json(
            compiled_root / "parameter_admission_report.json",
            parameter_admission_report,
        )
    parameter_surface_discovery_report = dict(
        artifacts.compile_report.get("parameter_surface_discovery_report", {}) or {}
    )
    if parameter_surface_discovery_report:
        _write_json(
            compiled_root / "parameter_surface_discovery_report.json",
            parameter_surface_discovery_report,
        )
    component_root = compiled_root / "components"
    component_root.mkdir(parents=True, exist_ok=True)
    for manifest in artifacts.component_manifests:
        name = str(manifest.get("name", "")).strip()
        if not name:
            continue
        _write_json(component_root / f"{name}.manifest.json", dict(manifest))
        (component_root / f"{name}.py").write_text(
            str(manifest.get("source_code", "")),
            encoding="utf-8",
        )
    return target


def read_json(path: str | Path) -> Dict[str, Any]:
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ValueError(f"JSON file must contain object payload: {path}")
    return payload


def _verify_content_hash(
    *,
    payload: Dict[str, Any],
    label: str,
    required: bool = True,
) -> str:
    expected = str(payload.get("content_hash", "")).strip()
    if not expected:
        if required:
            raise ValueError(f"missing_content_hash:{label}")
        return ""
    actual = stable_content_hash(payload)
    if actual != expected:
        raise ValueError(
            f"content_hash_mismatch:{label}:expected={expected}:actual={actual}"
        )
    return expected


def _verify_matching_hash(
    *,
    label: str,
    expected: str,
    actual: str,
) -> None:
    if expected and actual and expected != actual:
        raise ValueError(f"{label}:expected={expected}:actual={actual}")


def _normalize_authored_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    metadata = dict(payload.get("metadata", {}) or {})
    redesign_session_id = str(metadata.get("redesign_session_id", "")).strip()
    revision_session_id = str(metadata.get("revision_session_id", "")).strip()
    if revision_session_id and not redesign_session_id:
        metadata["redesign_session_id"] = revision_session_id
        payload["metadata"] = metadata
    design_brief_payload = dict(payload.get("design_brief", {}) or {})
    design_brief_metadata = dict(design_brief_payload.get("metadata", {}) or {})
    redesign_brief_session_id = str(
        design_brief_metadata.get("redesign_session_id", "")
    ).strip()
    revision_brief_session_id = str(
        design_brief_metadata.get("revision_session_id", "")
    ).strip()
    if revision_brief_session_id and not redesign_brief_session_id:
        design_brief_metadata["redesign_session_id"] = revision_brief_session_id
        design_brief_payload["metadata"] = design_brief_metadata
        payload["design_brief"] = design_brief_payload
    return payload


def _verify_authored_package_directory(
    root: Path,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    artifact_files = {
        "request_envelope": "request_envelope.json",
        "evidence_pack": "evidence_pack.json",
        "problem_formulation": "problem_formulation.json",
        "evaluation_contract": "evaluation_contract.json",
        "design_brief": "design_brief.json",
        "runtime_capability_contract": "runtime_capability_contract.json",
        "scoring_spec": "scoring_spec.json",
    }
    for field_name, file_name in artifact_files.items():
        artifact_path = root / file_name
        if not artifact_path.exists():
            continue
        file_payload = read_json(artifact_path)
        file_hash = _verify_content_hash(payload=file_payload, label=file_name)
        embedded_payload = dict(payload.get(field_name, {}) or {})
        if not embedded_payload and field_name == "runtime_capability_contract":
            payload[field_name] = dict(file_payload)
            embedded_payload = dict(file_payload)
        if not embedded_payload:
            continue
        embedded_hash = _verify_content_hash(
            payload=embedded_payload,
            label=f"skeleton_package.{field_name}",
        )
        _verify_matching_hash(
            label=f"artifact_hash_mismatch:{field_name}",
            expected=embedded_hash,
            actual=file_hash,
        )

    metadata = dict(payload.get("metadata", {}) or {})
    metadata_contract_payload = metadata.get("runtime_capability_contract")
    embedded_contract_payload = dict(
        payload.get("runtime_capability_contract", {}) or {}
    )
    if not embedded_contract_payload and isinstance(metadata_contract_payload, dict):
        payload["runtime_capability_contract"] = dict(metadata_contract_payload)
        embedded_contract_payload = dict(metadata_contract_payload)
    if embedded_contract_payload:
        contract_hash = _verify_content_hash(
            payload=embedded_contract_payload,
            label="runtime_capability_contract",
        )
        metadata_hash = str(
            metadata.get("runtime_capability_contract_hash", "")
        ).strip()
        _verify_matching_hash(
            label="runtime_capability_contract_hash_mismatch",
            expected=contract_hash,
            actual=metadata_hash,
        )
        if isinstance(metadata_contract_payload, dict) and metadata_contract_payload:
            metadata_contract_hash = _verify_content_hash(
                payload=dict(metadata_contract_payload),
                label="metadata.runtime_capability_contract",
            )
            _verify_matching_hash(
                label="runtime_capability_contract_payload_mismatch",
                expected=contract_hash,
                actual=metadata_contract_hash,
            )
    return payload


def load_authored_package(source: str | Path) -> SkeletonPackage:
    root = Path(source)
    payload = read_json(root / "skeleton_package.json" if root.is_dir() else root)
    _verify_content_hash(
        payload=payload,
        label="skeleton_package.json" if root.is_dir() else str(root.name),
    )
    if root.is_dir():
        payload = _verify_authored_package_directory(root, payload)
    payload = _normalize_authored_payload(payload)
    package = SkeletonPackage.from_dict(payload)
    if package.runtime_capability_contract is not None:
        return package
    contract = build_runtime_capability_contract(authored_package=package)
    enriched_payload = package.to_dict()
    enriched_payload["runtime_capability_contract"] = contract.to_dict()
    enriched_payload["metadata"] = {
        **dict(enriched_payload.get("metadata", {}) or {}),
        "fidelity_gate_status": str(contract.fidelity_gate_status),
        "capability_warnings": list(contract.capability_warnings),
        "capability_blockers": list(contract.capability_blockers),
        "runtime_capability_contract_hash": contract.to_dict().get("content_hash", ""),
        "runtime_capability_contract": contract.to_dict(),
    }
    return SkeletonPackage.from_dict(enriched_payload)


def load_compiled_package(source: str | Path) -> CompiledPackage:
    root = Path(source)
    payload = read_json(root / "compiled_package.json" if root.is_dir() else root)
    _verify_content_hash(
        payload=payload,
        label="compiled_package.json" if root.is_dir() else str(root.name),
    )
    compiled = CompiledPackage.from_dict(payload)
    if not root.is_dir():
        return compiled

    report_payload: Dict[str, Any] | None = None
    report_path = root / "runtime_capability_report.json"
    if report_path.exists():
        report_payload = read_json(report_path)
        _verify_content_hash(
            payload=report_payload, label="runtime_capability_report.json"
        )
        computed_report = build_runtime_capability_report(compiled_package=compiled)
        _verify_matching_hash(
            label="runtime_capability_report_hash_mismatch",
            expected=str(computed_report.get("content_hash", "")).strip(),
            actual=str(report_payload.get("content_hash", "")).strip(),
        )

    authored_path = root / "skeleton_package.json"
    if authored_path.exists():
        raw_authored_payload = read_json(authored_path)
        legacy_missing_capability_contract = not bool(
            dict(raw_authored_payload.get("runtime_capability_contract", {}) or {})
        ) and not bool(
            dict(raw_authored_payload.get("metadata", {}) or {}).get(
                "runtime_capability_contract_hash",
                "",
            )
        )
        authored = load_authored_package(root)
        authored_hash = str(authored.to_dict().get("content_hash", "")).strip()
        if not legacy_missing_capability_contract:
            _verify_matching_hash(
                label="compiled_from_hash_mismatch",
                expected=authored_hash,
                actual=str(compiled.compiled_from_hash).strip(),
            )
        if authored.runtime_capability_contract is not None:
            active_report = report_payload or build_runtime_capability_report(
                compiled_package=compiled
            )
            mismatches = validate_runtime_capability_coherence(
                contract=authored.runtime_capability_contract,
                compiled_report=active_report,
            )
            if mismatches:
                raise ValueError(
                    "runtime_capability_contract_mismatch:" + ";".join(mismatches)
                )
    return compiled


def ensure_compiled_package(source: str | Path) -> CompiledPackage:
    root = Path(source)
    if root.is_file():
        if root.name == "compiled_package.json":
            return load_compiled_package(root)
        authored = load_authored_package(root)
        artifacts = compile_skeleton_package(authored)
        write_compiled_package(artifacts, root.parent)
        write_runtime_capability_contract(
            contract=authored.runtime_capability_contract
            or build_runtime_capability_contract(authored_package=authored),
            destination=root.parent,
        )
        return artifacts.compiled_package

    compiled_path = root / "compiled_package.json"
    if compiled_path.exists():
        return load_compiled_package(root)
    authored = load_authored_package(root)
    artifacts = compile_skeleton_package(authored)
    write_runtime_capability_contract(
        contract=authored.runtime_capability_contract
        or build_runtime_capability_contract(authored_package=authored),
        destination=root,
    )
    write_compiled_package(artifacts, root)
    return artifacts.compiled_package


__all__ = [
    "ensure_compiled_package",
    "load_authored_package",
    "load_compiled_package",
    "read_json",
    "write_authored_package",
    "write_compiled_package",
]
