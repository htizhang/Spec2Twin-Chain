from __future__ import annotations

import dt_builder_backend.catalog as catalog_module
from dt_builder_backend.blockchain_components.definitions import catalog as compat_catalog
from dt_builder_backend.catalog.loader import ProfileLoader, merge_profile_with_config


def test_profile_loader_reads_current_profile_shape() -> None:
    profile = ProfileLoader().load_profile("evm-pos")

    assert profile.name == "evm-pos"
    assert profile.component_overrides["consensus"]["type"] == "proof_of_stake"
    assert profile.component_overrides["execution"]["engine"] == "evm"
    assert "consensus" in profile.enabled_components
    assert "execution" in profile.enabled_components
    assert profile.is_component_enabled("consensus") is True
    assert profile.is_component_enabled("execution") is True


def test_profile_loader_is_not_reexported_from_canonical_catalog_surface() -> None:
    assert "ProfileLoader" not in catalog_module.__all__
    assert "get_profile_loader" not in catalog_module.__all__
    assert not hasattr(catalog_module, "ProfileLoader")
    assert not hasattr(catalog_module, "get_profile_loader")


def test_profile_loader_is_not_reexported_from_compat_catalog_surface() -> None:
    assert "ProfileLoader" not in compat_catalog.__all__
    assert not hasattr(compat_catalog, "ProfileLoader")


def test_profile_loader_merge_helpers_fail_with_explicit_deprecation_message() -> None:
    loader = ProfileLoader()

    for call in (
        lambda: loader.merge_profile_with_config("evm-pos", {}),
        lambda: merge_profile_with_config("evm-pos", {}),
    ):
        try:
            call()
        except NotImplementedError as exc:
            assert (
                str(exc)
                == "profile_loader_merge_helper_removed_use_canonical_dt_contract_path"
            )
        else:
            raise AssertionError("expected explicit deprecation error")
