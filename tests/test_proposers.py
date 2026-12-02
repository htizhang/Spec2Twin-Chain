from __future__ import annotations

from spec2twin.codex import CodexConfig
from spec2twin.proposers import CodexProposer, ExpertProposer, RandomProposer


def test_expert_returns_one_configured_batch_per_iteration() -> None:
    proposer = ExpertProposer(
        (
            ({"family": "a"}, {"family": "b"}),
            ({"family": "c"}, {"family": "d"}),
        )
    )

    first = proposer.propose(
        iteration=1,
        count=2,
        request="request",
        space_description={},
        feedback=None,
    )
    second = proposer.propose(
        iteration=2,
        count=2,
        request="request",
        space_description={},
        feedback=None,
    )

    assert first.candidates == ({"family": "a"}, {"family": "b"})
    assert second.candidates == ({"family": "c"}, {"family": "d"})
    assert not first.llm_call


def test_random_samples_without_replacement_and_preserves_bounds() -> None:
    space = (
        {"family": "a", "bounds": {"x": [0.0, 1.0]}},
        {"family": "b", "bounds": {"x": [0.0, 1.0]}},
        {"family": "c", "bounds": {"x": [0.0, 1.0]}},
    )
    proposer = RandomProposer(space, seed=9)

    first = proposer.propose(
        iteration=1,
        count=2,
        request="request",
        space_description={},
        feedback=None,
    )
    second = proposer.propose(
        iteration=2,
        count=1,
        request="request",
        space_description={},
        feedback=None,
    )

    candidates = (*first.candidates, *second.candidates)
    assert len({candidate["family"] for candidate in candidates}) == 3
    assert all(candidate["bounds"] == {"x": [0.0, 1.0]} for candidate in candidates)


def test_codex_proposer_rejects_the_wrong_candidate_count(tmp_path) -> None:
    executable = tmp_path / "codex"
    executable.write_text(
        "#!/usr/bin/env python3\n"
        "import pathlib, sys\n"
        "args = sys.argv[1:]\n"
        "pathlib.Path(args[args.index('-o') + 1]).write_text"
        '(\'{"candidates": [{"family": "one"}]}\')\n',
        encoding="utf-8",
    )
    executable.chmod(0o755)
    proposer = CodexProposer(
        CodexConfig("model", "low", None, 1.0),
        {"type": "object"},
        executable=str(executable),
    )

    call = proposer.propose(
        iteration=1,
        count=2,
        request="request",
        space_description={"families": ["one"]},
        feedback=None,
    )

    assert call.candidates == ()
    assert call.llm_call
    assert call.error == "codex returned 1 candidates; expected 2"
