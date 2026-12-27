"""MAX30102 pulse oximetry and heart-rate I2C driver with FFT HR and Beer-Lambert SpO2."""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable, Sequence

import numpy as np

from chiron.core.config_loader import CalibrationOffsets
from chiron.core.schemas import SensorSample, SensorType, utc_now
from chiron.sensors.i2c_bus import BaseI2CSensorDriver, I2CBus, SensorIOError

# MAX30102 registers
_REG_FIFO_WR_PTR = 0x04
_REG_OVF_COUNTER = 0x05
_REG_FIFO_RD_PTR = 0x06
_REG_FIFO_DATA = 0x07
_REG_FIFO_CONFIG = 0x08
_REG_MODE_CONFIG = 0x09
_REG_SPO2_CONFIG = 0x0A
_REG_LED1_PA = 0x0C
_REG_LED2_PA = 0x0D
_REG_PART_ID = 0xFF
_EXPECTED_PART_ID = 0x15

# MAX30100 registers (Swapped pulse-ox module at 0x57 with PART_ID = 0x11)
_MAX30100_PART_ID = 0x11
_MAX30100_REG_FIFO_WR_PTR = 0x02
_MAX30100_REG_OVF_COUNTER = 0x03
_MAX30100_REG_FIFO_RD_PTR = 0x04
_MAX30100_REG_FIFO_DATA = 0x05
_MAX30100_REG_MODE_CONFIG = 0x06
_MAX30100_REG_SPO2_CONFIG = 0x07
_MAX30100_REG_LED_CONFIG = 0x09

# FIFO_CONFIG = 0x4F enables 4-sample averaging (bits [7:5] = 0b010) and rollover (bit 4 = 1),
# so a 100 Hz internal ADC rate emits FIFO frames at 25.0 Hz (32 slots = 1.28 s capacity).
_FIFO_CONFIG_VAL = 0x4F
_FIFO_SAMPLE_AVG = 4
_FIFO_READ_ATTEMPTS = 4
# Recorded on the Pi: 5 % with a clean pulse, over 25 % when motion passed for one.
_MAX_LEVEL_DRIFT = 0.12

_MIN_IR_DC_COUNTS = 5000.0
_MIN_RED_DC_COUNTS = 1000.0
_MIN_SAMPLES_FOR_ESTIMATE = 16

# A pulse is only reported when the waveform proves it is one. Bandpassed noise always has a
# spectral peak, so a peak alone is not evidence of a heartbeat.
_ESTIMATE_WINDOW_SEC = 8.0
_MIN_ESTIMATE_SEC = 5.9
# Movement can pass for a pulse in one window; a heartbeat also passes in the ones just before.
_CONFIRM_SHIFTS_SEC = (1.5, 3.0)
_MIN_PULSE_EVENNESS = 0.3  # weakest 2 s over the typical 2 s; the worn Pi recording gave 0.93
_MIN_RED_IR_CORR = 0.80  # arterial pulsation moves both LEDs together; ADC noise does not
_MIN_PERIODICITY = 0.70  # autocorrelation one beat later (1.0 = perfectly repeating)
_MIN_PERFUSION_INDEX = 0.0003
_MAX_PERFUSION_INDEX = 0.15
_MIN_SPO2_PCT = 70.0  # below this the 110-25R line is uncalibrated: report "not measured"
_MAX_SPO2_RAW_PCT = 107.0


def _detrend_linear(values: np.ndarray) -> np.ndarray:
    """Remove DC offset and linear drift (e.g., respiration/pressure change) cleanly."""
    n = len(values)
    if n < 3:
        return values - float(np.mean(values))
    x = np.arange(n, dtype=np.float64)
    x_mean = 0.5 * (n - 1)
    y_mean = float(np.mean(values))
    dx = x - x_mean
    denom = float(np.dot(dx, dx))
    if denom <= 1e-12:
        return values - y_mean
    slope = float(np.dot(dx, values - y_mean)) / denom
    return values - (y_mean + slope * dx)


