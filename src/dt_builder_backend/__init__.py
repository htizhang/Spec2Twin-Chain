"""Canonical digital twin engine package."""

from dt_builder_backend._paths import (
    app_bundle_layout,
    app_bundle_root,
    bundled_app_bundle_root,
    find_repo_root,
)

__all__ = [
    "__version__",
    "app_bundle_layout",
    "app_bundle_root",
    "bundled_app_bundle_root",
    "find_repo_root",
]

__version__ = "0.1.0"
