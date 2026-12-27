"""Build self-contained Windows PyInstaller sidecar (`dist-sidecar/chiron-sidecar/`)."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

COLLECT_ALL_PACKAGES = (
    "mediapipe",
    "cv2",
    "uvicorn",
    "firebase_admin",
    "sklearn",
)

COLLECT_SUBMODULES_PACKAGES = (
    "chiron",
    "fastapi",
    "starlette",
    "pydantic",
    "anyio",
    "scipy.signal",
    "joblib",
    "google.cloud.firestore",
    "google.auth",
    "google.api_core",
    "dotenv",
    "yaml",
)

HIDDEN_IMPORTS = (
    "chiron.api.server",
    "chiron.api.__main__",
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.protocols.websockets.websockets_impl",
    "uvicorn.lifespan.on",
    "sklearn.ensemble._hist_gradient_boosting.gradient_boosting",
)


def find_bundled_secrets(root_dir: Path) -> list[Path]:
    """Scan a bundle directory for accidentally copied `.env` or credential files."""
    if not root_dir.exists():
        return []
    found: list[Path] = []
    seen: set[Path] = set()
    for path in root_dir.rglob("*"):
        if not path.is_file():
            continue
        lower = path.name.lower()
        is_secret = (
            lower == ".env"
            or lower.startswith(".env.")
            or lower == "serviceaccountkey.json"
            or ("firebase-adminsdk" in lower and lower.endswith(".json"))
        )
        if is_secret and path.resolve() not in seen:
            seen.add(path.resolve())
            found.append(path)
    return sorted(found)


def build_pyinstaller_args(
    *,
    repo_root: Path,
    dist_dir: Path,
    work_dir: Path,
    spec_dir: Path,
    name: str = "chiron-sidecar",
) -> list[str]:
    """Construct reproducible PyInstaller CLI flags keeping all caches/artifacts on D:."""
    entrypoint = repo_root / "src" / "chiron" / "api" / "__main__.py"
    src_dir = repo_root / "src"
    config_dir = repo_root / "config"
    models_dir = repo_root / "models"

    if not entrypoint.is_file():
        raise FileNotFoundError(f"Missing sidecar entrypoint: {entrypoint}")
    if not config_dir.is_dir():
        raise FileNotFoundError(f"Missing config directory: {config_dir}")
    if not models_dir.is_dir():
        raise FileNotFoundError(f"Missing models directory: {models_dir}")

    for asset_dir in (config_dir, models_dir):
        leaked = find_bundled_secrets(asset_dir)
        if leaked:
            raise RuntimeError(f"Refusing to bundle sensitive file(s) in {asset_dir}: {leaked}")

    args: list[str] = [
        "--onedir",
        "--noconfirm",
        "--clean",
        "--name",
        name,
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(spec_dir),
        "--paths",
        str(src_dir),
        "--add-data",
        f"{config_dir}{os.pathsep}config",
        "--add-data",
        f"{models_dir}{os.pathsep}models",
    ]
    for pkg in COLLECT_ALL_PACKAGES:
        args.extend(["--collect-all", pkg])
    for pkg in COLLECT_SUBMODULES_PACKAGES:
        args.extend(["--collect-submodules", pkg])
    for imp in HIDDEN_IMPORTS:
        args.extend(["--hidden-import", imp])
    args.append(str(entrypoint))
    return args


def build_sidecar(repo_root: Path | None = None) -> Path:
    """Freeze the Python sidecar into `dist-sidecar/chiron-sidecar/chiron-sidecar.exe`."""
    root = (repo_root or Path(__file__).resolve().parents[1]).resolve()
    cache_root = root / ".build-cache"
    dist_dir = root / "dist-sidecar"
    work_dir = cache_root / "pyinstaller-work"
    spec_dir = cache_root / "pyinstaller-spec"
    tmp_dir = cache_root / "tmp"
    for d in (dist_dir, work_dir, spec_dir, tmp_dir):
        d.mkdir(parents=True, exist_ok=True)

    pyinstaller_args = build_pyinstaller_args(
        repo_root=root,
        dist_dir=dist_dir,
        work_dir=work_dir,
        spec_dir=spec_dir,
    )
    env = os.environ.copy()
    env["TEMP"] = str(tmp_dir)
    env["TMP"] = str(tmp_dir)
    env["PYINSTALLER_CONFIG_DIR"] = str(cache_root / "pyinstaller-cfg")

    cmd = [sys.executable, "-m", "PyInstaller", *pyinstaller_args]
    print(f"Building Chiron frozen sidecar with {sys.executable} -m PyInstaller ...")
    subprocess.run(cmd, cwd=root, env=env, check=True)

    bundle_dir = dist_dir / "chiron-sidecar"
    exe_path = bundle_dir / ("chiron-sidecar.exe" if os.name == "nt" else "chiron-sidecar")
    if not exe_path.is_file():
        raise FileNotFoundError(f"Expected frozen sidecar binary not found at {exe_path}")

    leaked = find_bundled_secrets(bundle_dir)
    if leaked:
        for secret in leaked:
            secret.unlink(missing_ok=True)
        raise RuntimeError(f"Sensitive files found and removed from bundle: {leaked}")

    return exe_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build Chiron PyInstaller sidecar bundle.")
    parser.add_argument("--repo-root", type=Path, default=None)
    args = parser.parse_args(argv)
    exe_path = build_sidecar(repo_root=args.repo_root)
    print(f"Built clean frozen sidecar at: {exe_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