def _bandpass_cardiac(
    values: np.ndarray,
    sample_rate_hz: float,
    low_hz: float = 0.70,
    high_hz: float = 3.33,
) -> np.ndarray:
    """Zero-phase bandpass isolating cardiac fundamentals [0.70, 3.33] Hz (42-200 bpm)."""
    detrended = _detrend_linear(values)
    n = len(detrended)
    if n < 12 or sample_rate_hz <= 2.0 * high_hz + 0.5:
        return detrended

    nyquist = 0.5 * sample_rate_hz
    low_n = max(0.01, low_hz / nyquist)
    high_n = min(0.95, high_hz / nyquist)
    if low_n >= high_n:
        return detrended

    try:
        from scipy import signal as sp_signal

        if n >= 24:
            sos = sp_signal.butter(3, [low_n, high_n], btype="bandpass", output="sos")
            padlen = min(18, n - 2)
            return np.asarray(sp_signal.sosfiltfilt(sos, detrended, padlen=padlen), dtype=np.float64)
    except Exception:
        pass

    # Exact FFT bandpass fallback when signal is short or SciPy is unavailable
    freqs = np.fft.rfftfreq(n, d=1.0 / sample_rate_hz)
    spec = np.fft.rfft(detrended)
    mask = (freqs >= low_hz) & (freqs <= high_hz)
    spec[~mask] = 0.0
    return np.asarray(np.fft.irfft(spec, n=n), dtype=np.float64)


