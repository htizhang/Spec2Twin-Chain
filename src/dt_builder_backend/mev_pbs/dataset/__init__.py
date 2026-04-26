"""Phase 10 historical relay-archive dataset module for MEV/PBS comparison.

Default-CI behavior: committed JSON/JSONL archive-shaped fixtures load deterministically
without network access. Non-fixture data paths are gated behind
``DT_ENGINE_RUN_HISTORICAL_MEV_BOOST``; absence raises :class:`HistoricalDataGateError`.

The module is opt-in: importing it does not change Phase 6 deterministic behavior.
"""

from .dataset_schema import (
    RELAY_ARCHIVE_SCHEMA_VERSION,
    HistoricalDataSchemaError,
    RelayArchiveRecord,
    relay_archive_record_from_payload,
    relay_archive_record_json_schema,
)
from .historical_comparison import (
    HistoricalComparisonError,
    HistoricalComparisonReport,
    PerSlotDelta,
    compare_to_historical,
    default_deterministic_smoke_result_root,
)
from .relay_archive_loader import (
    HistoricalDataGateError,
    default_committed_archive_root,
    load_archive,
    load_committed_fixture_pack,
)

__all__ = [
    "HistoricalComparisonError",
    "HistoricalComparisonReport",
    "HistoricalDataGateError",
    "HistoricalDataSchemaError",
    "PerSlotDelta",
    "RELAY_ARCHIVE_SCHEMA_VERSION",
    "RelayArchiveRecord",
    "compare_to_historical",
    "default_committed_archive_root",
    "default_deterministic_smoke_result_root",
    "load_archive",
    "load_committed_fixture_pack",
    "relay_archive_record_from_payload",
    "relay_archive_record_json_schema",
]
