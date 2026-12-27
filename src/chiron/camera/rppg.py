"""Contactless heart rate estimation via remote photoplethysmography (rPPG).

Implements Plane-Orthogonal-to-Skin (POS) and Chrominance (CHROM) algorithms
to extract cardiac blood-volume-pulse (BVP) signals from facial video. Used
exclusively as an optional, secondary cross-check on wristband MAX30102 HR.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
from scipy import signal as sp_signal

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class RPPGResult:
    """Estimated physiological metrics from rPPG video signal."""

    estimated_hr_bpm: float
    snr_db: float
    confidence: float
    method: str
    quality_ok: bool
    dominant_freq_hz: float


def extract_forehead_roi(
    frame_rgb: np.ndarray,
    face_bbox: tuple[int, int, int, int] | None = None,
) -> np.ndarray:
    """Extract forehead Region of Interest (ROI) from an RGB image.

    If `face_bbox` is provided as (x, y, w, h), extracts the upper 25% of face
    height and central 50% of face width to target vascularized forehead skin.
    Otherwise, samples the upper-central quadrant of the frame.
    """
    if frame_rgb.size == 0:
        return np.empty((0, 0, 3), dtype=frame_rgb.dtype)

    h, w = frame_rgb.shape[:2]
    if face_bbox is not None:
        bx, by, bw, bh = face_bbox
        y1 = max(0, by + int(0.05 * bh))
        y2 = min(h, by + int(0.28 * bh))
        x1 = max(0, bx + int(0.25 * bw))
        x2 = min(w, bx + int(0.75 * bw))
        if y2 > y1 and x2 > x1:
            return frame_rgb[y1:y2, x1:x2]

    # Fallback to upper-center region (12% to 32% height, 30% to 70% width)
    y1 = int(0.12 * h)
    y2 = int(0.32 * h)
    x1 = int(0.30 * w)
    x2 = int(0.70 * w)
    return frame_rgb[y1:y2, x1:x2]


def _extract_color_means(
    frames_rgb: list[np.ndarray],
    roi_forehead: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute mean R, G, B values across frames."""
    r_means = []
    g_means = []
    b_means = []

    for frame in frames_rgb:
        roi = extract_forehead_roi(frame) if roi_forehead else frame
        if roi.size == 0:
            roi = frame
        r_means.append(float(np.mean(roi[:, :, 0])))
        g_means.append(float(np.mean(roi[:, :, 1])))
        b_means.append(float(np.mean(roi[:, :, 2])))

    return (
        np.asarray(r_means, dtype=np.float64),
        np.asarray(g_means, dtype=np.float64),
        np.asarray(b_means, dtype=np.float64),
    )


def compute_pos_rppg_signal(
    frames_rgb: list[np.ndarray],
    fps: float = 30.0,
    roi_forehead: bool = True,
) -> np.ndarray:
    """Extract BVP pulse signal using Plane-Orthogonal-to-Skin (POS) algorithm.

    Reference:
        Wang, W. et al. (2017). "Algorithmic Principles of Remote PPG".
        IEEE Transactions on Biomedical Engineering, 64(7), 1479-1491.
    """
    if len(frames_rgb) < 10:
        return np.zeros(len(frames_rgb), dtype=np.float64)

    r, g, b = _extract_color_means(frames_rgb, roi_forehead=roi_forehead)

    # Normalize by temporal mean
    r_mean = np.mean(r) or 1.0
    g_mean = np.mean(g) or 1.0
    b_mean = np.mean(b) or 1.0

    rn = r / r_mean
    gn = g / g_mean
    bn = b / b_mean

    # Orthogonal projection planes S1 and S2
    s1 = gn - bn
    s2 = gn + bn - (2.0 * rn)

    # Dynamic ratio alpha
    std_s1 = float(np.std(s1))
    std_s2 = float(np.std(s2))
    alpha = (std_s1 / (std_s2 + 1e-8)) if std_s2 > 1e-8 else 1.0

    # Pulse projection H
    h = s1 + (alpha * s2)
    return h - np.mean(h)


