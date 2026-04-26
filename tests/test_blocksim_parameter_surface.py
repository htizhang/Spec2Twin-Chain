from __future__ import annotations

import json
from pathlib import Path

from dt_builder_backend.catalog.reference_skills import get_reference_skill
from dt_builder_backend.packages.authoring_contracts import compile_skeleton_authoring_contract

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_reference_skill_evm_pow_exposes_part1_parameter_surface() -> None:
    skill = get_reference_skill('evm_pow')
    assert {
        'block_interval_sec',
        'pow_hash_rate',
        'pow_difficulty',
        'block_gas_limit',
        'base_tx_per_tick',
        'mempool_max_size',
        'network_latency_ms',
        'fee_per_tx',
        'gas_per_tx',
    }.issubset(set(skill.default_parameter_bounds.keys()))
    assert skill.default_parameter_bounds['network_latency_ms'][1] >= 6000.0


def test_compile_skeleton_authoring_contract_accepts_part1_requested_bounds() -> None:
    contract = compile_skeleton_authoring_contract(
        chain_profile='evm_pow',
        compatibility_lane=True,
        parameter_bounds={
            'block_interval_sec': [10.0, 16.0],
            'base_tx_per_tick': [150.0, 320.0],
            'mempool_max_size': [2048.0, 8192.0],
            'network_latency_ms': [3000.0, 9000.0],
            'fee_per_tx': [1000.0, 1000000.0],
            'gas_per_tx': [21000.0, 500000.0],
            'block_gas_limit': [6000000.0, 12000000.0],
        },
    )
    surface = contract.effective_parameter_surface.parameter_bounds
    assert surface['network_latency_ms'] == (3000.0, 9000.0)
    assert surface['fee_per_tx'] == (1000.0, 1000000.0)
    assert surface['gas_per_tx'] == (21000.0, 500000.0)
    assert surface['block_gas_limit'] == (6000000.0, 12000000.0)


def test_family_seed_and_profile_capture_part1_latency_expectation() -> None:
    seed = json.loads((PROJECT_ROOT / 'app_bundle/seeds/family-evm-pow.json').read_text(encoding='utf-8'))
    bundled_seed = json.loads((PROJECT_ROOT / 'src/dt_builder_backend/_bundled_app_bundle/seeds/family-evm-pow.json').read_text(encoding='utf-8'))
    profile = json.loads((PROJECT_ROOT / 'src/dt_builder_backend/catalog/profiles/evm_pow.json').read_text(encoding='utf-8'))

    assert seed['draft_seed']['parameter_bounds']['network_latency_ms'] == [3000.0, 9000.0]
    assert bundled_seed['draft_seed']['parameter_bounds']['network_latency_ms'] == [3000.0, 9000.0]
    assert 'fee_market' in seed['draft_seed']['enabled_modules']
    assert 'fee_market' in bundled_seed['draft_seed']['enabled_modules']
    assert profile['parameter_overrides']['network']['latency_ms'] == 6000
