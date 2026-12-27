"""Unit tests for PyInstaller sidecar bundler configuration and secret safety."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from scripts.build_sidecar import build_pyinstaller_args, find_bundled_secrets


def test_build_pyinstaller_args_uses_d_paths_collects_packages_and_excludes_secrets(
    tmp_path: Path,
):
    repo_root = tmp_path / "repo"
    (repo_root / "config").mkdir(parents=True)
    (repo_root / "models").mkdir(parents=True)
    (repo_root / "src" / "chiron" / "api").mkdir(parents=True)
    (repo_root / "src" / "chiron" / "api" / "__main__.py").write_text("", encoding="utf-8")
    (repo_root / "config" / "chiron_thresholds.yaml").write_text("{}", encoding="utf-8")
    (repo_root / "models" / "face_landmarker.task").write_bytes(b"task")
    # Secret files at repo root MUST never enter PyInstaller --add-data
    (repo_root / ".env").write_text("SECRET=1", encoding="utf-8")
    (repo_root / "manus-firebase-adminsdk.json").write_text("{}", encoding="utf-8")

    dist_dir = tmp_path / "dist-sidecar"
    work_dir = tmp_path / ".build-cache" / "work"
    spec_dir = tmp_path / ".build-cache" / "spec"

    args = build_pyinstaller_args(
        repo_root=repo_root,
        dist_dir=dist_dir,
        work_dir=work_dir,
        spec_dir=spec_dir,
    )

    assert "--onedir" in args
    assert "--noconfirm" in args
    assert "--clean" in args
    assert "chiron-sidecar" in args
    assert str(dist_dir) in args
    assert str(work_dir) in args
    assert str(spec_dir) in args

    joined = " ".join(args)
    assert "mediapipe" in joined
    assert "sklearn" in joined
    assert "uvicorn" in joined
    assert "fastapi" in joined
    assert "firebase_admin" in joined

    add_data_vals = [args[i + 1] for i, tok in enumerate(args) if tok == "--add-data"]
    assert f"{repo_root / 'config'}{os.pathsep}config" in add_data_vals
    assert f"{repo_root / 'models'}{os.pathsep}models" in add_data_vals
    for entry in add_data_vals:
        assert ".env" not in entry.lower()
        assert "firebase-adminsdk" not in entry.lower()

    # Placing credentials inside config/ or models/ MUST fail loudly
    (repo_root / "config" / "manus-firebase-adminsdk.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="Refusing to bundle sensitive"):
        build_pyinstaller_args(
            repo_root=repo_root,
            dist_dir=dist_dir,
            work_dir=work_dir,
            spec_dir=spec_dir,
        )


def test_find_bundled_secrets_flags_env_or_service_account_files(tmp_path: Path):
    bundle_dir = tmp_path / "dist-sidecar" / "chiron-sidecar"
    (bundle_dir / "_internal" / "config").mkdir(parents=True)
    (bundle_dir / "_internal" / "config" / "chiron_thresholds.yaml").write_text(
        "{}", encoding="utf-8"
    )
    assert find_bundled_secrets(bundle_dir) == []

    secret_env = bundle_dir / "_internal" / ".env"
    secret_env.write_text("KEY=VAL", encoding="utf-8")
    secret_json = bundle_dir / "_internal" / "config" / "manus-firebase-adminsdk.json"
    secret_json.write_text("{}", encoding="utf-8")
    service_key = bundle_dir / "_internal" / "serviceAccountKey.json"
    service_key.write_text("{}", encoding="utf-8")

    found = find_bundled_secrets(bundle_dir)
    assert len(found) == 3
