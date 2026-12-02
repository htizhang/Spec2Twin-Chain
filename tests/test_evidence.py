import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _json(path: Path) -> dict[str, object]:
    with path.open(encoding="utf-8") as stream:
        value = json.load(stream)
    assert isinstance(value, dict)
    return value


def test_kept_results_are_byte_identical() -> None:
    expected = _json(ROOT / "tests/data/result_hashes.json")
    actual_paths = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "experiments").glob("**/results/*")
        if path.is_file()
    }
    actual_paths.update(
        {
            "experiments/part2_summary_results.json",
            "experiments/part2_summary_results.txt",
        }
    )
    assert actual_paths == set(expected)
    for relative, digest in expected.items():
        content = (ROOT / relative).read_bytes()
        assert hashlib.sha256(content).hexdigest() == digest


def test_calibration_evidence_matches_committed_result() -> None:
    directory = ROOT / "experiments/part1_calibration"
    evidence = _json(directory / "evidence.json")
    result = _json(directory / "results/expected_results.json")
    comparison = result["kpi_comparison"]
    assert isinstance(comparison, list)
    expected_kpis = {
        row["kpi"]: row["blocksim"] for row in comparison if isinstance(row, dict)
    }
    assert evidence["kpis"] == expected_kpis
    horizon = evidence["horizon"]
    assert isinstance(horizon, dict)
    assert horizon["emitted_blocks"] == result["duration_ticks"]
    # The committed result does not record the BlockSim seed or simulated time.
    assert evidence["seed"] is None
    assert horizon["simulation_seconds"] is None
