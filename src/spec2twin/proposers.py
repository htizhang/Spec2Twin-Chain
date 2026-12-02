"""Expert, random, and Codex upper-level proposers."""

from __future__ import annotations

import json
import random
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from spec2twin.codex import CodexConfig, CodexUsage, run_codex
from spec2twin.tasks.interface import JsonValue


@dataclass(frozen=True, slots=True)
class ProposalCall:
    candidates: tuple[JsonValue, ...]
    usage: CodexUsage | None
    error: str | None
    seconds: float
    llm_call: bool


class Proposer(Protocol):
    def propose(
        self,
        *,
        iteration: int,
        count: int,
        request: str,
        space_description: Mapping[str, JsonValue],
        feedback: Mapping[str, JsonValue] | None,
    ) -> ProposalCall: ...


class ExpertProposer:
    """Replay explicit candidate batches without adding fallback behavior."""

    def __init__(self, batches: Sequence[Sequence[JsonValue]]) -> None:
        self._batches = tuple(tuple(batch) for batch in batches)

    def propose(
        self,
        *,
        iteration: int,
        count: int,
        request: str,
        space_description: Mapping[str, JsonValue],
        feedback: Mapping[str, JsonValue] | None,
    ) -> ProposalCall:
        del request, space_description, feedback
        started = time.perf_counter()
        if iteration < 1 or iteration > len(self._batches):
            error = f"no expert batch configured for iteration {iteration}"
            return ProposalCall((), None, error, time.perf_counter() - started, False)
        batch = self._batches[iteration - 1]
        if len(batch) != count:
            error = (
                f"expert batch {iteration} has {len(batch)} candidates; "
                f"expected {count}"
            )
            return ProposalCall((), None, error, time.perf_counter() - started, False)
        return ProposalCall(
            batch,
            None,
            None,
            time.perf_counter() - started,
            False,
        )


class RandomProposer:
    """Sample the task's finite architecture space without replacement."""

    def __init__(
        self,
        finite_space: Sequence[Mapping[str, JsonValue]],
        *,
        seed: int,
    ) -> None:
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise TypeError("random proposer seed must be an integer")
        canonical = [json.dumps(item, sort_keys=True) for item in finite_space]
        if not finite_space or len(set(canonical)) != len(canonical):
            raise ValueError("finite space must contain unique candidates")
        self._remaining = [dict(item) for item in finite_space]
        self._rng = random.Random(seed)

    def propose(
        self,
        *,
        iteration: int,
        count: int,
        request: str,
        space_description: Mapping[str, JsonValue],
        feedback: Mapping[str, JsonValue] | None,
    ) -> ProposalCall:
        del iteration, request, space_description, feedback
        started = time.perf_counter()
        if count > len(self._remaining):
            error = (
                f"random proposer has {len(self._remaining)} candidates left; "
                f"requested {count}"
            )
            return ProposalCall((), None, error, time.perf_counter() - started, False)
        selected_indices = self._rng.sample(range(len(self._remaining)), count)
        selected = tuple(self._remaining[index] for index in selected_indices)
        for index in sorted(selected_indices, reverse=True):
            del self._remaining[index]
        return ProposalCall(
            selected,
            None,
            None,
            time.perf_counter() - started,
            False,
        )


class CodexProposer:
    """Build one four-part prompt and make one Codex call per iteration."""

    def __init__(
        self,
        config: CodexConfig,
        candidate_schema: Mapping[str, JsonValue],
        *,
        executable: str,
    ) -> None:
        self._config = config
        self._candidate_schema = dict(candidate_schema)
        self._executable = executable

    def propose(
        self,
        *,
        iteration: int,
        count: int,
        request: str,
        space_description: Mapping[str, JsonValue],
        feedback: Mapping[str, JsonValue] | None,
    ) -> ProposalCall:
        del iteration
        prompt = "\n\n".join(
            (
                f"Request:\n{request}",
                "Architecture space:\n" + json.dumps(space_description, sort_keys=True),
                "Feedback:\n" + json.dumps(feedback, sort_keys=True),
                f"Return exactly {count} candidates matching the output schema.",
            )
        )
        schema = {
            "type": "object",
            "properties": {
                "candidates": {
                    "type": "array",
                    "items": self._candidate_schema,
                    "minItems": count,
                    "maxItems": count,
                }
            },
            "required": ["candidates"],
            "additionalProperties": False,
        }
        result = run_codex(
            prompt,
            schema,
            self._config,
            executable=self._executable,
        )
        if result.error is not None:
            return ProposalCall((), result.usage, result.error, result.seconds, True)
        raw_candidates = result.output.get("candidates") if result.output else None
        if not isinstance(raw_candidates, list):
            error = "codex output candidates must be an array"
            return ProposalCall((), result.usage, error, result.seconds, True)
        if len(raw_candidates) != count:
            error = f"codex returned {len(raw_candidates)} candidates; expected {count}"
            return ProposalCall((), result.usage, error, result.seconds, True)
        if any(not isinstance(candidate, Mapping) for candidate in raw_candidates):
            error = "each codex candidate must be an object"
            return ProposalCall((), result.usage, error, result.seconds, True)
        return ProposalCall(
            tuple(dict(candidate) for candidate in raw_candidates),
            result.usage,
            None,
            result.seconds,
            True,
        )


__all__ = [
    "CodexProposer",
    "ExpertProposer",
    "Proposer",
    "ProposalCall",
    "RandomProposer",
]
