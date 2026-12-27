import types
from dataclasses import dataclass, field

import numpy as np
import pytest

from chiron.core.config_loader import CalibrationOffsets, load_hardware_pins_config
from chiron.core.schemas import MockProfile, SensorType
from chiron.sensors.ads1115_ecg import ADS1115ECGDriver
from chiron.sensors.i2c_bus import SensorIOError, to_signed_16
from chiron.sensors.manager import SensorSuiteManager
from chiron.sensors.max30102 import MAX30102Driver, estimate_hr_spo2
from chiron.sensors.max30205 import MAX30205Driver
from chiron.sensors.mpu6050 import MPU6050Driver


@dataclass
class FakeI2CBus:
    registers: dict[tuple[int, int], int] = field(default_factory=dict)
    blocks: dict[tuple[int, int], list[int]] = field(default_factory=dict)
    block_queues: dict[tuple[int, int], list[list[int]]] = field(default_factory=dict)
    words: dict[tuple[int, int], int] = field(default_factory=dict)
    writes: list[tuple[int, int, int]] = field(default_factory=list)
    closed: bool = False

    def read_word_data(self, addr: int, reg: int) -> int:
        if (addr, reg) in self.words:
            return self.words[(addr, reg)]
        if (addr, reg) in self.registers:
            return self.registers[(addr, reg)]
        raise OSError(f"Missing fake word ({hex(addr)}, {hex(reg)})")

    def read_byte_data(self, addr: int, reg: int) -> int:
        if (addr, reg) not in self.registers:
            raise OSError(f"Missing fake register ({hex(addr)}, {hex(reg)})")
        return self.registers[(addr, reg)]

    def write_byte_data(self, addr: int, reg: int, val: int) -> None:
        self.registers[(addr, reg)] = val & 0xFF
        self.writes.append((addr, reg, val & 0xFF))

    def read_i2c_block_data(self, addr: int, reg: int, length: int) -> list[int]:
        key = (addr, reg)
        if key in self.block_queues and self.block_queues[key]:
            return self.block_queues[key].pop(0)[:length]
        if key in self.blocks:
            return self.blocks[key][:length]
        raise OSError(f"Missing fake block ({hex(addr)}, {hex(reg)})")

    def write_i2c_block_data(self, addr: int, reg: int, data: list[int]) -> None:
        self.blocks[(addr, reg)] = list(data)

    def close(self) -> None:
        self.closed = True


def test_to_signed_16_handles_negative_values():
    assert to_signed_16(0x00, 0x10) == 16
    assert to_signed_16(0xFF, 0x00) == -256


def test_mpu6050_driver_reads_scaled_sample_and_applies_bias():
    bus = FakeI2CBus(registers={(0x68, 0x75): 0x68})
    # ax=0, ay=0, az=16384 (+1g), temp=0, gx=1310 (+10 dps), gy=0, gz=0
    raw_14 = [
        0x00, 0x00,
        0x00, 0x00,
        0x40, 0x00,
        0x00, 0x00,
        0x05, 0x1E,
        0x00, 0x00,
        0x00, 0x00,
    ]
    bus.blocks[(0x68, 0x3B)] = raw_14
    offsets = CalibrationOffsets(offsets={"gyro_bias_dps": [1.0, 0.0, 0.0]})

    driver = MPU6050Driver(bus_factory=lambda _: bus, calibration=offsets)
    driver.connect()
    assert driver.health_check() is True

    sample = driver.read_sample()
    assert sample.sensor_type == SensorType.MPU6050
    assert sample.values["az_g"] == pytest.approx(1.0, abs=1e-4)
    assert sample.values["gx_dps"] == pytest.approx(9.0, abs=0.05)

    window = driver.read_window(duration_sec=0.05, sample_rate_hz=100.0)
    assert window.shape == (5, 3)

    driver.disconnect()
    assert bus.closed is True


def test_mpu6050_rejects_wrong_who_am_i():
    bus = FakeI2CBus(registers={(0x68, 0x75): 0x99})
    driver = MPU6050Driver(bus_factory=lambda _: bus)
    with pytest.raises(SensorIOError):
        driver.connect()