def _compute_ppg_metrics(
    red_series: Sequence[float] | np.ndarray,
    ir_series: Sequence[float] | np.ndarray,
    sample_rate_hz: float = 100.0,
) -> tuple[float, float, float, bool]:
    """Return (hr_bpm, spo2_pct, red_ir_corr, quality_ok) with cardiac bandpass & SNR gating."""
    if sample_rate_hz <= 0.0:
        return 0.0, 0.0, 0.0, False

    try:
        red = np.asarray(red_series, dtype=np.float64)
        ir = np.asarray(ir_series, dtype=np.float64)
    except (ValueError, TypeError):
        return 0.0, 0.0, 0.0, False

    if red.ndim != 1 or ir.ndim != 1 or len(red) != len(ir) or len(ir) < _MIN_SAMPLES_FOR_ESTIMATE:
        return 0.0, 0.0, 0.0, False
    if not (np.all(np.isfinite(red)) and np.all(np.isfinite(ir))):
        return 0.0, 0.0, 0.0, False

    # Require active finger contact at the latest sample and isolate contiguous contact segment
    # so finger-placement step jumps do not corrupt AC RMS or low-frequency FFT bins.
    finger_on = (ir >= _MIN_IR_DC_COUNTS) & (red >= _MIN_RED_DC_COUNTS)
    if not bool(finger_on[-1]):
        return 0.0, 0.0, 0.0, False
    if not bool(np.all(finger_on)):
        last_off = int(np.flatnonzero(~finger_on)[-1])
        red = red[last_off + 1 :]
        ir = ir[last_off + 1 :]
        if len(ir) > _MIN_SAMPLES_FOR_ESTIMATE + 4:
            red = red[4:]
            ir = ir[4:]

    min_needed = max(_MIN_SAMPLES_FOR_ESTIMATE, int(round(sample_rate_hz * _MIN_ESTIMATE_SEC)))
    if len(ir) < min_needed:
        return 0.0, 0.0, 0.0, False

    ir_dc = float(np.mean(ir))
    red_dc = float(np.mean(red))
    if ir_dc < _MIN_IR_DC_COUNTS or red_dc < _MIN_RED_DC_COUNTS:
        return 0.0, 0.0, 0.0, False

    # One-second averages remove the pulse and leave the contact level, which a still finger holds.
    sec = max(1, int(round(sample_rate_hz)))
    level = np.convolve(ir, np.ones(sec) / sec, mode="valid")
    if float(np.ptp(level)) > _MAX_LEVEL_DRIFT * ir_dc:
        return 0.0, 0.0, 0.0, False

    ir_bp = _bandpass_cardiac(ir, sample_rate_hz)
    red_bp = _bandpass_cardiac(red, sample_rate_hz)
    if float(np.std(ir_bp)) < 1e-3:
        return 0.0, 0.0, 0.0, False

    window = np.hanning(len(ir_bp))
    n_fft = max(2048, 4 * len(ir_bp))
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sample_rate_hz)
    spectrum = np.abs(np.fft.rfft(ir_bp * window, n=n_fft)) ** 2

    band_mask = (freqs >= 0.70) & (freqs <= 3.33)
    if not np.any(band_mask):
        return 0.0, 0.0, 0.0, False

    band_indices = np.flatnonzero(band_mask)
    band_freqs = freqs[band_indices]
    band_power = spectrum[band_indices]
    peak_local = int(np.argmax(band_power))
    peak_idx = int(band_indices[peak_local])

    if spectrum[peak_idx] <= 0.0:
        return 0.0, 0.0, 0.0, False

    # Suppress PPG dicrotic 2nd harmonic if fundamental f/2 holds >= 35% of peak power
    peak_freq_raw = float(freqs[peak_idx])
    if peak_freq_raw >= 1.65:
        sub_target = 0.5 * peak_freq_raw
        sub_mask = (band_freqs >= max(0.70, sub_target - 0.14)) & (band_freqs <= sub_target + 0.14)
        if np.any(sub_mask):
            sub_locals = np.flatnonzero(sub_mask)
            sub_best_local = int(sub_locals[int(np.argmax(band_power[sub_locals]))])
            if band_power[sub_best_local] >= 0.35 * spectrum[peak_idx]:
                peak_idx = int(band_indices[sub_best_local])

    # Parabolic sub-bin interpolation on amplitude magnitude around selected peak
    amp = np.sqrt(spectrum)
    delta = 0.0
    if 0 < peak_idx < len(amp) - 1:
        left, center, right = amp[peak_idx - 1], amp[peak_idx], amp[peak_idx + 1]
        denom = left - 2.0 * center + right
        if abs(denom) > 1e-12:
            delta = float(np.clip(0.5 * (left - right) / denom, -0.5, 0.5))
    df = float(sample_rate_hz) / float(n_fft)
    peak_freq_hz = (peak_idx + delta) * df
    hr_bpm = float(np.clip(peak_freq_hz * 60.0, 42.0, 200.0))
    if not np.isfinite(hr_bpm):
        return 0.0, 0.0, 0.0, False

    red_rms = float(np.sqrt(np.mean(red_bp**2)))
    ir_rms = float(np.sqrt(np.mean(ir_bp**2)))
    if red_rms <= 1e-6 or ir_rms <= 1e-6:
        return 0.0, 0.0, 0.0, False
    red_ir_corr = float(
        np.dot(red_bp, ir_bp) / (np.linalg.norm(red_bp) * np.linalg.norm(ir_bp))
    )

    # Evidence gates: right pulse size, both LEDs agree, and the wave repeats at the claimed rate.
    if not _MIN_PERFUSION_INDEX <= ir_rms / ir_dc <= _MAX_PERFUSION_INDEX:
        return 0.0, 0.0, round(red_ir_corr, 3), False
    if red_ir_corr < _MIN_RED_IR_CORR:
        return 0.0, 0.0, round(red_ir_corr, 3), False
    periodicity, periodic_bpm = _beat_periodicity(ir_bp, sample_rate_hz)
    if periodicity < _MIN_PERIODICITY or abs(periodic_bpm - hr_bpm) > max(6.0, 0.12 * hr_bpm):
        return 0.0, 0.0, round(red_ir_corr, 3), False

    # A real pulse with an implausible R ratio still has a valid heart rate, but no SpO2 (0.0).
    raw_spo2 = 110.0 - 25.0 * (red_rms / red_dc) / (ir_rms / ir_dc)
    spo2_pct = min(100.0, raw_spo2) if _MIN_SPO2_PCT <= raw_spo2 <= _MAX_SPO2_RAW_PCT else 0.0
    return round(hr_bpm, 2), round(spo2_pct, 2), round(red_ir_corr, 3), True


