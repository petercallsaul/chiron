"""4-12 Hz FFT spectral tremor analysis and gyro-vs-camera cross-check verification."""

from __future__ import annotations

import numpy as np

from chiron.core.config_loader import TremorThresholdConfig
from chiron.core.schemas import SignalStatus, TremorResult

DEFAULT_GYRO_REF_POWER_DPS2 = 25.0
DEFAULT_CAMERA_REF_POWER_NORM2 = 0.0025


def compute_fft_band_power(
    signal_series: np.ndarray,
    sample_rate_hz: float,
    band_hz: tuple[float, float] = (4.0, 12.0),
    reference_full_scale_power: float = DEFAULT_GYRO_REF_POWER_DPS2,
) -> tuple[float, float, float]:
    """Compute Parseval-normalized Hann-windowed FFT band power and dominant peak frequency."""
    if sample_rate_hz <= 0.0:
        raise ValueError("sample_rate_hz must be positive")
    if reference_full_scale_power <= 0.0:
        raise ValueError("reference_full_scale_power must be positive")

    arr = np.asarray(signal_series, dtype=np.float64)
    if arr.ndim == 1:
        arr = arr[:, np.newaxis]
    if arr.ndim != 2 or arr.shape[0] < 8 or not np.all(np.isfinite(arr)):
        return 0.0, 0.0, 0.0

    n_samples = arr.shape[0]

    # Linear detrending across window to remove gross translational hand/arm drift and DC offset
    t_steps = np.arange(n_samples, dtype=np.float64)
    detrended = np.zeros_like(arr)
    for col in range(arr.shape[1]):
        p = np.polyfit(t_steps, arr[:, col], 1)
        detrended[:, col] = arr[:, col] - np.polyval(p, t_steps)

    window = np.hanning(n_samples)
    rms_win = float(np.sqrt(np.mean(window**2)))
    if rms_win <= 1e-12:
        return 0.0, 0.0, 0.0
    window = window / rms_win

    fft_vals = np.fft.rfft(detrended * window[:, np.newaxis], axis=0)
    one_sided = (np.abs(fft_vals) ** 2) / float(n_samples**2)
    if n_samples % 2 == 0 and one_sided.shape[0] > 2:
        one_sided[1:-1, :] *= 2.0
    elif one_sided.shape[0] > 1:
        one_sided[1:, :] *= 2.0

    total_spectrum = np.sum(one_sided, axis=1)
    freqs = np.fft.rfftfreq(n_samples, d=1.0 / float(sample_rate_hz))

    low_hz = float(band_hz[0])
    high_hz = min(float(band_hz[1]), 0.48 * float(sample_rate_hz))
    if high_hz <= low_hz:
        return 0.0, 0.0, 0.0

    band_mask = (freqs >= low_hz) & (freqs <= high_hz)
    if not np.any(band_mask):
        return 0.0, 0.0, 0.0

    band_indices = np.flatnonzero(band_mask)
    band_spectrum = total_spectrum[band_indices]
    raw_band_power = float(np.sum(band_spectrum))
    peak_local = int(np.argmax(band_spectrum))
    peak_idx = int(band_indices[peak_local])
    dominant_freq_hz = float(freqs[peak_idx]) if raw_band_power > 1e-12 else 0.0
    normalized_power = float(np.clip(raw_band_power / float(reference_full_scale_power), 0.0, 1.0))
    return normalized_power, raw_band_power, dominant_freq_hz


def compute_gyro_tremor_power(
    gyro_xyz: np.ndarray,
    sample_rate_hz: float = 100.0,
    band_hz: tuple[float, float] = (4.0, 12.0),
    reference_full_scale_power: float = DEFAULT_GYRO_REF_POWER_DPS2,
) -> tuple[float, float]:
    """Return normalized (0..1) 4-12 Hz gyro tremor band power and dominant frequency (Hz)."""
    norm_power, _raw_power, dominant_freq = compute_fft_band_power(
        gyro_xyz,
        sample_rate_hz=sample_rate_hz,
        band_hz=band_hz,
        reference_full_scale_power=reference_full_scale_power,
    )
    return round(norm_power, 4), round(dominant_freq, 3)


def evaluate_tremor_cross_check(
    gyro_band_power: float,
    camera_band_energy: float,
    dominant_freq_hz: float,
    thresholds: TremorThresholdConfig,
    *,
    camera_valid: bool = True,
    gyro_valid: bool = True,
) -> TremorResult:
    """Compare wrist gyroscope tremor vs C4 video tremor and request re-test on divergence."""
    gyro_val = float(np.clip(gyro_band_power, 0.0, 1.0))
    cam_val = float(np.clip(camera_band_energy, 0.0, 1.0))
    delta = abs(gyro_val - cam_val)

    if not camera_valid or not gyro_valid:
        return TremorResult(
            gyro_band_power=round(gyro_val, 4),
            camera_band_energy=round(cam_val, 4),
            dominant_freq_hz=round(max(0.0, float(dominant_freq_hz)), 3),
            disagreement_delta=round(delta, 4),
            status=SignalStatus.UNCERTAIN,
            retest_required=True,
        )

    if delta > thresholds.cross_check_margin:
        status = SignalStatus.UNCERTAIN
        retest_required = True
    elif (
        gyro_val >= thresholds.gyro_power_unfit
        or cam_val >= thresholds.camera_energy_unfit
    ):
        status = SignalStatus.FAIL
        retest_required = False
    elif (
        gyro_val >= thresholds.gyro_power_caution
        or cam_val >= thresholds.camera_energy_caution
    ):
        status = SignalStatus.WARN
        retest_required = False
    else:
        status = SignalStatus.OK
        retest_required = False

    return TremorResult(
        gyro_band_power=round(gyro_val, 4),
        camera_band_energy=round(cam_val, 4),
        dominant_freq_hz=round(max(0.0, float(dominant_freq_hz)), 3),
        disagreement_delta=round(delta, 4),
        status=status,
        retest_required=retest_required,
    )