def test_max30102_hr_spo2_estimation_and_finger_off_guard():
    fs = 100.0
    t = np.arange(0, 8.0, 1.0 / fs)
    # 75 bpm = 1.25 Hz pulse
    ir = 60000.0 + 1200.0 * np.sin(2.0 * np.pi * 1.25 * t)
    red = 55000.0 + 500.0 * np.sin(2.0 * np.pi * 1.25 * t)
    hr_bpm, spo2_pct, quality_ok = estimate_hr_spo2(red, ir, sample_rate_hz=fs)
    assert quality_ok is True
    assert hr_bpm == pytest.approx(75.0, abs=2.5)
    assert 95.0 <= spo2_pct <= 100.0

    # Finger removed -> very low IR DC
    low_ir = np.full(400, 1200.0)
    low_red = np.full(400, 1100.0)
    _, _, no_finger_ok = estimate_hr_spo2(low_red, low_ir, sample_rate_hz=fs)
    assert no_finger_ok is False

    # Driver connects and verifies PART_ID 0xFF == 0x15
    bus = FakeI2CBus(registers={(0x57, 0xFF): 0x15})
    driver = MAX30102Driver(bus_factory=lambda _: bus)
    driver.connect()
    assert driver.health_check() is True


def test_ads1115_ecg_conversion_and_leads_off_guard():
    # Gain=1 -> FS=4.096 V; 2.75 V -> raw = round(2.75 / 4.096 * 32768) = 22000 (0x55F0)
    # With midrail=1.65 V and gain=0.0011 V/mV -> (2.75 - 1.65) / 0.0011 = +1.0 mV?
    # Note: 1.1 V / 0.0011 = 1000 uV = 1.0 mV (if ad8232_gain_v_per_mv=1.1 -> +1.0 mV)
    bus = FakeI2CBus(registers={(0x48, 0x01): 0x85})
    bus.blocks[(0x48, 0x00)] = [0x55, 0xF0]
    driver = ADS1115ECGDriver(
        bus_factory=lambda _: bus,
        vref_v=3.3,
        midrail_v=1.65,
        ad8232_gain_v_per_mv=1.1,
    )
    driver.connect()

    sample = driver.read_sample()
    assert sample.quality_ok is True
    assert sample.values["ecg_mv"] == pytest.approx(1.0, abs=0.02)

    # Rail saturation / leads-off near Vref (~3.29 V -> raw=26320 = 0x66D0)
    bus.blocks[(0x48, 0x00)] = [0x66, 0xD0]
    leads_off_sample = driver.read_sample()
    assert leads_off_sample.quality_ok is False


def test_max30205_temperature_decoding():
    # 36.5 C -> 36.5 / 0.00390625 = 9344 = 0x2480
    bus = FakeI2CBus(registers={(0x49, 0x01): 0x00})
    bus.blocks[(0x49, 0x00)] = [0x24, 0x80]
    driver = MAX30205Driver(bus_factory=lambda _: bus)
    driver.connect()

    sample = driver.read_sample()
    assert sample.quality_ok is True
    assert sample.values["skin_temp_c"] == pytest.approx(36.5, abs=1e-4)

    # Negative two's complement (-1.0 C = 0xFF00) -> quality_ok=False (below skin range)
    bus.blocks[(0x49, 0x00)] = [0xFF, 0x00]
    cold_sample = driver.read_sample()
    assert cold_sample.values["skin_temp_c"] == pytest.approx(-1.0, abs=1e-4)
    assert cold_sample.quality_ok is False


def test_sensor_suite_manager_mock_mode(hardware_pins_path):
    pins = load_hardware_pins_config(hardware_pins_path)
    mgr = SensorSuiteManager(mode="mock", pins_config=pins)
    mgr.connect_all()
    mgr.set_profile(MockProfile.UNFIT_VITALS)
    vitals = mgr.read_vitals()
    assert vitals.spo2_pct < 92.0
    mgr.disconnect_all()