def _confirmed_ppg_metrics(
    red: np.ndarray, ir: np.ndarray, sample_rate_hz: float
) -> tuple[float, float, float, bool]:
    """Measure the newest window, accepting it only if earlier windows show the same pulse."""
    n = int(round(_ESTIMATE_WINDOW_SEC * sample_rate_hz))
    hr_bpm, spo2_pct, corr, ok = _compute_ppg_metrics(red[-n:], ir[-n:], sample_rate_hz)
    for shift_sec in _CONFIRM_SHIFTS_SEC if ok else ():
        end = len(ir) - int(round(shift_sec * sample_rate_hz))
        window = slice(max(0, end - n), max(0, end))
        prior_hr, _spo2, _corr, prior_ok = _compute_ppg_metrics(red[window], ir[window], sample_rate_hz)
        if not prior_ok or abs(prior_hr - hr_bpm) > max(8.0, 0.15 * hr_bpm):
            return 0.0, 0.0, corr, False
    if ok and not _pulse_is_even(ir[-(n + int(max(_CONFIRM_SHIFTS_SEC) * sample_rate_hz)) :], sample_rate_hz):
        return 0.0, 0.0, corr, False
    return hr_bpm, spo2_pct, corr, ok


def _pulse_is_even(ir: np.ndarray, sample_rate_hz: float) -> bool:
    """A heart keeps beating at a similar size; a burst of movement starts and stops."""
    wave = _bandpass_cardiac(ir, sample_rate_hz)
    size = int(2 * sample_rate_hz)
    sizes = [float(np.std(wave[k : k + size])) for k in range(0, len(wave) - size + 1, size)]
    return min(sizes) >= _MIN_PULSE_EVENNESS * float(np.median(sizes))


def _beat_periodicity(ir_bp: np.ndarray, sample_rate_hz: float) -> tuple[float, float]:
    """Return (autocorrelation strength, bpm) of the first dominant beat-to-beat repeat."""
    n = len(ir_bp)
    x = ir_bp - float(np.mean(ir_bp))
    ac = np.correlate(x, x, "full")[n - 1 :]
    if ac[0] <= 0.0:
        return 0.0, 0.0
    ac = ac / ac[0] * n / (n - np.arange(n))
    lo = max(1, int(sample_rate_hz * 60.0 / 200.0))
    hi = min(n - 2, int(np.ceil(sample_rate_hz * 60.0 / 42.0)))
    lags = [k for k in range(lo, hi + 1) if ac[k] >= ac[k - 1] and ac[k] > ac[k + 1]]
    if not lags:
        return 0.0, 0.0
    best = max(float(ac[k]) for k in lags)
    if best <= 0.0:
        return 0.0, 0.0
    first = next(k for k in lags if float(ac[k]) >= 0.9 * best)
    return float(ac[first]), 60.0 * sample_rate_hz / first


def estimate_hr_spo2(
    red_series: Sequence[float] | np.ndarray,
    ir_series: Sequence[float] | np.ndarray,
    sample_rate_hz: float = 100.0,
) -> tuple[float, float, bool]:
    """Estimate heart rate (BPM) and SpO2 (%) from synchronized Red and IR PPG waveforms."""
    hr_bpm, spo2_pct, _corr, quality_ok = _compute_ppg_metrics(
        red_series, ir_series, sample_rate_hz=sample_rate_hz
    )
    return hr_bpm, spo2_pct, quality_ok


