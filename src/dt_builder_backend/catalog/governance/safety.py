"""Safety policy primitives for custom synthesized components."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ComponentSafetyPolicy:
    """Static and dynamic safety constraints for synthesized handlers."""

    allowed_import_roots: tuple[str, ...] = ("random", "math", "collections", "typing")
    forbidden_name_calls: tuple[str, ...] = (
        "open",
        "exec",
        "eval",
        "compile",
        "__import__",
        "input",
    )
    forbidden_attribute_roots: tuple[str, ...] = (
        "os",
        "sys",
        "subprocess",
        "pathlib",
        "socket",
        "requests",
        "httpx",
        "shutil",
        "builtins",
    )
    max_collection_size: int = 4096
    dry_run_ticks: int = 10
    enforce_nonnegative_for_tokens: tuple[str, ...] = (
        "balance",
        "amount",
        "total",
        "stake",
    )
