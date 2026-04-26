"""Loader for relay-archive datasets used by Phase 10 historical comparison.

The default-CI loader path reads committed JSON or JSONL fixtures from
``paper_experiments/config/part2_mev/historical/``. Non-fixture data paths
(URLs, files outside the committed fixture directory) are gated behind
``DT_ENGINE_RUN_HISTORICAL_MEV_BOOST``; absence raises
:class:`HistoricalDataGateError`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from dt_builder_backend._paths import find_repo_root

from .dataset_schema import (
    HistoricalDataSchemaError,
    RelayArchiveRecord,
    relay_archive_record_from_payload,
)

DEFAULT_GATE_ENV_VAR = "DT_ENGINE_RUN_HISTORICAL_MEV_BOOST"


class HistoricalDataGateError(RuntimeError):
    """Raised when a non-fixture archive load is attempted without the gate env set.

    The gate-env contract: the deterministic CI path requires no env vars; only
    explicit live/external archive loads (caller passes ``require_gate=True`` or
    a non-fixture URL) require the gate. Absence triggers this error rather than
    silently falling back to network access.
    """


def default_committed_archive_root(start: str | Path | None = None) -> Path:
    """Return the canonical committed historical-fixture directory."""
    return (
        find_repo_root(start)
        / "paper_experiments"
        / "config"
        / "part2_mev"
        / "historical"
    )


def _is_inside_committed_archive_root(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def load_archive(
    path_or_url: str | Path,
    *,
    gate_env: str = DEFAULT_GATE_ENV_VAR,
    require_gate: bool = False,
    allow_unknown_fields: bool = False,
    committed_root: Path | None = None,
) -> tuple[RelayArchiveRecord, ...]:
    """Load a relay-archive dataset and return validated records.

    Parameters
    ----------
    path_or_url:
        Either a filesystem path (``.json`` or ``.jsonl``) or a URL string.
        URL strings always count as "non-fixture" data.
    gate_env:
        Environment variable that must be set to ``"1"`` (or any truthy value)
        for non-fixture data loads to proceed. Default:
        ``DT_ENGINE_RUN_HISTORICAL_MEV_BOOST``.
    require_gate:
        When ``True``, force the gate check even if ``path_or_url`` would
        otherwise be classified as committed-fixture data. Used by callers that
        only ever want gated data.
    allow_unknown_fields:
        Forwarded to :func:`relay_archive_record_from_payload`. Default
        ``False`` (strict schema).
    committed_root:
        Override the committed-fixture root used to classify "fixture vs
        non-fixture" loads. Test-only.

    Returns
    -------
    tuple[RelayArchiveRecord, ...]
        Records in file order.

    Raises
    ------
    HistoricalDataGateError
        Non-fixture data was requested but the gate env is unset/falsy.
    HistoricalDataSchemaError
        At least one record failed schema validation.
    FileNotFoundError
        The local file does not exist.
    """
    is_url = isinstance(path_or_url, str) and (
        path_or_url.startswith("http://") or path_or_url.startswith("https://")
    )

    if is_url:
        is_fixture = False
    else:
        path = Path(path_or_url).resolve()
        root = (committed_root or default_committed_archive_root()).resolve()
        is_fixture = _is_inside_committed_archive_root(path, root)

    needs_gate = require_gate or not is_fixture
    if needs_gate:
        gate_value = os.environ.get(gate_env, "")
        if not gate_value or gate_value.lower() in {"0", "false", "no", ""}:
            raise HistoricalDataGateError(
                f"non-fixture relay-archive load requires env {gate_env}=1; "
                f"path_or_url={path_or_url!r}, is_fixture={is_fixture}"
            )
        if is_url:
            raise HistoricalDataGateError(
                f"live relay-archive URL fetch is not implemented in the default "
                f"CI loader; downstream operators must wire in their own credentialed "
                f"client when {gate_env}=1. URL: {path_or_url}"
            )

    path = Path(path_or_url)
    if not path.is_file():
        raise FileNotFoundError(f"relay archive file not found: {path}")

    records: list[RelayArchiveRecord] = []
    suffix = path.suffix.lower()
    if suffix == ".jsonl":
        with path.open("r", encoding="utf-8") as handle:
            for line_no, raw_line in enumerate(handle, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise HistoricalDataSchemaError(
                        f"{path}:{line_no}: malformed JSON line: {exc}"
                    ) from exc
                records.append(
                    relay_archive_record_from_payload(
                        payload, allow_unknown_fields=allow_unknown_fields
                    )
                )
    elif suffix == ".json":
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if isinstance(payload, dict) and "records" in payload:
            payload_records = payload["records"]
        elif isinstance(payload, list):
            payload_records = payload
        else:
            raise HistoricalDataSchemaError(
                f"{path}: top-level JSON must be a list of records or "
                "an object with a 'records' array"
            )
        for index, raw_record in enumerate(payload_records):
            try:
                records.append(
                    relay_archive_record_from_payload(
                        raw_record, allow_unknown_fields=allow_unknown_fields
                    )
                )
            except HistoricalDataSchemaError as exc:
                raise HistoricalDataSchemaError(
                    f"{path}[{index}]: {exc}"
                ) from exc
    else:
        raise HistoricalDataSchemaError(
            f"{path}: unsupported archive suffix '{suffix}' (expected .json or .jsonl)"
        )

    return tuple(records)


def load_committed_fixture_pack(
    *,
    pack_subdir: str = "default",
    committed_root: Path | None = None,
) -> tuple[RelayArchiveRecord, ...]:
    """Load all ``.json``/``.jsonl`` files from a committed fixture pack subdirectory.

    The deterministic-CI default. Iterates files in stable sorted order so
    output is reproducible across platforms.
    """
    root = committed_root or default_committed_archive_root()
    pack_dir = root / pack_subdir
    if not pack_dir.is_dir():
        raise FileNotFoundError(
            f"committed historical fixture pack not found: {pack_dir}"
        )
    archive_files = sorted(
        (
            p
            for p in pack_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".json", ".jsonl"}
        ),
        key=lambda p: p.name,
    )
    if not archive_files:
        raise FileNotFoundError(
            f"committed historical fixture pack {pack_dir} contains no archive files"
        )
    accumulated: list[RelayArchiveRecord] = []
    for archive_file in archive_files:
        accumulated.extend(load_archive(archive_file, committed_root=root))
    return tuple(accumulated)


__all__ = [
    "DEFAULT_GATE_ENV_VAR",
    "HistoricalDataGateError",
    "default_committed_archive_root",
    "load_archive",
    "load_committed_fixture_pack",
]