def compute_chrom_rppg_signal(
    frames_rgb: list[np.ndarray],
    fps: float = 30.0,
    roi_forehead: bool = True,
) -> np.ndarray:
    """Extract BVP pulse signal using Chrominance-based (CHROM) method.

    Reference:
        De Haan, G. & Jeanne, V. (2013). "Robust Pulse Rate from Chrominance-Based rPPG".
        IEEE Transactions on Biomedical Engineering, 60(10), 2878-2886.
    """
    if len(frames_rgb) < 10:
        return np.zeros(len(frames_rgb), dtype=np.float64)

    r, g, b = _extract_color_means(frames_rgb, roi_forehead=roi_forehead)

    r_mean = np.mean(r) or 1.0
    g_mean = np.mean(g) or 1.0
    b_mean = np.mean(b) or 1.0

    rn = r / r_mean
    gn = g / g_mean
    bn = b / b_mean

    xs = (3.0 * rn) - (2.0 * gn)
    ys = (1.5 * rn) + gn - (1.5 * bn)

    std_xs = float(np.std(xs))
    std_ys = float(np.std(ys))
    alpha = (std_xs / (std_ys + 1e-8)) if std_ys > 1e-8 else 1.0

    s = xs - (alpha * ys)
    return s - np.mean(s)


def estimate_hr_from_rppg_signal(
    signal: np.ndarray,
    fps: float = 30.0,
    method: str = "POS",
    min_hr_bpm: float = 42.0,
    max_hr_bpm: float = 210.0,
) -> RPPGResult:
    """Filter BVP signal in cardiac band and find peak power frequency (HR)."""
    n_samples = len(signal)
    # 3rd-order bandpass filtfilt requires > 21 samples (SciPy default padlen = 21)
    if fps < 8.0 or n_samples < max(22, int(fps * 2.0)):
        return RPPGResult(
            estimated_hr_bpm=72.0,
            snr_db=0.0,
            confidence=0.0,
            method=method,
            quality_ok=False,
            dominant_freq_hz=1.2,
        )

    # Detrend
    sig_detrended = sp_signal.detrend(signal, type="linear")

    # Bandpass filter (0.7 to 3.5 Hz)
    min_hz = min_hr_bpm / 60.0
    max_hz = max_hr_bpm / 60.0
    nyquist = fps / 2.0

    if nyquist > max_hz + 0.5:
        b, a = sp_signal.butter(3, [min_hz / nyquist, max_hz / nyquist], btype="bandpass")
        filtered = sp_signal.filtfilt(b, a, sig_detrended)
    else:
        filtered = sig_detrended

    # FFT Power Spectral Density
    n_fft = max(512, 1 << (n_samples - 1).bit_length())
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / fps)
    fft_vals = np.abs(np.fft.rfft(filtered, n=n_fft)) ** 2

    # Restrict search strictly to cardiac band [min_hz, max_hz]
    band_mask = (freqs >= min_hz) & (freqs <= max_hz)
    if not np.any(band_mask):
        return RPPGResult(
            estimated_hr_bpm=min_hr_bpm,
            snr_db=-10.0,
            confidence=0.0,
            method=method,
            quality_ok=False,
            dominant_freq_hz=min_hz,
        )

    in_band_freqs = freqs[band_mask]
    in_band_psd = fft_vals[band_mask]
    peak_idx = int(np.argmax(in_band_psd))
    peak_freq_hz = float(in_band_freqs[peak_idx])

    # Signal-to-Noise Ratio (SNR): peak fundamental (+/- 0.15 Hz) vs other in-band power
    delta_hz = 0.15
    signal_mask = (in_band_freqs >= peak_freq_hz - delta_hz) & (
        in_band_freqs <= peak_freq_hz + delta_hz
    )
    sig_power = float(np.sum(in_band_psd[signal_mask]))
    noise_power = float(np.sum(in_band_psd[~signal_mask])) + 1e-9

    snr = sig_power / noise_power
    snr_db = float(10.0 * np.log10(snr)) if snr > 1e-9 else -10.0

    # Confidence metric based on SNR and peak prominence
    confidence = float(max(0.0, min(1.0, (snr_db + 3.0) / 12.0)))
    quality_ok = snr_db >= 1.5 and confidence >= 0.35

    estimated_hr = float(np.clip(peak_freq_hz * 60.0, min_hr_bpm, max_hr_bpm))

    return RPPGResult(
        estimated_hr_bpm=round(estimated_hr, 1),
        snr_db=round(snr_db, 2),
        confidence=round(confidence, 3),
        method=method,
        quality_ok=quality_ok,
        dominant_freq_hz=round(peak_freq_hz, 3),
    )


