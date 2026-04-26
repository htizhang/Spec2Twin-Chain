from __future__ import annotations

# ruff: noqa: E402

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from dt_builder_backend.app.commands._worker_runtime import create_worker_runtime
from dt_builder_backend.contracts.input_bundle import InputBundle
from dt_builder_backend.packages import (
    compile_skeleton_package,
    run_preflight,
    write_authored_package,
    write_compiled_package,
)
from dt_builder_backend.packages.pipeline import (
    run_stage2_package_pipeline,
    run_structured_stage1_pipeline,
)

try:  # pragma: no cover - import shape depends on execution mode
    from .blocksim_adapter import load_adapter_config, run_adapter
except ImportError:  # pragma: no cover - script execution fallback
    from blocksim_adapter import load_adapter_config, run_adapter


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(payload, dict):
        raise ValueError(f'JSON object required: {path}')
    return payload


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding='utf-8')


def _deep_merge(base: dict[str, Any], incoming: Mapping[str, Any]) -> dict[str, Any]:
    for key, value in incoming.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, Mapping):
            _deep_merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)
    return base


def _load_resolved_requirements(config: Mapping[str, Any], output_dir: Path) -> tuple[dict[str, Any], Path]:
    paths = dict(config.get('paths', {}) or {})
    requirements_path = Path(str(paths['requirements']))
    template_path = Path(str(paths.get('resolved_requirements_template') or requirements_path))
    protocol_context_path = Path(str(paths['protocol_context']))

    base = _read_json(requirements_path)
    resolved = _read_json(template_path) if template_path.exists() else {}
    resolved = _deep_merge(resolved, base)
    paper_context = dict(resolved.get('paper_context', {}) or {})
    paper_context['protocol_context_markdown'] = protocol_context_path.read_text(encoding='utf-8')
    resolved['paper_context'] = paper_context

    resolved_path = output_dir / 'resolved_requirements.json'
    _write_json(resolved_path, resolved)
    return resolved, resolved_path


def _build_structured_manifest(
    *,
    adapter_result: Mapping[str, Any],
    requirements_path: Path,
    mode: str,
    output_dir: Path,
    duration: int | str,
    skip_calibration: bool,
) -> Path:
    payload = {
        'blocksim_spec': str(adapter_result['blocksim_spec_path']),
        'inputs_config': str(adapter_result['inputs_config_path']),
        'trace': str(adapter_result['trace_path']),
        'baseline_kpis': str(adapter_result['baseline_kpis_path']),
        'requirements': str(requirements_path),
        'duration': duration,
        'skip_calibration': bool(skip_calibration),
        'use_llm': bool(mode == 'author'),
    }
    manifest_path = output_dir / 'structured_stage1_manifest.json'
    _write_json(manifest_path, payload)
    return manifest_path


def _stage1_bundle(
    *,
    adapter_result: Mapping[str, Any],
    requirements_path: Path,
    duration: int | str,
    mode: str,
    skip_calibration: bool,
) -> InputBundle:
    return InputBundle(
        blocksim_spec_path=Path(str(adapter_result['blocksim_spec_path'])),
        inputs_config_path=Path(str(adapter_result['inputs_config_path'])),
        trace_path=Path(str(adapter_result['trace_path'])),
        requirements_path=requirements_path,
        baseline_kpis_path=Path(str(adapter_result['baseline_kpis_path'])),
        duration=duration,
        skip_calibration=bool(skip_calibration),
        use_llm=bool(mode == 'author'),
    )


def _duration_value(config: Mapping[str, Any], adapter_result: Mapping[str, Any]) -> int | str:
    duration = (
        dict(config.get('stage1', {}) or {}).get('duration', 'trace_block_count')
    )
    if duration == 'trace_block_count':
        return int(adapter_result.get('trace_block_count', 1) or 1)
    return duration


def _run_author_preflight(
    *,
    worker: str,
    input_paths: list[str],
    output_dir: Path,
    resolved_requirements: Mapping[str, Any],
) -> dict[str, Any]:
    report = run_preflight(
        worker=worker,
        input_paths=input_paths,
        output_dir=str(output_dir),
        require_worker=True,
        explicit_requirements=resolved_requirements,
        compiled_runtime_requirements={},
    )
    if not bool(report.get('ok', False)):
        raise RuntimeError(
            'part1_author_preflight_failed:'
            + ';'.join(str(item) for item in report.get('failures', []))
        )
    return report


def _write_stage2_outputs(stage2_dir: Path, stage2_result: Any) -> None:
    stage2_dir.mkdir(parents=True, exist_ok=True)
    write_authored_package(stage2_result.final_package, stage2_dir / 'final_package')
    write_compiled_package(stage2_result.final_compiled_artifacts, stage2_dir / 'final_package')

    package_revisions_root = stage2_dir / 'package_revisions'
    for revision, package in sorted(stage2_result.package_revisions.items()):
        revision_dir = package_revisions_root / f'rev_{int(revision)}'
        write_authored_package(package, revision_dir)
        artifacts = (
            stage2_result.final_compiled_artifacts
            if int(revision) == int(stage2_result.final_package.revision)
            else compile_skeleton_package(package)
        )
        write_compiled_package(artifacts, revision_dir)

    best_simulation = dict(stage2_result.best_simulation or {})
    _write_json(stage2_dir / 'summary.json', stage2_result.summary)
    _write_json(stage2_dir / 'best_simulation.json', best_simulation)
    _write_json(stage2_dir / 'dt_kpis.json', dict(best_simulation.get('dt_kpis', {}) or {}))
    (stage2_dir / 'dt_block_history.json').write_text(
        json.dumps(best_simulation.get('dt_block_history', []), indent=2, sort_keys=True),
        encoding='utf-8',
    )


