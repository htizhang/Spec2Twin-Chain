from __future__ import annotations

from pathlib import Path
import sys


def _ensure_path(path: Path) -> None:
    text = str(path.resolve())
    if text not in sys.path:
        sys.path.insert(0, text)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
_ensure_path(PROJECT_ROOT / "src")
