from __future__ import annotations

import pytest


@pytest.mark.dt_live_concurrency
def test_candidate_app_server_concurrency_is_deferred_to_phase3() -> None:
    pytest.skip("wave_8b_deferred_to_phase3")
