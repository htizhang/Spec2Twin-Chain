from __future__ import annotations

from pathlib import Path

import dt_builder_backend.packages.preflight as preflight_module


def _bundle_layout(root: Path) -> dict[str, Path]:
    return {
        "root": root,
        "skills": root / "skills",
        "settings": root / "settings",
        "policies": root / "policies",
        "manifests": root / "manifests",
        "seeds": root / "seeds",
        "codex": root / "codex",
    }


def _patch_preflight_basics(monkeypatch) -> None:
    monkeypatch.setattr(
        preflight_module,
        "_detect_worker_auth",
        lambda worker: ("available", ["env:CODEX_API_KEY"]),
    )
    monkeypatch.setattr(
        preflight_module.shutil,
        "which",
        lambda worker: f"/usr/bin/{worker}",
    )
    monkeypatch.setattr(
        preflight_module,
        "resolve_worker_settings_report",
        lambda *args, **kwargs: {
            "settings_source": "defaults",
            "settings_applied": False,
            "effective_worker_settings": {},
        },
    )
    monkeypatch.setattr(
        preflight_module,
        "build_runtime_capability_summary",
        lambda **kwargs: {},
    )
    monkeypatch.setattr(
        preflight_module,
        "resolve_backend_request",
        lambda **kwargs: {},
    )
    monkeypatch.setattr(
        preflight_module,
        "unsupported_backend_failure",
        lambda resolution: None,
    )


def test_run_preflight_reports_bundle_drift_when_both_roots_exist(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "app_bundle"
    bundled_root = tmp_path / "_bundled_app_bundle"
    for path in _bundle_layout(repo_root).values():
        path.mkdir(parents=True, exist_ok=True)
    for path in _bundle_layout(bundled_root).values():
        path.mkdir(parents=True, exist_ok=True)

    _patch_preflight_basics(monkeypatch)
    monkeypatch.setattr(
        preflight_module,
        "app_bundle_layout",
        lambda: _bundle_layout(repo_root),
    )
    monkeypatch.setattr(
        preflight_module,
        "app_bundle_roots",
        lambda: {
            "canonical": repo_root,
            "repo": repo_root,
            "bundled": bundled_root,
        },
    )
    monkeypatch.setattr(
        preflight_module,
        "compare_bundle_roots",
        lambda repo, bundled: {
            "in_sync": False,
            "missing_in_bundled": ["seeds/family-bitcoin.json"],
            "extra_in_bundled": [],
            "different_files": ["skills/example/SKILL.md"],
            "repo_file_count": 10,
            "bundled_file_count": 8,
        },
    )

    report = preflight_module.run_preflight()

    assert report["ok"] is False
    assert "bundle_integrity_failed" in report["failures"]
    assert report["bundle"]["comparison_performed"] is True
    assert report["bundle"]["missing_in_bundled"] == ["seeds/family-bitcoin.json"]
    assert report["bundle"]["different_files"] == ["skills/example/SKILL.md"]


def test_run_preflight_skips_bundle_comparison_when_only_repo_bundle_exists(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "app_bundle"
    for path in _bundle_layout(repo_root).values():
        path.mkdir(parents=True, exist_ok=True)

    _patch_preflight_basics(monkeypatch)
    monkeypatch.setattr(
        preflight_module,
        "app_bundle_layout",
        lambda: _bundle_layout(repo_root),
    )
    monkeypatch.setattr(
        preflight_module,
        "app_bundle_roots",
        lambda: {
            "canonical": repo_root,
            "repo": repo_root,
            "bundled": None,
        },
    )
    monkeypatch.setattr(
        preflight_module,
        "compare_bundle_roots",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("should not compare")),
    )

    report = preflight_module.run_preflight()

    assert report["ok"] is True
    assert report["bundle"]["comparison_performed"] is False
    assert report["bundle"]["bundled_root"] is None


def test_run_preflight_flags_missing_bundle_entries(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "app_bundle"
    layout = _bundle_layout(repo_root)
    for key, path in layout.items():
        if key == "seeds":
            continue
        path.mkdir(parents=True, exist_ok=True)

    _patch_preflight_basics(monkeypatch)
    monkeypatch.setattr(preflight_module, "app_bundle_layout", lambda: layout)
    monkeypatch.setattr(
        preflight_module,
        "app_bundle_roots",
        lambda: {
            "canonical": repo_root,
            "repo": repo_root,
            "bundled": None,
        },
    )

    report = preflight_module.run_preflight()

    assert report["ok"] is False
    assert "bundle_integrity_failed" in report["failures"]
    assert "seeds" in report["bundle"]["missing_entries"]
