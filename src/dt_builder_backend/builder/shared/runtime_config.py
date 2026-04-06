"""Shared builder runtime configuration helpers."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dt_builder_backend.catalog.defaults import DEFAULT_CHAIN_PROFILE


@dataclass(frozen=True)
class Stage1RuntimeConfig:
    """Runtime settings used by Stage-1 setup orchestration."""

    use_llm: bool = False
    llm_provider: str = "mock"
    mcp_disable: bool = True
    output_dir: Path = Path("experiments") / "reports"
    default_chain_profile: str = DEFAULT_CHAIN_PROFILE
    stage1_max_retries: int = 5


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, minimum: int = 0) -> int:
    raw = os.getenv(name)
    if raw is None:
        return max(default, minimum)
    try:
        value = int(raw.strip())
    except (TypeError, ValueError):
        return max(default, minimum)
    return max(value, minimum)


def load_stage1_runtime_config() -> Stage1RuntimeConfig:
    """Load config from environment variables."""
    output_dir = Path(os.getenv("DT_ENGINE_OUTPUT_DIR", "experiments/reports"))
    return Stage1RuntimeConfig(
        use_llm=_env_bool("DT_ENGINE_USE_LLM", False),
        llm_provider=os.getenv("DT_ENGINE_LLM_PROVIDER", "mock"),
        mcp_disable=_env_bool("DT_ENGINE_MCP_DISABLE", True),
        output_dir=output_dir,
        default_chain_profile=os.getenv(
            "DT_ENGINE_CHAIN_PROFILE", DEFAULT_CHAIN_PROFILE
        ),
        stage1_max_retries=_env_int("DT_ENGINE_STAGE1_MAX_RETRIES", 5, minimum=0),
    )


__all__ = ["Stage1RuntimeConfig", "load_stage1_runtime_config"]