class MAX30102Driver(BaseI2CSensorDriver):
    """I2C driver for Maxim MAX30102 wrist pulse oximeter connected at address 0x57."""

    def __init__(
        self,
        *,
        bus_num: int = 1,
        address: int | str = 0x57,
        led_brightness: int = 60,
        sample_rate_hz: float = 100.0,
        window_sec: float = 30.0,
        calibration: CalibrationOffsets | None = None,
        bus_factory: Callable[[int], I2CBus] | None = None,
    ) -> None:
        super().__init__(
            name="MAX30102",
            sensor_type=SensorType.MAX30102,
            address=address,
            bus_num=bus_num,
            bus_factory=bus_factory,
        )
        self._led_brightness = max(0, min(255, int(led_brightness)))
        self._sample_rate_hz = float(sample_rate_hz)
        self._window_sec = float(window_sec)
        # FIFO_CONFIG = 0x4F enables 4x sample averaging on MAX30102 (sample_rate_hz / 4).
        self._fifo_sample_rate_hz = float(sample_rate_hz) / float(_FIFO_SAMPLE_AVG)
        self._bus_factory = bus_factory
        self._calibration = calibration or CalibrationOffsets()
        self._chip_variant = "MAX30102"
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._bg_thread: threading.Thread | None = None
        max_len = max(_MIN_SAMPLES_FOR_ESTIMATE * 2, int(round(self._fifo_sample_rate_hz * window_sec)))
        self._red_buf: deque[float] = deque(maxlen=max_len)
        self._ir_buf: deque[float] = deque(maxlen=max_len)
        self._hr_history: deque[float] = deque(maxlen=5)
        self._spo2_history: deque[float] = deque(maxlen=7)
        self._smoothed_hr: float | None = None
        self._smoothed_spo2: float | None = None
        self._last_valid_ts: float = 0.0

    def apply_calibration(self, offsets: CalibrationOffsets) -> None:
        """Update active HR and SpO2 additive calibration offsets."""
        self._calibration = offsets

    def _stop_bg_thread(self) -> None:
        self._stop_event.set()
        if self._bg_thread is not None and self._bg_thread is not threading.current_thread():
            self._bg_thread.join(timeout=0.35)
        self._bg_thread = None

    def _start_bg_thread(self) -> None:
        if self._bus_factory is not None:
            return
        self._stop_bg_thread()
        self._stop_event.clear()
        self._bg_thread = threading.Thread(
            target=self._bg_drain_loop,
            name="ppg-fifo-drainer",
            daemon=True,
        )
        self._bg_thread.start()

    def _bg_drain_loop(self) -> None:
        io_errors = 0
        while not self._stop_event.wait(0.14):
            bus = self._bus
            if bus is None:
                break
            try:
                with self._lock:
                    self._drain_fifo_samples(bus)
                io_errors = 0
            except Exception:
                io_errors += 1
                if io_errors >= 8:
                    self._bus = None
                    break

    def disconnect(self) -> None:
        self._stop_bg_thread()
        super().disconnect()

    def _configure_device(self, bus: I2CBus) -> None:
        part_id = bus.read_byte_data(self._address, _REG_PART_ID)
        if part_id not in (_EXPECTED_PART_ID, _MAX30100_PART_ID):
            raise SensorIOError(
                f"MAX30102/MAX30100 PART_ID mismatch at {self._address:#x}: "
                f"expected {_EXPECTED_PART_ID:#x} or {_MAX30100_PART_ID:#x}, got {part_id:#x}"
            )
        self._stop_bg_thread()

        if part_id == _MAX30100_PART_ID:
            self._chip_variant = "MAX30100"
            self._fifo_sample_rate_hz = 50.0
            max_len = max(_MIN_SAMPLES_FOR_ESTIMATE * 2, int(round(self._fifo_sample_rate_hz * self._window_sec)))
            with self._lock:
                self._red_buf = deque(maxlen=max_len)
                self._ir_buf = deque(maxlen=max_len)
                self._hr_history.clear()
                self._spo2_history.clear()
                self._smoothed_hr = None
                self._smoothed_spo2 = None
            if self._bus_factory is None:
                bus.write_byte_data(self._address, _MAX30100_REG_MODE_CONFIG, 0x40)
                for _ in range(25):
                    time.sleep(0.004)
                    if (bus.read_byte_data(self._address, _MAX30100_REG_MODE_CONFIG) & 0x40) == 0:
                        break
            bus.write_byte_data(self._address, _MAX30100_REG_FIFO_WR_PTR, 0x00)
            bus.write_byte_data(self._address, _MAX30100_REG_OVF_COUNTER, 0x00)
            bus.write_byte_data(self._address, _MAX30100_REG_FIFO_RD_PTR, 0x00)
            # 0x43: SPO2_HI_RES_EN=1 (16-bit), SPO2_SR=000 (50 Hz fits 16-slot FIFO comfortably), PW=1600 us
            bus.write_byte_data(self._address, _MAX30100_REG_SPO2_CONFIG, 0x43)
            # Map 0..255 brightness to MAX30100 4-bit current nibble (default 60 -> 5 -> 17.4 mA each LED)
            nibble = max(2, min(11, int(round(self._led_brightness / 12.0))))
            bus.write_byte_data(self._address, _MAX30100_REG_LED_CONFIG, (nibble << 4) | nibble)
            bus.write_byte_data(self._address, _MAX30100_REG_MODE_CONFIG, 0x03)
            self._start_bg_thread()
            return

        self._chip_variant = "MAX30102"
        self._fifo_sample_rate_hz = self._sample_rate_hz / float(_FIFO_SAMPLE_AVG)
        max_len = max(_MIN_SAMPLES_FOR_ESTIMATE * 2, int(round(self._fifo_sample_rate_hz * self._window_sec)))
        with self._lock:
            self._red_buf = deque(maxlen=max_len)
            self._ir_buf = deque(maxlen=max_len)
        if self._bus_factory is None:
            # Software reset guarantees clean FIFO state on physical silicon, then wait for reset clear.
            bus.write_byte_data(self._address, _REG_MODE_CONFIG, 0x40)
            for _ in range(25):
                time.sleep(0.004)
                if (bus.read_byte_data(self._address, _REG_MODE_CONFIG) & 0x40) == 0:
                    break
        bus.write_byte_data(self._address, _REG_FIFO_WR_PTR, 0x00)
        bus.write_byte_data(self._address, _REG_OVF_COUNTER, 0x00)
        bus.write_byte_data(self._address, _REG_FIFO_RD_PTR, 0x00)
        bus.write_byte_data(self._address, _REG_FIFO_CONFIG, _FIFO_CONFIG_VAL)
        # 0x47: ADC_RGE=8192 nA (prevents 18-bit clipping on firm fingertip press), SR=100 Hz, PW=411 us
        bus.write_byte_data(self._address, _REG_SPO2_CONFIG, 0x47)
        bus.write_byte_data(self._address, _REG_LED1_PA, self._led_brightness)
        bus.write_byte_data(self._address, _REG_LED2_PA, self._led_brightness)
        bus.write_byte_data(self._address, _REG_MODE_CONFIG, 0x03)
        self._start_bg_thread()

    def _probe_device(self, bus: I2CBus) -> bool:
        return bus.read_byte_data(self._address, _REG_PART_ID) in (
            _EXPECTED_PART_ID,
            _MAX30100_PART_ID,
        )

    @staticmethod
    def decode_fifo_pair(raw_six_bytes: Sequence[int]) -> tuple[int, int]:
        """Decode one 6-byte MAX30102 FIFO entry into 18-bit (red, ir) counts."""
        if len(raw_six_bytes) < 6:
            raise SensorIOError(f"Expected 6 FIFO bytes, got {len(raw_six_bytes)}")
        red = ((raw_six_bytes[0] << 16) | (raw_six_bytes[1] << 8) | raw_six_bytes[2]) & 0x03FFFF
        ir = ((raw_six_bytes[3] << 16) | (raw_six_bytes[4] << 8) | raw_six_bytes[5]) & 0x03FFFF
        return red, ir

    @staticmethod
    def decode_fifo_pair_max30100(raw_four_bytes: Sequence[int]) -> tuple[int, int]:
        """Decode one 4-byte MAX30100 FIFO entry (IR[15:0], RED[15:0]) into (red, ir) counts."""
        if len(raw_four_bytes) < 4:
            raise SensorIOError(f"Expected 4 MAX30100 FIFO bytes, got {len(raw_four_bytes)}")
        ir = ((raw_four_bytes[0] << 8) | raw_four_bytes[1]) & 0xFFFF
        red = ((raw_four_bytes[2] << 8) | raw_four_bytes[3]) & 0xFFFF
        return red, ir

    def _discard_waveform(self) -> None:
        """Drop history after lost samples; splicing across a time gap fabricates a waveform."""
        self._red_buf.clear()
        self._ir_buf.clear()

    def waveform(self) -> tuple[np.ndarray, float] | None:
        """Return the measured (pulse wave, sample rate), or None without a verified pulse."""
        with self._lock:
            red = np.asarray(self._red_buf, dtype=np.float64)
            ir = np.asarray(self._ir_buf, dtype=np.float64)
        fs = self._fifo_sample_rate_hz
        if not _confirmed_ppg_metrics(red, ir, fs)[3]:
            return None
        off = np.flatnonzero(ir < _MIN_IR_DC_COUNTS)
        if len(off):
            ir = ir[int(off[-1]) + 5 :]
        # More blood absorbs more light, so the pressure pulse is the inverted IR signal.
        return -_bandpass_cardiac(ir, fs), fs

    def _drain_fifo_samples(self, bus: I2CBus) -> None:
        """Drain the FIFO; after a failed read, start again from its pointers to realign it."""
        for attempt in range(_FIFO_READ_ATTEMPTS):
            try:
                self._drain_fifo_once(bus)
                return
            except SensorIOError:
                if attempt == _FIFO_READ_ATTEMPTS - 1:
                    raise

    def _drain_fifo_once(self, bus: I2CBus) -> None:
        # Test buses have no read_fifo_block; their block reads do not retry.
        read_fifo = getattr(bus, "read_fifo_block", bus.read_i2c_block_data)
        if self._chip_variant == "MAX30100":
            try:
                wr_ptr = bus.read_byte_data(self._address, _MAX30100_REG_FIFO_WR_PTR) & 0x0F
                rd_ptr = bus.read_byte_data(self._address, _MAX30100_REG_FIFO_RD_PTR) & 0x0F
                try:
                    ovf_counter = bus.read_byte_data(self._address, _MAX30100_REG_OVF_COUNTER) & 0x0F
                except Exception:
                    ovf_counter = 0
            except Exception as exc:
                if isinstance(exc, SensorIOError):
                    raise
                raise SensorIOError(f"Failed to read MAX30100 FIFO pointers: {exc}") from exc

            num_available = 16 if ovf_counter > 0 else ((wr_ptr - rd_ptr) % 16)
            if ovf_counter > 0:
                self._discard_waveform()
            for _ in range(num_available):
                try:
                    raw = read_fifo(self._address, _MAX30100_REG_FIFO_DATA, 4)
                    red, ir = self.decode_fifo_pair_max30100(raw)
                    self._red_buf.append(float(red))
                    self._ir_buf.append(float(ir))
                except Exception as exc:
                    if isinstance(exc, SensorIOError):
                        raise
                    raise SensorIOError(f"Failed to read MAX30100 FIFO sample: {exc}") from exc

            if ovf_counter > 0:
                try:
                    bus.write_byte_data(self._address, _MAX30100_REG_OVF_COUNTER, 0x00)
                except Exception:
                    pass
            return

        try:
            wr_ptr = bus.read_byte_data(self._address, _REG_FIFO_WR_PTR) & 0x1F
            rd_ptr = bus.read_byte_data(self._address, _REG_FIFO_RD_PTR) & 0x1F
            try:
                ovf_counter = bus.read_byte_data(self._address, _REG_OVF_COUNTER) & 0x1F
            except Exception:
                ovf_counter = 0
        except Exception as exc:
            if isinstance(exc, SensorIOError):
                raise
            raise SensorIOError(f"Failed to read MAX30102 FIFO pointers: {exc}") from exc

        if ovf_counter > 0:
            # On MAX30102, overflow leaves wr_ptr == rd_ptr and freezes further writes until drained
            # and OVF_COUNTER is cleared.
            num_available = 32
            self._discard_waveform()
        else:
            num_available = (wr_ptr - rd_ptr) % 32

        for _ in range(num_available):
            try:
                raw = read_fifo(self._address, _REG_FIFO_DATA, 6)
                red, ir = self.decode_fifo_pair(raw)
                self._red_buf.append(float(red))
                self._ir_buf.append(float(ir))
            except Exception as exc:
                if isinstance(exc, SensorIOError):
                    raise
                raise SensorIOError(f"Failed to read MAX30102 FIFO sample: {exc}") from exc

        if ovf_counter > 0:
            try:
                bus.write_byte_data(self._address, _REG_OVF_COUNTER, 0x00)
            except Exception:
                pass

    def read_sample(self) -> SensorSample:
        bus = self._require_bus()
        with self._lock:
            self._drain_fifo_samples(bus)
            red_arr = np.asarray(self._red_buf, dtype=np.float64)
            ir_arr = np.asarray(self._ir_buf, dtype=np.float64)
        hr_bpm, spo2_pct, _corr, quality_ok = _confirmed_ppg_metrics(
            red_arr, ir_arr, self._fifo_sample_rate_hz
        )
        n_window = int(round(_ESTIMATE_WINDOW_SEC * self._fifo_sample_rate_hz))
        red_arr, ir_arr = red_arr[-n_window:], ir_arr[-n_window:]

        off = getattr(self._calibration, "offsets", None)
        hr_offset = float(getattr(off, "hr_bpm_offset", 0.0) or 0.0)
        spo2_offset = float(getattr(off, "spo2_pct_offset", 0.0) or 0.0)
        finger_present = len(ir_arr) > 0 and float(ir_arr[-1]) >= _MIN_IR_DC_COUNTS
        now = time.monotonic()

        if quality_ok:
            raw_hr = float(np.clip(hr_bpm + hr_offset, 42.0, 200.0))

            # Reject transient single-poll HR spikes using rolling median + slew clamp + EMA
            if len(self._hr_history) >= 3:
                med_hr = float(np.median(self._hr_history))
                if abs(raw_hr - med_hr) > 15.0:
                    raw_hr = med_hr + float(np.clip(raw_hr - med_hr, -5.0, 5.0))
            self._hr_history.append(raw_hr)
            self._smoothed_hr = (
                raw_hr
                if self._smoothed_hr is None
                else (0.35 * raw_hr + 0.65 * self._smoothed_hr)
            )
            hr_bpm = self._smoothed_hr

            if spo2_pct <= 0.0:
                self._spo2_history.clear()
                self._smoothed_spo2 = None
            else:
                self._spo2_history.append(float(np.clip(spo2_pct + spo2_offset, 70.0, 100.0)))
                med_spo2 = float(np.median(self._spo2_history))
                self._smoothed_spo2 = (
                    med_spo2
                    if self._smoothed_spo2 is None
                    else (0.25 * med_spo2 + 0.75 * self._smoothed_spo2)
                )
            spo2_pct = self._smoothed_spo2 if self._smoothed_spo2 is not None else 0.0
            self._last_valid_ts = now
        elif not finger_present:
            self._hr_history.clear()
            self._spo2_history.clear()
            self._smoothed_hr = None
            self._smoothed_spo2 = None
        elif self._smoothed_hr is not None and (now - self._last_valid_ts) <= 2.5:
            # Brief finger motion artifact while finger remains on sensor: hold last clean reading
            hr_bpm = self._smoothed_hr
            spo2_pct = self._smoothed_spo2 if self._smoothed_spo2 is not None else 0.0
            quality_ok = True
        else:
            self._hr_history.clear()
            self._spo2_history.clear()
            self._smoothed_hr = None
            self._smoothed_spo2 = None

        red_mean = float(np.mean(red_arr)) if len(red_arr) else 0.0
        ir_mean = float(np.mean(ir_arr)) if len(ir_arr) else 0.0
        return SensorSample(
            sensor_type=SensorType.MAX30102,
            timestamp_utc=utc_now(),
            values={
                "hr_bpm": round(hr_bpm, 2),
                "spo2_pct": round(spo2_pct, 2),
                "red_dc": red_mean if np.isfinite(red_mean) else 0.0,
                "ir_dc": ir_mean if np.isfinite(ir_mean) else 0.0,
            },
            quality_ok=quality_ok,
            source="hardware",
        )
