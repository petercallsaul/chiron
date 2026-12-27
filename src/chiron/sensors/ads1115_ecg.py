"""ADS1115 16-bit I2C ADC driver for the AD8232 Single-Lead ECG analog front-end."""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

import numpy as np
from scipy.signal import butter, find_peaks, sosfiltfilt

from chiron.core.config_loader import CalibrationOffsets
from chiron.core.schemas import SensorSample, SensorType, utc_now
from chiron.sensors.i2c_bus import BaseI2CSensorDriver, I2CBus, SensorIOError, to_signed_16

_REG_CONVERSION = 0x00
_REG_CONFIG = 0x01

# Loose electrodes touch for a moment and let go; that is not a usable connection.
_STEADY_CONTACT_SEC = 2.0
_MAX_LOST_CONTACT_FRACTION = 0.05
_BUFFER_SEC = 30.0
_ESTIMATE_WINDOW_SEC = 10.0
_MIN_ECG_SEC = 5.0
_MIN_BEATS = 5
_MIN_QRS_MV = 0.05
_MIN_QRS_SNR = 6.0  # QRS height over robust noise; Gaussian noise peaks near 3.5, a sine near 1.4
_MAX_GAP_SEC = 0.25

_MUX_SINGLE_ENDED = {
    0: 0b100,
    1: 0b101,
    2: 0b110,
    3: 0b111,
}

_GAIN_PGA_BITS = {
    1: 0b001,  # +/- 4.096 V
    2: 0b010,  # +/- 2.048 V
    4: 0b011,  # +/- 1.024 V
    8: 0b100,  # +/- 0.512 V
    16: 0b101,  # +/- 0.256 V
}

_GAIN_FULL_SCALE_V = {
    1: 4.096,
    2: 2.048,
    4: 1.024,
    8: 0.512,
    16: 0.256,
}


def voltage_to_ecg_mv(
    voltage_v: float,
    *,
    midrail_v: float = 1.65,
    ad8232_gain_v_per_mv: float = 1.1,
) -> float:
    """Convert AD8232 buffered analog voltage (centered at DC 1.65 V) into ECG mV."""
    if ad8232_gain_v_per_mv <= 0.0:
        raise ValueError("ad8232_gain_v_per_mv must be positive")
    if not np.isfinite(voltage_v):
        return 0.0
    return float((voltage_v - midrail_v) / ad8232_gain_v_per_mv)


def _detect_rr_intervals_ms(ecg_samples_mv: np.ndarray, *, sample_rate_hz: float) -> np.ndarray:
    """Return RR intervals (ms), or an empty array unless the trace really contains heartbeats.

    Noise and mains hum always have local maxima, so peaks count as QRS complexes only when they
    stand far above the trace's own noise floor, look alike, and arrive at a plausible rhythm.
    """
    none = np.empty(0, dtype=np.float64)
    arr = np.asarray(ecg_samples_mv, dtype=np.float64)
    arr = arr[np.isfinite(arr)]
    if sample_rate_hz < 60.0 or arr.size < int(sample_rate_hz * _MIN_ECG_SEC):
        return none

    sos = butter(2, [5.0, min(25.0, 0.45 * sample_rate_hz)], "bandpass", fs=sample_rate_hz, output="sos")
    qrs = sosfiltfilt(sos, arr - float(np.median(arr)))
    if float(np.percentile(qrs, 99.5)) < float(-np.percentile(qrs, 0.5)):
        qrs = -qrs
    noise = 1.4826 * float(np.median(np.abs(qrs - np.median(qrs))))
    height = max(_MIN_QRS_MV, _MIN_QRS_SNR * noise)
    peaks, props = find_peaks(qrs, height=height, distance=max(1, int(0.30 * sample_rate_hz)))
    if len(peaks) < _MIN_BEATS:
        return none
    amps = props["peak_heights"]
    keep = amps >= 0.5 * float(np.median(amps))
    peaks, amps = peaks[keep], amps[keep]
    if len(peaks) < _MIN_BEATS or float(np.std(amps) / np.mean(amps)) > 0.40:
        return none

    rr_ms = np.diff(peaks) * (1000.0 / sample_rate_hz)
    valid = rr_ms[(rr_ms >= 300.0) & (rr_ms <= 1700.0)]
    if len(valid) < 0.8 * len(rr_ms) or float(np.std(valid) / np.mean(valid)) > 0.30:
        return none
    return valid


def estimate_hrv_rmssd_ms(ecg_samples_mv: np.ndarray, *, sample_rate_hz: float) -> float:
    """Estimate beat-to-beat HRV RMSSD (ms); 0.0 means no heartbeat was measured."""
    rr = _detect_rr_intervals_ms(ecg_samples_mv, sample_rate_hz=sample_rate_hz)
    if rr.size < 3:
        return 0.0
    return float(np.clip(np.sqrt(np.mean(np.diff(rr) ** 2)), 1.0, 200.0))