def _build_fake_hardware_bus() -> FakeI2CBus:
    bus = FakeI2CBus(
        registers={
            (0x68, 0x75): 0x68,  # MPU6050 WHO_AM_I
            (0x57, 0xFF): 0x15,  # MAX30102 PART_ID
            (0x57, 0x04): 0x01,  # FIFO WR PTR
            (0x57, 0x06): 0x00,  # FIFO RD PTR
            (0x48, 0x01): 0x85,  # ADS1115 config
            (0x49, 0x01): 0x00,  # MAX30205 config
        },
        blocks={
            (0x68, 0x3B): [0, 0, 0, 0, 0x40, 0, 0, 0, 0x05, 0x1E, 0, 0, 0, 0],
            (0x57, 0x07): [0x00, 0xE0, 0x00, 0x00, 0xF0, 0x00],
            (0x48, 0x00): [0x55, 0xF0],
            (0x49, 0x00): [0x24, 0x80],  # 36.5 C
        },
    )
    return bus


def test_sensor_suite_manager_hardware_mode(hardware_pins_path):
    pins = load_hardware_pins_config(hardware_pins_path)
    bus = _build_fake_hardware_bus()
    mgr = SensorSuiteManager(
        mode="hardware",
        pins_config=pins,
        bus_factory=lambda _: bus,
    )
    mgr.connect_all()
    assert all(mgr.health_check_all().values())

    vitals = mgr.read_vitals()
    assert vitals.skin_temp_c == pytest.approx(36.5, abs=0.1)
    assert vitals.ecg_mv == pytest.approx(1.0, abs=0.1)

    imu = mgr.read_imu_window(duration_sec=0.03, sample_rate_hz=100.0)
    assert imu.shape[1] == 3

    mgr.disconnect_all()


def test_sensor_suite_manager_hardware_degraded_single_sensor_recovery(hardware_pins_path):
    pins = load_hardware_pins_config(hardware_pins_path)
    bus = _build_fake_hardware_bus()
    mgr = SensorSuiteManager(
        mode="hardware",
        pins_config=pins,
        bus_factory=lambda _: bus,
    )
    mgr.connect_all()
    initial_vitals = mgr.read_vitals()
    assert initial_vitals.skin_temp_c == pytest.approx(36.5, abs=0.1)

    # Disconnect MAX30205 mid-stream (remove temperature block)
    del bus.blocks[(0x49, 0x00)]
    del bus.registers[(0x49, 0x01)]

    # A single failed read is bridged briefly, then the lost sensor reads as "not measured"
    assert mgr.read_vitals().skin_temp_c == pytest.approx(36.5, abs=0.1)
    mgr._last_skin_temp = (mgr._last_skin_temp[0] - 10.0, mgr._last_skin_temp[1])
    degraded_vitals = mgr.read_vitals()
    assert degraded_vitals.skin_temp_c is None
    assert degraded_vitals.hr_bpm is None

    # Also simulate MPU6050 failing during read_imu_window
    del bus.blocks[(0x68, 0x3B)]
    empty_imu = mgr.read_imu_window(duration_sec=0.05, sample_rate_hz=100.0)
    assert empty_imu.shape == (0, 3)

    mgr.disconnect_all()


def test_sensor_boundary_and_nan_resilience():
    from chiron.sensors.ads1115_ecg import estimate_hrv_rmssd_ms, voltage_to_ecg_mv
    from chiron.sensors.manager import _measured, _positive

    # 1. ECG voltage conversion with NaN / Inf
    assert voltage_to_ecg_mv(float("nan")) == 0.0
    assert voltage_to_ecg_mv(float("inf")) == 0.0

    # 2. HRV estimation with array containing NaNs and Infs
    corrupted_series = np.array([1.0, np.nan, 2.0, np.inf, 1.5, 0.5, np.nan] * 5)
    # No heartbeat in the data means no HRV, not a textbook default.
    assert estimate_hrv_rmssd_ms(corrupted_series, sample_rate_hz=125.0) == 0.0

    # 3. PPG estimate with division by zero safeguards
    bpm, spo2, ok = estimate_hr_spo2([0.0] * 32, [0.0] * 32, sample_rate_hz=100.0)
    assert ok is False
    assert bpm == 0.0
    assert spo2 == 0.0

    # 4. Invalid or out-of-range values become None; nothing is substituted or clamped
    for bad in (float("nan"), float("inf"), 300.0, -10.0, "invalid", None):
        assert _measured(bad, 0.0, 260.0) is None
    assert _measured(72.0, 0.0, 260.0) == 72.0
    assert _positive(0.0, 260.0) is None


