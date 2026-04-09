"""CLI for the app-server-first DT research builder prototype."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from .backend import project_root
from .pipeline import run_build
from .skills import SkillRegistry


def _prototype_root() -> Path:
    return project_root()


def _registry() -> SkillRegistry:
    return SkillRegistry(_prototype_root() / "app_bundle" / "skills")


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
        "--auth-mode",
        choices=("chatgpt", "api_key", "auto"),
        default="chatgpt",
        help="Auth mode for codex app-server. Local prototype default is ChatGPT-managed auth.",
    )
    parser.add_argument(
        "--skill", action="append", default=[], help="Optional explicit skill name."
    )
    parser.add_argument(
        "--enable-custom-runtime",
        action="store_true",
        help="Allow bounded package-scoped custom runtime component synthesis.",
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
    candidates = list(payload.get("candidates", []) or [])
    winner_index = payload.get("best_candidate_index")
    inspection = {
        "run_dir": str(run_dir),
        "status": payload.get("status"),
        "best_candidate_index": winner_index,
        "best_candidate_dir": payload.get("best_candidate_dir"),
        "candidates": candidates,
    }
    deliverables_path = run_dir / "deliverables" / "manifest.json"
    if deliverables_path.is_file():
        inspection["deliverables_manifest"] = json.loads(
            deliverables_path.read_text(encoding="utf-8")
        )
    print(json.dumps(inspection, indent=2, sort_keys=True))
    return 0


def _run_build(args: argparse.Namespace) -> int:
    result = run_build(
        request_text=str(args.request),
        attachments=tuple(args.attachment),
        output_dir=args.output_dir,
        candidate_budget=int(args.candidate_budget),
        stage2_max_iterations=_resolve_stage2_max_iterations(args),
        seed=int(args.seed),
        repair_attempts=int(args.repair_attempts),
        skill_names=tuple(args.skill) or None,
        model=str(args.model),
        auth_mode=str(args.auth_mode),
        enable_custom_runtime=bool(args.enable_custom_runtime),
        enable_stage2_redesign=not bool(args.disable_stage2_redesign),
        stage2_redesign_worker=str(args.stage2_redesign_worker),
        stage2_redesign_safety_worker=str(args.stage2_redesign_safety_worker),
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
