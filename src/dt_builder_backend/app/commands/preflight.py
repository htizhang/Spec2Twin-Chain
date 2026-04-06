"""Preflight command."""

from __future__ import annotations

import argparse
import json

from dt_builder_backend.app.commands._request_inputs import resolve_request_mode_inputs
from dt_builder_backend.packages import run_preflight


def build_parser(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(
        "preflight",
        help="Check worker, parser, bundle, and filesystem readiness.",
        description="Run a machine-readable preflight for package and request execution.",
    )
    parser.add_argument("--worker", default="codex")
    parser.add_argument("--verifier-worker", required=False)
    parser.add_argument("--input", required=False)
    parser.add_argument("--request", required=False)
    parser.add_argument("--attachment", action="append", default=[])
    parser.add_argument("--input-path", action="append", default=[])
    parser.add_argument("--output-dir", required=False)
    parser.add_argument("--require-worker", action="store_true", default=False)
    parser.set_defaults(command_fn=run)
    return parser


def run(args: argparse.Namespace) -> int:
    request_inputs = resolve_request_mode_inputs(args)
    attachments = [str(item) for item in getattr(args, "attachment", []) or []]
    input_paths = [str(item) for item in getattr(args, "input_path", []) or []]
    request_metadata: dict[str, object] = {}
    if request_inputs.enabled:
        attachments = [str(item) for item in request_inputs.attachments]
        input_paths = [str(item) for item in [request_inputs.manifest_path] if item]
        request_metadata = dict(request_inputs.manifest_payload)
    report = run_preflight(
        worker=str(getattr(args, "worker", "codex")),
        attachments=attachments,
        input_paths=input_paths,
        output_dir=getattr(args, "output_dir", None),
        require_worker=bool(getattr(args, "require_worker", False)),
        request_metadata=request_metadata,
    )
    verifier_worker = str(getattr(args, "verifier_worker", "") or "").strip().lower()
    primary_worker = str(getattr(args, "worker", "codex")).strip().lower() or "codex"
    if verifier_worker and verifier_worker != primary_worker:
        verifier_report = run_preflight(
            worker=verifier_worker,
            attachments=attachments,
            input_paths=input_paths,
            output_dir=getattr(args, "output_dir", None),
            require_worker=bool(getattr(args, "require_worker", False)),
            request_metadata=request_metadata,
        )
        report = {
            **dict(report),
            "verifier_worker": verifier_worker,
            "verifier_preflight": verifier_report,
            "ok": bool(report.get("ok", False))
            and bool(verifier_report.get("ok", False)),
            "failures": [
                *list(report.get("failures", []) or []),
                *list(verifier_report.get("failures", []) or []),
            ],
            "warnings": [
                *list(report.get("warnings", []) or []),
                *list(verifier_report.get("warnings", []) or []),
            ],
        }
    print(json.dumps(report, indent=2))
    return 0 if bool(report.get("ok", False)) else 1
