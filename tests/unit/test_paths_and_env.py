"""Unit tests for frozen/dev resource root and userData .env resolution."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from chiron.core.paths import load_runtime_dotenv, resolve_resource_root


def test_resolve_resource_root_prefers_env_then_meipass_then_repo(
    monkeypatch, tmp_path: Path
):
    env_dir = tmp_path / "env_res"
    meipass_dir = tmp_path / "meipass_res"
    env_dir.mkdir()
    meipass_dir.mkdir()

    monkeypatch.setenv("CHIRON_RESOURCE_ROOT", str(env_dir))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass_dir), raising=False)
    assert resolve_resource_root() == env_dir.resolve()

    monkeypatch.delenv("CHIRON_RESOURCE_ROOT")
    assert resolve_resource_root() == meipass_dir.resolve()

    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    repo_root = resolve_resource_root()
    assert (repo_root / "config" / "chiron_thresholds.yaml").exists()


def test_load_runtime_dotenv_prefers_first_existing_dir_and_resolves_relative_cred(
    monkeypatch, tmp_path: Path
):
    user_dir = tmp_path / "userData"
    res_dir = tmp_path / "resources"
    user_dir.mkdir()
    res_dir.mkdir()

    user_key = user_dir / "user-sa.json"
    user_key.write_text('{"type":"service_account"}', encoding="utf-8")
    res_key = res_dir / "res-sa.json"
    res_key.write_text('{"type":"service_account"}', encoding="utf-8")

    (user_dir / ".env").write_text(
        "FIREBASE_PROJECT_ID=proj-user\nGOOGLE_APPLICATION_CREDENTIALS=user-sa.json\n",
        encoding="utf-8",
    )
    (res_dir / ".env").write_text(
        "FIREBASE_PROJECT_ID=proj-res\nGOOGLE_APPLICATION_CREDENTIALS=res-sa.json\n",
        encoding="utf-8",
    )

    monkeypatch.delenv("FIREBASE_PROJECT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)

    loaded_from = load_runtime_dotenv([user_dir, res_dir])
    assert loaded_from == user_dir.resolve()
    assert os.environ["FIREBASE_PROJECT_ID"] == "proj-user"
    assert Path(os.environ["GOOGLE_APPLICATION_CREDENTIALS"]) == user_key.resolve()


def test_load_runtime_dotenv_falls_back_to_second_dir_and_server_handles_empty_db_env(
    monkeypatch, tmp_path: Path
):
    first_dir = tmp_path / "empty_user_dir"
    second_dir = tmp_path / "res_dir"
    first_dir.mkdir()
    second_dir.mkdir()
    (second_dir / ".env").write_text("CHIRON_TEST_FALLBACK=from_second\n", encoding="utf-8")

    monkeypatch.delenv("CHIRON_TEST_FALLBACK", raising=False)
    loaded_from = load_runtime_dotenv([first_dir, second_dir])
    assert loaded_from == second_dir.resolve()
    assert os.environ["CHIRON_TEST_FALLBACK"] == "from_second"

    # Empty CHIRON_DB_PATH="" must fall back cleanly instead of becoming Path("")
    from chiron.api.__main__ import build_arg_parser
    from chiron.core.paths import resolve_default_db_path

    parser = build_arg_parser()
    parsed = parser.parse_args([])
    assert parsed.mode is None

    monkeypatch.setenv("CHIRON_DB_PATH", "   ")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    db_path = resolve_default_db_path(tmp_path / "_internal")
    assert db_path != Path("")
    assert (tmp_path / "_internal") not in db_path.parents
    assert db_path.name == "chiron_local.db"