def run_part1_calibration(config_path: str | Path, output_dir: str | Path, *, mode: str = 'replay') -> dict[str, Any]:
    config = load_adapter_config(config_path)
    out_dir = Path(output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    adapter_dir = out_dir / 'adapter'
    adapter_result = run_adapter(config_path, adapter_dir)
    resolved_requirements, resolved_requirements_path = _load_resolved_requirements(config, out_dir)
    duration = _duration_value(config, adapter_result)
    stage1_cfg = dict(config.get('stage1', {}) or {})
    skip_calibration = bool(stage1_cfg.get('skip_calibration', False))
    structured_manifest_path = _build_structured_manifest(
        adapter_result=adapter_result,
        requirements_path=resolved_requirements_path,
        mode=mode,
        output_dir=out_dir,
        duration=duration,
        skip_calibration=skip_calibration,
    )
    bundle = _stage1_bundle(
        adapter_result=adapter_result,
        requirements_path=resolved_requirements_path,
        duration=duration,
        mode=mode,
        skip_calibration=skip_calibration,
    )

    worker_runtime = None
    author_preflight = None
    if mode == 'author':
        worker_name = str(stage1_cfg.get('worker', 'codex'))
        author_preflight = _run_author_preflight(
            worker=worker_name,
            input_paths=[
                str(Path(str(adapter_result['blocksim_spec_path']))),
                str(Path(str(adapter_result['trace_path']))),
                str(Path(str(adapter_result['baseline_kpis_path']))),
                str(resolved_requirements_path),
                str(structured_manifest_path),
            ],
            output_dir=out_dir,
            resolved_requirements=resolved_requirements,
        )
        worker_runtime = create_worker_runtime(
            worker_name,
            model=str(stage1_cfg.get('model', 'gpt-5.4')),
            reasoning_effort=str(stage1_cfg.get('reasoning_effort', 'high')),
        )

    structured_stage1 = run_structured_stage1_pipeline(
        bundle=bundle,
        manifest_path=str(structured_manifest_path),
        worker_runtime=worker_runtime,
    )

    stage1_dir = out_dir / 'stage1'
    write_authored_package(structured_stage1.authored_package, stage1_dir)
    write_compiled_package(structured_stage1.compiled_artifacts, stage1_dir)

    stage2_cfg = dict(config.get('stage2', {}) or {})
    stage2_requirements = copy.deepcopy(resolved_requirements)
    stage2_requirements['enable_structural_feedback_loop'] = False
    stage2_requirements['structural_feedback_use_llm'] = False
    stage2_result = run_stage2_package_pipeline(
        authored_package=structured_stage1.authored_package,
        compiled_package=structured_stage1.compiled_artifacts.compiled_package,
        baseline_kpis=_read_json(Path(str(adapter_result['baseline_kpis_path']))),
        extra_requirements=stage2_requirements,
        max_iterations=int(stage2_cfg.get('max_iterations', 1)),
        seed=int(stage2_cfg.get('seed', 0)),
        redesign_worker=None,
        redesign_context={
            'paper_part1_wrapper': True,
            'mode': mode,
            'config_path': str(Path(str(config['config_path']))),
        },
    )
    best_simulation = dict(stage2_result.best_simulation or {})
    if int(best_simulation.get('fit_error_metrics_compared', 0) or 0) <= 0:
        raise RuntimeError('part1_fit_metrics_compared_zero')

    stage2_dir = out_dir / 'stage2'
    _write_stage2_outputs(stage2_dir, stage2_result)

    manifest = {
        'mode': mode,
        'config_path': str(Path(str(config['config_path']))),
        'structured_manifest_path': str(structured_manifest_path),
        'resolved_requirements_path': str(resolved_requirements_path),
        'adapter': dict(adapter_result),
        'stage1': {
            'output_dir': str(stage1_dir),
            'orchestrator_worker': structured_stage1.orchestrator_worker,
            'use_llm': bool(mode == 'author'),
        },
        'stage2': {
            'output_dir': str(stage2_dir),
            'best_iteration_index': stage2_result.summary.get('best_iteration_index'),
            'best_objectives': stage2_result.summary.get('best_objectives'),
            'fit_error_metrics_compared': best_simulation.get('fit_error_metrics_compared'),
            'package_revision_count': len(stage2_result.package_revisions),
        },
        'author_preflight': author_preflight,
    }
    manifest_path = out_dir / 'run_manifest.json'
    _write_json(manifest_path, manifest)
    return manifest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='Run the Part 1 BlockSim calibration wrapper.')
    parser.add_argument('--config', required=True, help='Path to adapter_config.json')
    parser.add_argument('--output-dir', required=True, help='Destination directory for run artifacts')
    parser.add_argument('--mode', choices=('replay', 'author'), default='replay')
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    result = run_part1_calibration(args.config, args.output_dir, mode=str(args.mode))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
