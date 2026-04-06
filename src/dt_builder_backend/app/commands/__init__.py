"""CLI command handlers."""

from .build import build_parser as build_build_parser
from .build import run as run_build
from .optimize import build_parser as build_optimize_parser
from .optimize import run as run_optimize
from .preflight import build_parser as build_preflight_parser
from .preflight import run as run_preflight
from .skeleton import build_parser as build_skeleton_parser
from .skeleton import run as run_skeleton
from .validate import build_parser as build_validate_parser
from .validate import run as run_validate

__all__ = [
    "build_build_parser",
    "run_build",
    "build_skeleton_parser",
    "run_skeleton",
    "build_optimize_parser",
    "run_optimize",
    "build_preflight_parser",
    "run_preflight",
    "build_validate_parser",
    "run_validate",
]
