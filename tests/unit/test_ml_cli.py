"""Unit tests for M4 training/extraction CLI scripts and Colab notebook schema."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

from chiron.camera.face_metrics import (
    LEFT_EYE_IDX,
    MOUTH_OUTER_IDX,
    RIGHT_EYE_IDX,
    FaceLandmarkResult,
)
from chiron.core.config_loader import load_thresholds_config

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
NOTEBOOKS_DIR = Path(__file__).resolve().parents[2] / "notebooks"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import extract_uta_rldd_colab  # noqa: E402
import train_fatigue  # noqa: E402
import train_stress  # noqa: E402


class _MockFaceBackend:
    """Minimal deterministic face landmark backend for video extraction tests."""

    def detect(self, frame_rgb: np.ndarray) -> FaceLandmarkResult:
        h, w = int(frame_rgb.shape[0]), int(frame_rgb.shape[1])
        pts = np.zeros((468, 3), dtype=np.float64)
        for idx in LEFT_EYE_IDX:
            pts[idx] = [w * 0.35, h * 0.4, 0.0]
        pts[LEFT_EYE_IDX[0]] = [w * 0.30, h * 0.4, 0.0]
        pts[LEFT_EYE_IDX[3]] = [w * 0.40, h * 0.4, 0.0]
        pts[LEFT_EYE_IDX[1]] = [w * 0.33, h * 0.37, 0.0]
        pts[LEFT_EYE_IDX[5]] = [w * 0.33, h * 0.43, 0.0]
        pts[LEFT_EYE_IDX[2]] = [w * 0.37, h * 0.37, 0.0]
        pts[LEFT_EYE_IDX[4]] = [w * 0.37, h * 0.43, 0.0]

        for idx in RIGHT_EYE_IDX:
            pts[idx] = [w * 0.65, h * 0.4, 0.0]
        pts[RIGHT_EYE_IDX[0]] = [w * 0.60, h * 0.4, 0.0]
        pts[RIGHT_EYE_IDX[3]] = [w * 0.70, h * 0.4, 0.0]
        pts[RIGHT_EYE_IDX[1]] = [w * 0.63, h * 0.37, 0.0]
        pts[RIGHT_EYE_IDX[5]] = [w * 0.63, h * 0.43, 0.0]
        pts[RIGHT_EYE_IDX[2]] = [w * 0.67, h * 0.37, 0.0]
        pts[RIGHT_EYE_IDX[4]] = [w * 0.67, h * 0.43, 0.0]

        pts[MOUTH_OUTER_IDX[0]] = [w * 0.40, h * 0.70, 0.0]
        pts[MOUTH_OUTER_IDX[4]] = [w * 0.60, h * 0.70, 0.0]
        pts[MOUTH_OUTER_IDX[1]] = [w * 0.45, h * 0.68, 0.0]
        pts[MOUTH_OUTER_IDX[7]] = [w * 0.45, h * 0.72, 0.0]
        pts[MOUTH_OUTER_IDX[2]] = [w * 0.50, h * 0.68, 0.0]
        pts[MOUTH_OUTER_IDX[6]] = [w * 0.50, h * 0.72, 0.0]
        pts[MOUTH_OUTER_IDX[3]] = [w * 0.55, h * 0.68, 0.0]
        pts[MOUTH_OUTER_IDX[5]] = [w * 0.55, h * 0.72, 0.0]
        return FaceLandmarkResult(
            face_detected=True,
            confidence=0.95,
            landmarks_px=pts,
            yaw_deg=0.0,
            pitch_deg=3.0,
            roll_deg=0.0,
            chin_nose_ratio=1.0,
            face_center_px=(w * 0.5, h * 0.5),
        )

    def close(self) -> None:
        return None


def _write_tiny_mp4(path: Path, n_frames: int = 12, fps: float = 5.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, fps, (64, 64))
    assert writer.isOpened()
    frame = np.full((64, 64, 3), 128, dtype=np.uint8)
    for _ in range(n_frames):
        writer.write(frame)
    writer.release()


def test_extract_uta_rldd_directory_resume_support(tmp_path: Path, thresholds_path: Path):
    thresholds = load_thresholds_config(thresholds_path)
    raw_root = tmp_path / "uta"
    _write_tiny_mp4(raw_root / "Fold1" / "01" / "0.mp4")
    _write_tiny_mp4(raw_root / "Fold1" / "01" / "10.mp4")
    out_csv = tmp_path / "processed" / "uta_rldd_features.csv"

    p1, s1, r1 = extract_uta_rldd_colab.extract_uta_rldd_directory(
        raw_root,
        out_csv,
        thresholds,
        backend_factory=_MockFaceBackend,
        sample_fps=5.0,
        window_sec=1.0,
        limit=1,
    )
    assert (p1, s1) == (1, 0)
    assert r1 >= 1
    assert out_csv.exists()

    p2, s2, r2 = extract_uta_rldd_colab.extract_uta_rldd_directory(
        raw_root,
        out_csv,
        thresholds,
        backend_factory=_MockFaceBackend,
        sample_fps=5.0,
        window_sec=1.0,
    )
    assert (p2, s2) == (1, 1)
    assert r2 >= 1


def test_train_cli_smoke_and_missing_dataset_codes(tmp_path: Path):
    assert train_fatigue.main(["--smoke"]) == 0
    assert train_stress.main(["--smoke"]) == 0

    missing_csv = tmp_path / "missing.csv"
    assert train_fatigue.main(["--features-csv", str(missing_csv)]) == 2
    assert (
        train_stress.main(
            [
                "--features-csv",
                str(missing_csv),
                "--wesad-root",
                str(tmp_path / "no_wesad"),
            ]
        )
        == 2
    )


def test_colab_notebook_is_valid_json_with_citation():
    nb_path = NOTEBOOKS_DIR / "uta_rldd_colab_extractor.ipynb"
    assert nb_path.exists()
    data = json.loads(nb_path.read_text(encoding="utf-8"))
    assert data["nbformat"] == 4
    cells = data["cells"]
    assert len(cells) >= 5
    full_text = "\n".join("".join(cell["source"]) for cell in cells)
    assert "Ghoddoosian" in full_text
    assert "extract_uta_rldd_colab.py" in full_text
    assert "train_fatigue.py" in full_text

    wesad_nb = NOTEBOOKS_DIR / "wesad_colab_trainer.ipynb"
    assert wesad_nb.exists()
    wesad_data = json.loads(wesad_nb.read_text(encoding="utf-8"))
    assert wesad_data["nbformat"] == 4
    assert len(wesad_data["cells"]) >= 5
    wesad_text = "\n".join("".join(cell["source"]) for cell in wesad_data["cells"])
    assert "Schmidt" in wesad_text
    assert "train_stress.py" in wesad_text


def test_uta_extractor_tracks_failed_videos_across_limit_batches(tmp_path, monkeypatch) -> None:
    """Record 0-window videos in .attempted.csv so --limit batches keep advancing."""
    import sys
    from pathlib import Path

    import pandas as pd

    from chiron.core.config_loader import load_thresholds_config

    root = Path(__file__).resolve().parents[2]
    if str(root / "scripts") not in sys.path:
        sys.path.insert(0, str(root / "scripts"))
    import extract_uta_rldd_colab as extractor

    raw_dir = tmp_path / "uta"
    for subj, vid in [("01", "0.mp4"), ("02", "10.mp4")]:
        d = raw_dir / subj
        d.mkdir(parents=True)
        (d / vid).write_bytes(b"stub")

    out_csv = tmp_path / "uta_features.csv"
    cfg = load_thresholds_config(root / "config" / "chiron_thresholds.yaml")

    class _NoFaceBackend:
        def close(self) -> None:
            pass

    monkeypatch.setattr(
        extractor, "extract_uta_rldd_video_features", lambda *a, **k: pd.DataFrame()
    )

    s1 = extractor.extract_uta_rldd_directory(
        raw_dir, out_csv, cfg, backend_factory=_NoFaceBackend, limit=1
    )
    s2 = extractor.extract_uta_rldd_directory(
        raw_dir, out_csv, cfg, backend_factory=_NoFaceBackend, limit=1
    )
    s3 = extractor.extract_uta_rldd_directory(
        raw_dir, out_csv, cfg, backend_factory=_NoFaceBackend, limit=1
    )

    assert s1 == (1, 0, 0)
    assert s2 == (1, 1, 0)
    assert s3 == (0, 2, 0)

    attempted = pd.read_csv(extractor._attempted_manifest_path(out_csv))
    assert len(attempted) == 2
    assert set(attempted["status"]) == {"no_faces"}

    s_retry = extractor.extract_uta_rldd_directory(
        raw_dir, out_csv, cfg, backend_factory=_NoFaceBackend, limit=2, retry_failed=True
    )
    assert s_retry == (2, 0, 0)