def test_max30102_empty_fifo_does_not_underflow_and_drains_when_samples_arrive():
    # Empty FIFO: wr_ptr == rd_ptr == 0
    bus = FakeI2CBus(
        registers={
            (0x57, 0xFF): 0x15,
            (0x57, 0x04): 0x00,
            (0x57, 0x06): 0x00,
        }
    )
    driver = MAX30102Driver(bus_factory=lambda _: bus)
    driver.connect()

    # Calling read_sample on empty FIFO should not attempt to read (0x57, 0x07)
    sample = driver.read_sample()
    assert sample.quality_ok is False
    assert (0x57, 0x07) not in bus.blocks

    # Now simulate samples arriving: wr_ptr = 1, rd_ptr = 0
    bus.registers[(0x57, 0x04)] = 0x01
    bus.blocks[(0x57, 0x07)] = [0x00, 0xE0, 0x00, 0x00, 0xF0, 0x00]
    sample2 = driver.read_sample()
    assert sample2.values["red_dc"] > 0.0


def test_mpu6050_malformed_bias_offsets_resilience():
    bus = FakeI2CBus(
        registers={(0x68, 0x75): 0x68},
        blocks={(0x68, 0x3B): [0, 0, 0, 0, 0x40, 0, 0, 0, 0x05, 0x1E, 0, 0, 0, 0]},
    )
    # Offsets with incomplete bias vectors (empty lists) constructed without validation
    malformed_offsets = CalibrationOffsets.model_construct(
        offsets=types.SimpleNamespace(gyro_bias_dps=[], accel_bias_g=[])
    )
    driver = MPU6050Driver(bus_factory=lambda _: bus, calibration=malformed_offsets)
    driver.connect()

    sample = driver.read_sample()
    assert sample.sensor_type == SensorType.MPU6050
    assert sample.quality_ok is True
    assert sample.values["az_g"] == pytest.approx(1.0, abs=1e-4)


def test_mpu6500_who_am_i_0x70_connects_successfully():
    bus = FakeI2CBus(
        registers={(0x68, 0x75): 0x70},  # MPU-6500 WHO_AM_I
        blocks={(0x68, 0x3B): [0, 0, 0, 0, 0x40, 0, 0, 0, 0, 0, 0, 0, 0, 0]},
    )
    driver = MPU6050Driver(bus_factory=lambda _: bus)
    driver.connect()
    assert driver.health_check() is True


def test_mlx90614_reads_temperature():
    from chiron.sensors.mlx90614 import MLX90614Driver

    # 36.5 C in raw counts: (36.5 + 273.15) / 0.02 = 15482.5 -> 15483
    # 22.0 C in raw counts: (22.0 + 273.15) / 0.02 = 14757.5 -> 14758
    bus = FakeI2CBus(
        words={
            (0x5A, 0x07): 15483,
            (0x5A, 0x06): 14758,
        }
    )
    driver = MLX90614Driver(bus_factory=lambda _: bus)
    driver.connect()
    sample = driver.read_sample()
    assert sample.sensor_type == SensorType.MAX30205
    assert sample.quality_ok is True
    assert sample.values["skin_temp_c"] == pytest.approx(36.51, abs=0.1)
    assert sample.values["ambient_temp_c"] == pytest.approx(22.01, abs=0.1)


def _encode_18bit_pair(red: int, ir: int) -> list[int]:
    return [
        (red >> 16) & 0x03,
        (red >> 8) & 0xFF,
        red & 0xFF,
        (ir >> 16) & 0x03,
        (ir >> 8) & 0xFF,
        ir & 0xFF,
    ]