def estimate_hr_from_ecg(ecg_samples_mv: np.ndarray, *, sample_rate_hz: float) -> float:
    """Estimate average heart rate (bpm) from ECG R-peaks; 0.0 means no heartbeat was measured."""
    rr = _detect_rr_intervals_ms(ecg_samples_mv, sample_rate_hz=sample_rate_hz)
    return float(60000.0 / np.mean(rr)) if rr.size else 0.0


class ADS1115ECGDriver(BaseI2CSensorDriver):
    """Driver reading AD8232 single-lead ECG analog output via ADS1115 (0x48)."""

    def __init__(
        self,
        *,
        bus_num: int = 1,
        address: int | str = 0x48,
        channel: int = 0,
        gain: int = 1,
        sample_rate_hz: float = 125.0,
        vref_v: float = 3.3,
        midrail_v: float = 1.65,
        ad8232_gain_v_per_mv: float = 1.1,
        lo_plus_gpio: int | None = None,
        lo_minus_gpio: int | None = None,
        calibration: CalibrationOffsets | None = None,
        bus_factory: Callable[[int], I2CBus] | None = None,
    ) -> None:
        if channel not in _MUX_SINGLE_ENDED:
            raise ValueError(f"Unsupported ADS1115 single-ended channel: {channel}")
        if gain not in _GAIN_PGA_BITS:
            raise ValueError(f"Unsupported ADS1115 gain setting: {gain}")

        super().__init__(
            name="ADS1115_ECG",
            sensor_type=SensorType.ADS1115_ECG,
            address=address,
            bus_num=bus_num,
            bus_factory=bus_factory,
        )
        self._channel = channel
        self._gain = gain
        self._sample_rate_hz = float(sample_rate_hz)
        self._vref_v = float(vref_v)
        self._midrail_v = float(midrail_v)
        self._ad8232_gain_v_per_mv = float(ad8232_gain_v_per_mv)
        self._lo_plus_gpio = lo_plus_gpio
        self._lo_minus_gpio = lo_minus_gpio
        self._gpio_handle: int | None = None
        self._lgpio_mod: object | None = None
        self._calibration = calibration or CalibrationOffsets()
        self._ecg_buffer: deque[float] = deque(
            maxlen=max(64, int(round(self._sample_rate_hz * _BUFFER_SEC)))
        )
        self._ecg_timestamps: deque[float] = deque(
            maxlen=max(64, int(round(self._sample_rate_hz * _BUFFER_SEC)))
        )
        # Reentrant: read_sample() may process a first voltage while already holding the lock.
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._bg_thread: threading.Thread | None = None
        self._latest_voltage_v: float | None = None
        self._latest_ecg_mv: float = 0.0
        self._latest_quality_ok: bool = False
        self._latest_leads_off: bool = True
        self._consecutive_bad_samples: int = 0
        self._contact_log: deque[tuple[float, bool]] = deque()

    def _init_leads_off_gpio(self) -> None:
        if self._bus_factory is not None or self._gpio_handle is not None:
            return
        if self._lo_plus_gpio is None and self._lo_minus_gpio is None:
            return
        try:
            import lgpio  # type: ignore[import-not-found]

            handle = lgpio.gpiochip_open(0)
            for pin in (self._lo_plus_gpio, self._lo_minus_gpio):
                if pin is not None:
                    try:
                        lgpio.gpio_claim_input(handle, int(pin))
                    except Exception:
                        pass
            self._lgpio_mod = lgpio
            self._gpio_handle = handle
        except Exception:
            self._lgpio_mod = None
            self._gpio_handle = None

    def _are_leads_off_gpio(self) -> bool:
        if self._gpio_handle is None or self._lgpio_mod is None:
            return False
        lgpio = self._lgpio_mod
        try:
            for pin in (self._lo_plus_gpio, self._lo_minus_gpio):
                if pin is not None and int(lgpio.gpio_read(self._gpio_handle, int(pin))) == 1:  # type: ignore[attr-defined]
                    return True
        except Exception:
            return False
        return False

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
        self._latest_voltage_v = None
        self._latest_ecg_mv = 0.0
        self._latest_quality_ok = False
        self._latest_leads_off = True
        self._consecutive_bad_samples = 0
        self._contact_log.clear()
        self._bg_thread = threading.Thread(
            target=self._bg_sample_loop,
            name="ads1115-ecg-sampler",
            daemon=True,
        )
        self._bg_thread.start()

    def _process_voltage_locked(self, voltage_v: float, gpio_leads_off: bool) -> tuple[float, bool, bool]:
        rail_low = 0.15
        rail_high = self._vref_v - 0.25
        railed = not np.isfinite(voltage_v) or not (rail_low < voltage_v < rail_high)
        leads_off = bool(gpio_leads_off or railed)
        quality_ok = not leads_off

        off = getattr(self._calibration, "offsets", None)
        ecg_offset = float(getattr(off, "ecg_mv_offset", 0.0) or 0.0)
        if not quality_ok:
            ecg_mv = 0.0
        else:
            ecg_mv = (
                voltage_to_ecg_mv(
                    voltage_v,
                    midrail_v=self._midrail_v,
                    ad8232_gain_v_per_mv=self._ad8232_gain_v_per_mv,
                )
                + ecg_offset
            )
            if not np.isfinite(ecg_mv):
                ecg_mv = 0.0
                quality_ok = False
                leads_off = True
            else:
                ecg_mv = float(np.clip(ecg_mv, -20.0, 20.0))

        with self._lock:
            self._latest_voltage_v = float(voltage_v) if np.isfinite(voltage_v) else 0.0
            self._latest_ecg_mv = ecg_mv
            self._latest_quality_ok = quality_ok
            self._latest_leads_off = leads_off
            now = time.monotonic()
            self._contact_log.append((now, quality_ok))
            while now - self._contact_log[0][0] > _STEADY_CONTACT_SEC:
                self._contact_log.popleft()
            if quality_ok:
                self._consecutive_bad_samples = 0
                self._ecg_buffer.append(ecg_mv)
                self._ecg_timestamps.append(time.monotonic())
            else:
                self._consecutive_bad_samples += 1
                if self._consecutive_bad_samples >= 25:
                    self._ecg_buffer.clear()
                    self._ecg_timestamps.clear()
        return ecg_mv, quality_ok, leads_off

    def _contact_is_steady(self) -> bool:
        with self._lock:
            log = list(self._contact_log)
        if not log or log[-1][0] - log[0][0] < 0.95 * _STEADY_CONTACT_SEC:
            return False
        lost = sum(not ok for _t, ok in log)
        return lost <= _MAX_LOST_CONTACT_FRACTION * len(log)

    def _bg_sample_loop(self) -> None:
        interval = 1.0 / max(20.0, min(self._sample_rate_hz, 128.0))
        io_errors = 0
        next_tick = time.monotonic()
        while not self._stop_event.is_set():
            bus = self._bus
            if bus is None:
                break
            try:
                data = bus.read_i2c_block_data(self.address, _REG_CONVERSION, 2)
                if len(data) != 2:
                    raise SensorIOError("ADS1115 conversion register returned invalid length")
                counts = to_signed_16(data[0], data[1])
                fs_v = _GAIN_FULL_SCALE_V[self._gain]
                v = float((counts / 32768.0) * fs_v)
                voltage_v = v if np.isfinite(v) else 0.0
                gpio_leads_off = self._are_leads_off_gpio()
                self._process_voltage_locked(voltage_v, gpio_leads_off)
                io_errors = 0
            except Exception:
                io_errors += 1
                if io_errors >= 12:
                    self._bus = None
                    break
            next_tick += interval
            remaining = next_tick - time.monotonic()
            if remaining < -0.1:
                next_tick = time.monotonic()
            self._stop_event.wait(max(0.001, remaining))

    def disconnect(self) -> None:
        self._stop_bg_thread()
        if self._gpio_handle is not None and self._lgpio_mod is not None:
            try:
                self._lgpio_mod.gpiochip_close(self._gpio_handle)  # type: ignore[attr-defined]
            except Exception:
                pass
            self._gpio_handle = None
            self._lgpio_mod = None
        super().disconnect()

    def apply_calibration(self, calibration: CalibrationOffsets) -> None:
        self._calibration = calibration

    def _config_word(self) -> int:
        os_bit = 0x8000
        mux_bits = _MUX_SINGLE_ENDED[self._channel] << 12
        pga_bits = _GAIN_PGA_BITS[self._gain] << 9
        mode_bit = 0x0000
        dr_bits = 0x00A0  # 250 SPS, so every ~125 Hz poll returns a fresh conversion
        comp_disable = 0x0003
        return os_bit | mux_bits | pga_bits | mode_bit | dr_bits | comp_disable

    def _configure_device(self, bus: I2CBus) -> None:
        cfg = self._config_word()
        bus.write_i2c_block_data(self.address, _REG_CONFIG, [(cfg >> 8) & 0xFF, cfg & 0xFF])
        bus.read_byte_data(self.address, _REG_CONFIG)
        self._init_leads_off_gpio()
        self._start_bg_thread()

    def _probe_device(self, bus: I2CBus) -> bool:
        val = bus.read_byte_data(self.address, _REG_CONFIG)
        return 0 <= val <= 0xFF

    def read_voltage(self) -> float:
        bus = self._require_bus()
        data = bus.read_i2c_block_data(self.address, _REG_CONVERSION, 2)
        if len(data) != 2:
            raise SensorIOError("ADS1115 conversion register returned invalid length")
        counts = to_signed_16(data[0], data[1])
        fs_v = _GAIN_FULL_SCALE_V[self._gain]
        v = float((counts / 32768.0) * fs_v)
        return v if np.isfinite(v) else 0.0

    def read_sample(self) -> SensorSample:
        self._require_bus()
        bg_active = self._bg_thread is not None and self._bg_thread.is_alive()
        if bg_active:
            if self._latest_voltage_v is None:
                for _ in range(10):
                    if self._latest_voltage_v is not None:
                        break
                    time.sleep(0.005)
            with self._lock:
                if self._latest_voltage_v is None:
                    voltage_v = self.read_voltage()
                    gpio_leads_off = self._are_leads_off_gpio()
                    ecg_mv, quality_ok, leads_off = self._process_voltage_locked(
                        voltage_v, gpio_leads_off
                    )
                else:
                    voltage_v = self._latest_voltage_v
                    ecg_mv = self._latest_ecg_mv
                    quality_ok = self._latest_quality_ok
                    leads_off = self._latest_leads_off
            if quality_ok and not self._contact_is_steady():
                ecg_mv, quality_ok, leads_off = 0.0, False, True
        else:
            voltage_v = self.read_voltage()
            gpio_leads_off = self._are_leads_off_gpio()
            ecg_mv, quality_ok, leads_off = self._process_voltage_locked(
                voltage_v, gpio_leads_off
            )

        ecg_hrv_ms = 0.0
        hr_bpm = 0.0
        if quality_ok:
            trace, fs = self._uniform_trace(_ESTIMATE_WINDOW_SEC)
            hr_bpm = estimate_hr_from_ecg(trace, sample_rate_hz=fs)
            ecg_hrv_ms = estimate_hrv_rmssd_ms(trace, sample_rate_hz=fs) if hr_bpm > 0.0 else 0.0

        vals = {
            "ecg_mv": round(ecg_mv, 4),
            "ecg_hrv_ms": round(ecg_hrv_ms, 2),
            "voltage_v": round(voltage_v, 5),
            "leads_off": 1.0 if leads_off else 0.0,
        }
        if hr_bpm > 0.0:
            vals["hr_bpm"] = round(hr_bpm, 1)
        return SensorSample(
            sensor_type=self.sensor_type,
            timestamp_utc=utc_now(),
            values=vals,
            quality_ok=quality_ok,
            source="hardware",
        )

    def _uniform_trace(self, duration_sec: float) -> tuple[np.ndarray, float]:
        """Resample the newest gap-free samples onto an even grid using their real timestamps.

        Linux never delivers exactly 125 Hz, and assuming it does scales every heart rate.
        """
        with self._lock:
            mv = np.asarray(self._ecg_buffer, dtype=np.float64)
            ts = np.asarray(self._ecg_timestamps, dtype=np.float64)
        fs = self._sample_rate_hz
        empty = np.empty(0, dtype=np.float64)
        if len(ts) < 2 or len(ts) != len(mv):
            return empty, fs
        recent = ts >= ts[-1] - duration_sec
        mv, ts = mv[recent], ts[recent]
        gaps = np.flatnonzero(np.diff(ts) > _MAX_GAP_SEC)
        if len(gaps):
            mv, ts = mv[gaps[-1] + 1 :], ts[gaps[-1] + 1 :]
        span = float(ts[-1] - ts[0]) if len(ts) else 0.0
        if span <= 0.0 or (len(ts) - 1) / span < 60.0:
            return empty, fs
        return np.interp(np.arange(ts[0], ts[-1], 1.0 / fs), ts, mv), fs

    def waveform(self) -> tuple[np.ndarray, float] | None:
        """Return the measured (ECG in mV, sample rate), or None without verified heartbeats."""
        trace, fs = self._uniform_trace(_BUFFER_SEC)
        recent = trace[-int(_ESTIMATE_WINDOW_SEC * fs) :]
        if not self._latest_quality_ok or estimate_hr_from_ecg(recent, sample_rate_hz=fs) <= 0.0:
            return None
        return trace, fs

    def estimate_hr_bpm(self) -> float:
        buf_arr, _fs = self._uniform_trace(_ESTIMATE_WINDOW_SEC)
        return estimate_hr_from_ecg(buf_arr, sample_rate_hz=self._sample_rate_hz)
