"""TDD unit tests for C6 contactless heart rate (rPPG POS method) & wristband cross-check."""

from __future__ import annotations

import numpy as np

from chiron.camera.rppg import (
    RPPGResult,
    compute_chrom_rppg_signal,
    compute_pos_rppg_signal,
    estimate_hr_from_rppg_signal,
    evaluate_rppg_cross_check,
    extract_forehead_roi,
    generate_synthetic_face_rppg_sequence,
)


def test_pos_and_chrom_signal_extraction_from_synthetic_pulse():
    fps = 30.0
    duration_sec = 10.0
    true_hr_bpm = 72.0

    frames = generate_synthetic_face_rppg_sequence(
        target_hr_bpm=true_hr_bpm,
        duration_sec=duration_sec,
        fps=fps,
        noise_amplitude=0.01,
    )
    assert len(frames) == int(fps * duration_sec)

    # Test POS method
    pos_signal = compute_pos_rppg_signal(frames, fps=fps)
    assert len(pos_signal) == len(frames)
    pos_result = estimate_hr_from_rppg_signal(pos_signal, fps=fps, method="POS")

    assert isinstance(pos_result, RPPGResult)
    assert pos_result.quality_ok is True
    assert abs(pos_result.estimated_hr_bpm - true_hr_bpm) < 3.0
    assert pos_result.snr_db > 2.0
    assert 0.0 <= pos_result.confidence <= 1.0

    # Test CHROM method
    chrom_signal = compute_chrom_rppg_signal(frames, fps=fps)
    chrom_result = estimate_hr_from_rppg_signal(chrom_signal, fps=fps, method="CHROM")
    assert abs(chrom_result.estimated_hr_bpm - true_hr_bpm) < 4.0


def test_rppg_clamped_to_human_cardiac_band():
    fps = 30.0
    n_samples = 300
    # Create high-frequency noise (e.g. 5.0 Hz = 300 bpm, outside 42-210 bpm range)
    t = np.arange(n_samples) / fps
    high_freq_signal = np.sin(2.0 * np.pi * 5.0 * t)

    res = estimate_hr_from_rppg_signal(high_freq_signal, fps=fps)
    # Estimated HR must fall strictly within 42.0 to 210.0 bpm
    assert 42.0 <= res.estimated_hr_bpm <= 210.0
    # High frequency noise should have low confidence / quality_ok False
    assert res.quality_ok is False


def test_evaluate_rppg_cross_check_agrees_and_disagrees():
    # Agree within margin
    agreed, delta, reason = evaluate_rppg_cross_check(
        rppg_hr_bpm=74.0,
        wristband_hr_bpm=71.0,
        margin_bpm=12.0,
    )
    assert agreed is True
    assert round(delta, 1) == 3.0
    assert "agrees" in reason

    # Disagree beyond margin
    agreed, delta, reason = evaluate_rppg_cross_check(
        rppg_hr_bpm=92.0,
        wristband_hr_bpm=72.0,
        margin_bpm=12.0,
    )
    assert agreed is False
    assert round(delta, 1) == 20.0
    assert "disagrees" in reason.lower()
    assert "uncertain" in reason.lower()

    # None / unavailable rPPG
    agreed, delta, reason = evaluate_rppg_cross_check(
        rppg_hr_bpm=None,
        wristband_hr_bpm=72.0,
        margin_bpm=12.0,
    )
    assert agreed is True  # When rPPG is optional/unavailable, do not block wristband
    assert delta == 0.0
    assert "unavailable" in reason.lower()


def test_extract_forehead_roi_from_rgb_frame():
    # 240x320 RGB dummy frame with skin color patch
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    frame[40:100, 100:220] = [200, 160, 130]  # Skin-like RGB

    roi = extract_forehead_roi(frame)
    assert roi.ndim == 3
    assert roi.shape[2] == 3
    assert roi.size > 0
    # Mean of non-empty ROI should be non-zero
    assert np.mean(roi) > 50.0


def test_rppg_rejects_sub_nyquist_sampling_rate():
    """Sub-8 Hz FPS cannot cleanly resolve 3.5 Hz cardiac upper bound and must flag low quality."""
    fps = 5.0
    t = np.arange(30) / fps
    sig = np.sin(2.0 * np.pi * 1.2 * t)
    res = estimate_hr_from_rppg_signal(sig, fps=fps)
    assert res.quality_ok is False
    assert res.confidence == 0.0


def test_rppg_handles_8_to_10_5_hz_without_filtfilt_padlen_error():
    """Ensure 8.0-10.5 Hz short windows never raise SciPy filtfilt padlen ValueError."""
    fps = 9.0
    t_short = np.arange(18) / fps
    sig_short = np.sin(2.0 * np.pi * 1.2 * t_short)
    res_short = estimate_hr_from_rppg_signal(sig_short, fps=fps)
    assert res_short.quality_ok is False
    assert res_short.confidence == 0.0

    t_long = np.arange(54) / fps  # 6 seconds @ 9 Hz
    sig_long = np.sin(2.0 * np.pi * 1.2 * t_long)
    res_long = estimate_hr_from_rppg_signal(sig_long, fps=fps)
    assert res_long.quality_ok is True
    assert abs(res_long.estimated_hr_bpm - 72.0) <= 5.0