def test_max30102_fifo_overflow_recovery_and_25hz_averaged_rate():
    # Hardware configures SMP_AVE=4 (0x4F) on 100 Hz ADC -> 25 Hz FIFO output.
    # Even when OVF_COUNTER > 0 freezes wr_ptr == rd_ptr, draining recovers 32 samples and yields
    # accurate ~75 bpm (1.25 Hz) instead of 4x-inflated 300 bpm.
    fs_fifo = 25.0
    bus = FakeI2CBus(
        registers={
            (0x57, 0xFF): 0x15,
            (0x57, 0x04): 0x00,
            (0x57, 0x05): 0x00,
            (0x57, 0x06): 0x00,
        }
    )
    driver = MAX30102Driver(sample_rate_hz=100.0, bus_factory=lambda _: bus)
    driver.connect()

    # An overflow first, then gap-free batches of 31 samples @ 25 Hz
    for batch in range(10):
        bus.registers[(0x57, 0x04)] = 0x00 if batch == 0 else 31
        bus.registers[(0x57, 0x06)] = 0x00
        bus.registers[(0x57, 0x05)] = 0x05 if batch == 0 else 0x00
        queue = []
        for idx in range(32 if batch == 0 else 31):
            t_sec = (batch * 31 + idx) / fs_fifo
            pulse = np.sin(2.0 * np.pi * 1.25 * t_sec)
            ir_val = int(round(65000 + 1400 * pulse + 40 * idx))  # includes linear drift
            red_val = int(round(58000 + 600 * pulse + 20 * idx))
            queue.append(_encode_18bit_pair(red_val, ir_val))
        bus.block_queues[(0x57, 0x07)] = queue
        sample = driver.read_sample()

    assert bus.registers[(0x57, 0x05)] == 0x00
    assert sample.quality_ok is True
    assert sample.values["hr_bpm"] == pytest.approx(75.0, abs=3.0)
    assert 95.0 <= sample.values["spo2_pct"] <= 100.0


def test_max30102_finger_placement_step_and_removal_reset():
    # Leading open-air samples followed by steady finger contact should isolate the active finger
    # tail cleanly, and a drop back to open air at the end should reset quality_ok=False immediately.
    fs = 25.0
    n_air = 30
    n_finger = 200
    t_f = np.arange(n_finger) / fs
    pulse = np.sin(2.0 * np.pi * 1.2 * t_f)  # 72 bpm
    ir = np.concatenate([np.full(n_air, 1400.0), 62000.0 + 1200.0 * pulse + 30.0 * t_f])
    red = np.concatenate([np.full(n_air, 1200.0), 56000.0 + 500.0 * pulse + 15.0 * t_f])

    hr, spo2, ok = estimate_hr_spo2(red, ir, sample_rate_hz=fs)
    assert ok is True
    assert hr == pytest.approx(72.0, abs=3.0)
    assert 95.0 <= spo2 <= 100.0

    # Finger lifted at end -> immediate invalidation instead of lagging stale average
    ir_lifted = np.concatenate([ir, [1350.0]])
    red_lifted = np.concatenate([red, [1180.0]])
    hr2, spo2_2, ok2 = estimate_hr_spo2(red_lifted, ir_lifted, sample_rate_hz=fs)
    assert ok2 is False
    assert hr2 == 0.0
    assert spo2_2 == 0.0


def test_sensor_suite_manager_auto_reconnects_missing_max30102(hardware_pins_path):
    pins = load_hardware_pins_config(hardware_pins_path)
    bus = _build_fake_hardware_bus()
    # Simulate MAX30102 missing/NACK during initial connect_all()
    del bus.registers[(0x57, 0xFF)]

    mgr = SensorSuiteManager(
        mode="hardware",
        pins_config=pins,
        bus_factory=lambda _: bus,
    )
    mgr.connect_all()
    assert mgr.health_check_all()[SensorType.MAX30102] is False

    # Physically plug MAX30102 back in and reset cooldown for test determinism
    bus.registers[(0x57, 0xFF)] = 0x15
    mgr._last_reconnect_attempt.clear()
    mgr.read_vitals()
    assert mgr.health_check_all()[SensorType.MAX30102] is True
    mgr.disconnect_all()


