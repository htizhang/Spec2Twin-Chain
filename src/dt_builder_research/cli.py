"""CLI for the app-server-first DT research builder prototype."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
from typing import Iterator, Sequence

from dt_builder_backend._paths import app_bundle_layout

from .pipeline import run_build
from .skills import SkillRegistry


DEFAULT_AGENTIC_AUTHORING_MODE = "admit"


def _registry() -> SkillRegistry:
    return SkillRegistry(app_bundle_layout(__file__)["skills"])


def _resolve_stage2_max_iterations(args: argparse.Namespace) -> int:
    explicit = getattr(args, "stage2_max_iterations", None)
    legacy = getattr(args, "max_iterations", None)
    if explicit is not None and legacy is not None and int(explicit) != int(legacy):
        raise SystemExit(
            "--max-iterations is deprecated and aliases --stage2-max-iterations; do not pass conflicting values."
        )
    value = explicit if explicit is not None else legacy
    resolved = 1 if value is None else int(value)
    if resolved < 1:
        raise SystemExit("--stage2-max-iterations must be >= 1")
    return resolved


def _resolve_warm_start_fraction(args: argparse.Namespace) -> float | None:
    raw = getattr(args, "warm_start_fraction", None)
    if raw is None:
        return None
    value = float(raw)
    if value < 0.0 or value > 1.0:
        raise SystemExit("--warm-start-fraction must be between 0.0 and 1.0.")
    return value


def _resolve_agentic_authoring_mode(args: argparse.Namespace) -> str:
    requested = getattr(args, "agentic_authoring", None)
    if requested is None:
        return (
            DEFAULT_AGENTIC_AUTHORING_MODE
            if bool(getattr(args, "enable_custom_runtime", True))
            else "off"
        )
    return str(requested)


@contextmanager
def _temporary_env(overrides: dict[str, str]) -> Iterator[None]:
    previous = {key: os.environ.get(key) for key in overrides}
    try:
        for key, value in overrides.items():
            os.environ[str(key)] = str(value)
        yield
    finally:
        for key, previous_value in previous.items():
            if previous_value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = previous_value


def _build_feature_env(args: argparse.Namespace) -> dict[str, str]:
    overrides: dict[str, str] = {}
    if bool(getattr(args, "enable_compile_cache", False)):
        overrides["DT_BUILDER_ENABLE_COMPILE_CACHE"] = "1"
    if bool(getattr(args, "clear_compile_cache", False)):
        overrides["DT_BUILDER_CLEAR_COMPILE_CACHE"] = "1"
    warm_start_fraction = _resolve_warm_start_fraction(args)
    if warm_start_fraction is not None:
        overrides["DT_BUILDER_WARM_START_FRACTION"] = f"{warm_start_fraction:g}"
    return overrides


def _build_parser(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    parser = subparsers.add_parser(
        "build", help="Run the request-native DT research build."
    )
    parser.add_argument(
        "--request", required=True, help="Natural-language blockchain twin request."
    )
    parser.add_argument(
        "--attachment", action="append", default=[], help="Optional attachment path."
    )
    parser.add_argument("--bench-output", nargs="?", const="__AUTO__", default=None)
    parser.add_argument("--output-dir", default=None, help="Optional output directory.")
    parser.add_argument("--candidate-budget", type=int, default=1)
    parser.add_argument("--stage2-max-iterations", type=int, default=None)
    parser.add_argument(
        "--disable-stage2-redesign",
        action="store_true",
        help="Disable default-on bounded Stage-2 redesign in the research path.",
    )
    parser.add_argument(
        "--stage2-redesign-worker",
        default="codex_app_server",
        help="Worker identity label for research-path Stage-2 redesign.",
    )
    parser.add_argument(
        "--stage2-redesign-safety-worker",
        default="codex_app_server",
        help="Safety-worker identity label for research-path Stage-2 redesign.",
    )
    parser.add_argument(
        "--max-iterations",
        type=int,
        default=None,
        help="Deprecated alias for --stage2-max-iterations.",
    )
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--repair-attempts",
        type=int,
        default=1,
        help="Per-candidate compile repair retries.",
    )
    parser.add_argument("--model", default="gpt-5.4")
    parser.add_argument(
        "--reasoning-effort",
        default="medium",
        help="Reasoning effort for the Codex app-server worker.",
    )
    parser.add_argument(
        "--auth-mode",
        choices=("chatgpt", "api_key", "auto"),
        default="chatgpt",
        help="Auth mode for codex app-server. Local prototype default is ChatGPT-managed auth.",
    )
    parser.add_argument(
        "--skill", action="append", default=[], help="Optional explicit skill name."
    )
    custom_runtime_group = parser.add_mutually_exclusive_group()
    custom_runtime_group.add_argument(
        "--enable-custom-runtime",
        dest="enable_custom_runtime",
        action="store_true",
        default=True,
        help="Allow bounded package-scoped custom runtime component synthesis (default).",
    )
    custom_runtime_group.add_argument(
        "--disable-custom-runtime",
        dest="enable_custom_runtime",
        action="store_false",
        help="Disable custom runtime synthesis and preserve the canonical-only rollback path.",
    )
    parser.add_argument(
        "--agentic-authoring",
        choices=("off", "audit", "admit"),
        default=None,
        help=(
            "Phase 6 parameter admission mode for component-owned optimizer surfaces "
            "(default: admit when custom runtime is enabled; off when disabled)."
        ),
    )
    parser.add_argument(
        "--three-axis",
        choices=("off", "opt_in", "always"),
        default="always",
        help="Phase 3 three-axis rollout mode.",
    )
    parser.add_argument(
        "--committee-mode",
        choices=("off", "advisory", "full"),
        default="advisory",
        help="Phase 3 committee rollout mode.",
    )
    parser.add_argument(
        "--component-synthesis-workers",
        type=int,
        default=1,
        help="Phase 3 bounded custom-component authoring fan-out worker count.",
    )
    archive_group = parser.add_mutually_exclusive_group()
    archive_group.add_argument(
        "--enable-global-archive",
        action="store_true",
        help="Enable the run-scoped archive (compat/on alias; default no-flag path is enabled in Phase 5).",
    )
    archive_group.add_argument(
        "--disable-global-archive",
        action="store_true",
        help="Disable the run-scoped archive and preserve the conservative rollback path.",
    )
    parser.add_argument(
        "--archive-strategy",
        choices=("legacy_rank", "top_k", "hypervolume"),
        default=None,
        help="Archive-aware final winner strategy (requires archive to be enabled unless legacy_rank).",
    )
    parser.add_argument(
        "--exemplar-top-k",
        type=int,
        default=None,
        help="Archive exemplar count for candidate >=2 prompts (requires archive to be enabled; incompatible with --disable-global-archive).",
    )
    parser.add_argument(
        "--enable-compile-cache",
        action="store_true",
        help="Enable the default-off compile cache for unchanged structures.",
    )
    parser.add_argument(
        "--clear-compile-cache",
        action="store_true",
        help="Clear the active compile cache before the build starts.",
    )
    parser.add_argument(
        "--warm-start-fraction",
        type=float,
        default=None,
        help="Warm-start fraction for Stage-2 NSGA-II initialization (0.0 keeps cold start).",
    )
    parser.set_defaults(command_fn=_run_build)


def _skills_parser(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    parser = subparsers.add_parser("skills", help="Inspect local prototype skills.")
    skill_subparsers = parser.add_subparsers(dest="skills_command")

    list_parser = skill_subparsers.add_parser("list", help="List available skills.")
    list_parser.set_defaults(command_fn=_run_skills_list)

    show_parser = skill_subparsers.add_parser("show", help="Show one skill.")
    show_parser.add_argument("name", help="Skill name")
    show_parser.set_defaults(command_fn=_run_skills_show)


def _inspect_parser(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    parser = subparsers.add_parser(
        "inspect-run", help="Print the winner and candidate summary for a prior build."
    )
    parser.add_argument("run_dir", help="Run directory path")
    parser.set_defaults(command_fn=_run_inspect)


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dt-builder-research",
        description="App-server-first DT research builder prototype",
    )
    subparsers = parser.add_subparsers(dest="command")
    _build_parser(subparsers)
    _skills_parser(subparsers)
    _inspect_parser(subparsers)
    return parser


def _run_skills_list(_: argparse.Namespace) -> int:
    registry = _registry()
    print(
        json.dumps({"skills": [item.to_dict() for item in registry.list()]}, indent=2)
    )
    return 0


def _run_skills_show(args: argparse.Namespace) -> int:
    skill = _registry().get(str(args.name))
    if skill is None:
        raise SystemExit(f"unknown skill: {args.name}")
    print(json.dumps({"skill": skill.to_dict(), "body": skill.body}, indent=2))
    return 0


def _run_inspect(args: argparse.Namespace) -> int:
    run_dir = Path(str(args.run_dir)).resolve()
    run_manifest = run_dir / "run.json"
    if not run_manifest.is_file():
        raise SystemExit(f"run manifest not found: {run_manifest}")
    payload = json.loads(run_manifest.read_text(encoding="utf-8"))
    metadata = dict(payload.get("metadata", {}) or {})
    candidates = list(payload.get("candidates", []) or [])
    winner_index = payload.get("best_candidate_index")
    inspection = {
        "run_dir": str(run_dir),
        "status": payload.get("status"),
        "best_candidate_index": winner_index,
        "best_candidate_dir": payload.get("best_candidate_dir"),
        "candidates": candidates,
    }
    archive_summary = metadata.get("archive")
    if isinstance(archive_summary, dict):
        inspection["archive"] = archive_summary
    for key in ("three_axis_mode", "committee_mode", "agentic_authoring_mode"):
        value = metadata.get(key)
        if isinstance(value, str) and value.strip():
            inspection[key] = value
    for key in ("compile_cache", "warm_start"):
        feature_summary = metadata.get(key)
        if isinstance(feature_summary, dict):
            inspection[key] = feature_summary
    deliverables_path = run_dir / "deliverables" / "manifest.json"
    if deliverables_path.is_file():
        inspection["deliverables_manifest"] = json.loads(
            deliverables_path.read_text(encoding="utf-8")
        )
    print(json.dumps(inspection, indent=2, sort_keys=True))
    return 0


def _run_build(args: argparse.Namespace) -> int:
    archive_enabled = not bool(args.disable_global_archive)
    agentic_authoring_mode = _resolve_agentic_authoring_mode(args)
    if agentic_authoring_mode != "off" and not bool(
        getattr(args, "enable_custom_runtime", False)
    ):
        raise SystemExit(
            "--agentic-authoring requires --enable-custom-runtime in the CLI path."
        )
    if args.archive_strategy not in (None, "legacy_rank") and not archive_enabled:
        raise SystemExit(
            "--archive-strategy other than legacy_rank requires archive to be enabled."
        )
    if args.exemplar_top_k is not None and not archive_enabled:
        raise SystemExit("--exemplar-top-k requires archive to be enabled.")
    if args.exemplar_top_k is not None and int(args.exemplar_top_k) < 1:
        raise SystemExit("--exemplar-top-k must be >= 1.")
    with _temporary_env(_build_feature_env(args)):
        result = run_build(
            request_text=str(args.request),
            attachments=tuple(args.attachment),
            output_dir=args.output_dir,
            bench_output=args.bench_output,
            candidate_budget=int(args.candidate_budget),
            stage2_max_iterations=_resolve_stage2_max_iterations(args),
            seed=int(args.seed),
            repair_attempts=int(args.repair_attempts),
            skill_names=tuple(args.skill) or None,
            model=str(args.model),
            reasoning_effort=str(args.reasoning_effort),
            auth_mode=str(args.auth_mode),
            agentic_authoring_mode=agentic_authoring_mode,
            enable_custom_runtime=bool(args.enable_custom_runtime),
            component_synthesis_workers=int(args.component_synthesis_workers),
            three_axis_mode=str(args.three_axis),
            committee_mode=str(args.committee_mode),
            enable_stage2_redesign=not bool(args.disable_stage2_redesign),
            stage2_redesign_worker=str(args.stage2_redesign_worker),
            stage2_redesign_safety_worker=str(args.stage2_redesign_safety_worker),
            enable_global_archive=archive_enabled,
            disable_global_archive=bool(args.disable_global_archive),
            archive_strategy=(
                str(args.archive_strategy)
                if args.archive_strategy is not None
                else None
            ),
            exemplar_top_k=(
                int(args.exemplar_top_k) if args.exemplar_top_k is not None else None
            ),
        )
    print(json.dumps(result.to_dict(), indent=2))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = create_parser()
    args = parser.parse_args(argv)
    command_fn = getattr(args, "command_fn", None)
    if command_fn is None:
        parser.print_help()
        return 0
    return int(command_fn(args))
