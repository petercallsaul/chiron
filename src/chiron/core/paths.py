"""Resource root, writable DB path, and `.env` discovery for dev and packaged builds."""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from pathlib import Path

from dotenv import load_dotenv


def resolve_resource_root() -> Path:
    """Resolve the read-only resource root containing `config/` and `models/`.

    Priority:
    1. `CHIRON_RESOURCE_ROOT` environment override (used by packaged Electron shell).
    2. PyInstaller bundle directory (`sys._MEIPASS` when frozen).
    3. Repository root in local source checkouts.
    """
    env_root = os.getenv("CHIRON_RESOURCE_ROOT", "").strip()
    if env_root:
        return Path(env_root).resolve()
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        return Path(str(meipass)).resolve()
    return Path(__file__).resolve().parents[3]


def resolve_default_db_path(resource_root: Path) -> Path:
    """Resolve a writable SQLite DB path for dev checkouts and frozen binaries."""
    env_db = os.getenv("CHIRON_DB_PATH", "").strip()
    if env_db:
        return Path(env_db)
    if getattr(sys, "frozen", False):
        if os.name == "nt":
            base = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "Chiron"
        else:
            base = Path(os.getenv("XDG_DATA_HOME") or (Path.home() / ".local" / "share")) / "chiron"
        return base / "chiron_local.db"
    return resource_root / "chiron_local.db"


def load_runtime_dotenv(
    search_dirs: Sequence[Path],
    *,
    override: bool = False,
) -> Path | None:
    """Load the first existing `.env` in `search_dirs` and resolve relative GCP credentials.

    Returns the resolved directory from which `.env` was loaded, or `None` if absent.
    """
    seen: set[Path] = set()
    for directory in search_dirs:
        resolved_dir = directory.resolve()
        if resolved_dir in seen:
            continue
        seen.add(resolved_dir)
        env_file = resolved_dir / ".env"
        if not env_file.is_file():
            continue
        load_dotenv(env_file, override=override)
        cred_val = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
        if cred_val and not Path(cred_val).is_absolute():
            for base_dir in (resolved_dir, *(d.resolve() for d in search_dirs)):
                candidate = (base_dir / cred_val).resolve()
                if candidate.exists():
                    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(candidate)
                    break
        return resolved_dir
    return None
