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
    assert actual_paths == set(expected)
    for relative, digest in expected.items():
        content = (ROOT / relative).read_bytes()
        assert hashlib.sha256(content).hexdigest() == digest
