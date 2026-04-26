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
    max_source_bytes: int = 16_384
    max_ast_nodes: int = 1_500
    max_function_defs: int = 1
    forbid_while_loops: bool = True
    max_dry_run_call_count: int = 64
    max_collection_size: int = 4096
    max_runtime_keys: int = 256
    max_telemetry_collection_size: int = 64
    max_dry_run_elapsed_ms: float = 250.0
    dry_run_ticks: int = 10
    forbidden_collection_tokens: tuple[str, ...] = (
        "transaction",
        "transactions",
        "txs",
        "bundle",
        "bundles",
    )
    enforce_nonnegative_for_tokens: tuple[str, ...] = (
        "balance",
        "amount",
        "total",
        "stake",
    )