def evaluate_rppg_cross_check(
    rppg_hr_bpm: float | None,
    wristband_hr_bpm: float,
    margin_bpm: float = 12.0,
) -> tuple[bool, float, str]:
    """Cross-check contactless camera rPPG against wristband MAX30102 heart rate.

    Returns:
        (agreed: bool, delta_bpm: float, reason: str)
    """
    if rppg_hr_bpm is None:
        return (
            True,
            0.0,
            "Contactless rPPG unavailable/disabled; using wristband vitals without cross-check.",
        )

    delta = abs(float(rppg_hr_bpm) - float(wristband_hr_bpm))
    if delta <= margin_bpm:
        return (
            True,
            round(delta, 1),
            f"Contactless rPPG HR ({rppg_hr_bpm:.1f} bpm) agrees with wristband "
            f"({wristband_hr_bpm:.1f} bpm, delta={delta:.1f} <= {margin_bpm:.1f} bpm).",
        )

    return (
        False,
        round(delta, 1),
        f"Contactless rPPG HR ({rppg_hr_bpm:.1f} bpm) disagrees with wristband "
        f"({wristband_hr_bpm:.1f} bpm, delta={delta:.1f} > {margin_bpm:.1f} bpm); "
        f"vitals marked UNCERTAIN.",
    )


def generate_synthetic_face_rppg_sequence(
    target_hr_bpm: float = 72.0,
    duration_sec: float = 10.0,
    fps: float = 30.0,
    noise_amplitude: float = 0.01,
) -> list[np.ndarray]:
    """Generate synthetic facial video frames with periodic cardiac photoplethysmogram modulation.

    Simulates the subtle micro-color fluctuations in the green and red channels
    caused by hemoglobin absorption during the cardiac systolic/diastolic cycle.
    """
    n_frames = int(round(fps * duration_sec))
    t = np.arange(n_frames) / fps
    freq_hz = target_hr_bpm / 60.0

    # Hemoglobin absorption modulates green channel strongest (-0.015), red weaker (+0.005)
    pulse = np.sin(2.0 * np.pi * freq_hz * t) + 0.3 * np.sin(4.0 * np.pi * freq_hz * t)

    frames: list[np.ndarray] = []
    base_color = np.array([210, 160, 130], dtype=np.float64)  # Fitzpatrick III/IV nominal skin

    rng = np.random.default_rng(seed=42)
    for idx in range(n_frames):
        # 120x160 frame
        frame = np.tile(base_color, (120, 160, 1)).astype(np.float64)

        # Apply cardiac modulation to green and red channels
        modulation_g = -1.8 * pulse[idx]
        modulation_r = 0.6 * pulse[idx]

        frame[:, :, 1] += modulation_g
        frame[:, :, 0] += modulation_r

        if noise_amplitude > 0.0:
            frame += rng.normal(0.0, noise_amplitude * 255.0, frame.shape)

        frames.append(np.clip(frame, 0, 255).astype(np.uint8))

    return frames