def test_max30102_suppresses_harmonic_and_respiratory_drift_hallucinations():
    # Simulate 25 Hz FIFO with strong 0.30 Hz respiratory/pressure curvature, 2nd harmonic
    # (150 bpm = 2.50 Hz), and fundamental 75 bpm = 1.25 Hz pulse.
    fs = 25.0
    t = np.arange(150) / fs  # 6.0 s
    resp_drift = 2800.0 * np.sin(2.0 * np.pi * 0.30 * t)
    cardiac_ir = 1200.0 * np.sin(2.0 * np.pi * 1.25 * t) + 1100.0 * np.sin(2.0 * np.pi * 2.50 * t)
    cardiac_red = 500.0 * np.sin(2.0 * np.pi * 1.25 * t) + 450.0 * np.sin(2.0 * np.pi * 2.50 * t)
    ir = 62000.0 + cardiac_ir + resp_drift
    red = 56000.0 + cardiac_red + 0.9 * resp_drift

    hr_bpm, spo2_pct, ok = estimate_hr_spo2(red, ir, sample_rate_hz=fs)
    assert ok is True
    assert hr_bpm == pytest.approx(75.0, abs=3.0)
    assert 95.0 <= spo2_pct <= 100.0


def test_max30102_driver_temporal_smoothing_rejects_single_poll_hr_spike():
    fs_fifo = 25.0
    bus = FakeI2CBus(
        registers={
            (0x57, 0xFF): 0x15,
            (0x57, 0x04): 0x00,
            (0x57, 0x05): 0x00,
            (0x57, 0x06): 0x00,
        }
    )
    driver = MAX30102Driver(sample_rate_hz=100.0, bus_factory=lambda _: bus)
    driver.connect()

    # Warm up clean polls at 72 bpm
    bus.registers[(0x57, 0x04)] = 31
    for step in range(9):
        queue = []
        for idx in range(31):
            t_s = (step * 31 + idx) / fs_fifo
            p = np.sin(2.0 * np.pi * 1.20 * t_s)
            queue.append(_encode_18bit_pair(int(56000 + 500 * p), int(62000 + 1200 * p)))
        bus.block_queues[(0x57, 0x07)] = queue
        sample = driver.read_sample()

    assert sample.values["hr_bpm"] == pytest.approx(72.0, abs=3.0)

    # Inject transient spike burst: must be strongly damped instead of jumping straight to 165 bpm
    driver._red_buf.clear()
    driver._ir_buf.clear()
    spike_q = []
    for idx in range(31):
        t_s = idx / fs_fifo
        p = np.sin(2.0 * np.pi * 2.75 * t_s)  # 165 bpm burst
        spike_q.append(_encode_18bit_pair(int(56000 + 500 * p), int(62000 + 1200 * p)))
    bus.block_queues[(0x57, 0x07)] = spike_q
    spiked = driver.read_sample()
    assert spiked.values["hr_bpm"] < 80.0


def test_ads1115_ecg_does_not_emit_aliased_hr_on_slow_telemetry_polling():
    bus = FakeI2CBus(registers={(0x48, 0x01): 0x85})
    driver = ADS1115ECGDriver(bus_factory=lambda _: bus, sample_rate_hz=125.0)
    driver.connect()

    # Simulate 2 Hz (0.5 s interval) slow telemetry polls with noisy peaks:
    # must NOT emit fake aliased HR (like 175 bpm) or fake HRV spikes.
    base_ts = 1000.0
    for idx in range(25):
        raw = [0x55, 0xF0] if idx % 6 == 0 else [0x33, 0x00]
        bus.blocks[(0x48, 0x00)] = raw
        sample = driver.read_sample()
        # Overwrite recorded timestamps to simulate 0.5 s spacing
        driver._ecg_timestamps[-1] = base_ts + idx * 0.5
        if idx >= 12:
            # Re-evaluate using the slow timestamps on the next step
            pass

    bus.blocks[(0x48, 0x00)] = [0x33, 0x00]
    sample_final = driver.read_sample()
    assert "hr_bpm" not in sample_final.values
    assert sample_final.values["ecg_hrv_ms"] == 0.0


def test_ads1115_upper_rail_and_lower_rail_clamp_leads_off_to_zero_mv():
    bus = FakeI2CBus(registers={(0x48, 0x01): 0x85})
    driver = ADS1115ECGDriver(bus_factory=lambda _: bus, vref_v=3.3)
    driver.connect()

    # Upper op-amp saturation rail (~3.12 V -> raw 24960 = 0x6180)
    bus.blocks[(0x48, 0x00)] = [0x61, 0x80]
    upper = driver.read_sample()
    assert upper.quality_ok is False
    assert upper.values["ecg_mv"] == 0.0
    assert upper.values["ecg_hrv_ms"] == 0.0
    assert upper.values["leads_off"] == 1.0

    # Lower rail (~0.00 V)
    bus.blocks[(0x48, 0x00)] = [0x00, 0x00]
    lower = driver.read_sample()
    assert lower.quality_ok is False
    assert lower.values["ecg_mv"] == 0.0
    assert lower.values["ecg_hrv_ms"] == 0.0
    assert lower.values["leads_off"] == 1.0


def test_mlx90614_rejects_smbus_error_bit_and_preserves_last_valid_temp():
    from chiron.sensors.mlx90614 import MLX90614Driver

    bus = FakeI2CBus(
        words={
            (0x5A, 0x07): 15483,  # 36.51 C
            (0x5A, 0x06): 14758,  # 22.01 C
        }
    )
    driver = MLX90614Driver(bus_factory=lambda _: bus)
    driver.connect()
    valid = driver.read_sample()
    assert valid.quality_ok is True
    assert valid.values["skin_temp_c"] == pytest.approx(36.51, abs=0.1)

    # Simulate SMBus glitch setting bit 15 error flag (0xFFFF)
    bus.words[(0x5A, 0x07)] = 0xFFFF
    glitch = driver.read_sample()
    assert glitch.quality_ok is False
    assert glitch.values["skin_temp_c"] == pytest.approx(36.51, abs=0.1)

    # Single >8C jump spike must be gated until confirmed by a second consistent reading
    bus.words[(0x5A, 0x07)] = 14658  # ~20.01 C (delta > 8C)
    spike = driver.read_sample()
    assert spike.quality_ok is False
    assert spike.values["skin_temp_c"] == pytest.approx(36.51, abs=0.1)

    confirmed = driver.read_sample()
    assert confirmed.quality_ok is True
    assert confirmed.values["skin_temp_c"] < 36.51


def _encode_max30100_pair(red: int, ir: int) -> list[int]:
    # MAX30100 FIFO emits IR[15:0] followed by RED[15:0]
    return [
        (ir >> 8) & 0xFF,
        ir & 0xFF,
        (red >> 8) & 0xFF,
        red & 0xFF,
    ]


def test_max30100_autodetect_decodes_4byte_fifo_at_50hz():
    bus = FakeI2CBus(
        registers={
            (0x57, 0xFF): 0x11,  # MAX30100 PART_ID
            (0x57, 0x02): 0,
            (0x57, 0x03): 0,
            (0x57, 0x04): 0,
        }
    )
    driver = MAX30102Driver(bus_factory=lambda _: bus, led_brightness=60, sample_rate_hz=100.0)
    driver.connect()

    assert driver._chip_variant == "MAX30100"
    assert bus.registers[(0x57, 0x07)] == 0x43  # 50 Hz, 16-bit high-res
    assert bus.registers[(0x57, 0x09)] == 0x55  # 17.4 mA red/ir nibble
    assert bus.registers[(0x57, 0x06)] == 0x03  # SpO2 + HR mode

    # Feed 12 seconds of clean 75 bpm PPG at 50 Hz in chunks of 16 FIFO slots
    fs = 50.0
    total = int(12.0 * fs)
    idx = 0
    sample = None
    while idx < total:
        chunk = []
        n_chunk = min(15, total - idx)
        for _ in range(n_chunk):
            t_s = idx / fs
            p = np.sin(2.0 * np.pi * 1.25 * t_s)
            chunk.append(_encode_max30100_pair(int(22000 + 200 * p), int(26000 + 500 * p)))
            idx += 1
        bus.registers[(0x57, 0x02)] = n_chunk
        bus.registers[(0x57, 0x04)] = 0
        bus.block_queues[(0x57, 0x05)] = chunk
        sample = driver.read_sample()

    assert sample is not None
    assert sample.quality_ok is True
    assert sample.values["hr_bpm"] == pytest.approx(75.0, abs=3.0)
    assert 94.0 <= sample.values["spo2_pct"] <= 100.0





