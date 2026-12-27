# Chiron Milestone 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` with `antigravity-orchestrator-worker` module batching and strict TDD (`superpowers:test-driven-development`).

**Goal:** Implement production-grade Raspberry Pi 4 I2C drivers (`MPU6050Driver`, `MAX30102Driver`, `ADS1115GSRDriver`, `MAX30205Driver`) behind `SensorInterface`, a reference-device sensor calibration engine & CLI generating `config/calibration_offsets.json` + report, structured JSONL logging, and `@pytest.mark.hardware` Pi tests.

**Architecture:** All four hardware drivers extend a shared `BaseI2CSensorDriver` backed by a thin `I2CBus` protocol (`SMBusI2CBus` on Linux Pi 4, injectable fake I2C registers in unit tests on Windows PC). `SensorSuiteManager` unifies `MockSensorSuite` and hardware drivers behind identical vitals/IMU window APIs.

**Tech Stack:** Python 3.11, NumPy, Pydantic v2, `smbus2` (lazy runtime import on Pi), pytest (`hardware` marker), Ruff.

## Review Focus

- `smbus2` is Linux-only; importing `chiron.sensors.*` on Windows PC must NEVER fail with `ModuleNotFoundError` unless `SMBusI2CBus.open()` is actually called without `smbus2`.
- `MAX30102Driver` must flag `quality_ok=False` when IR perfusion is too low (finger removed) rather than emitting hallucinated HR/SpO2.
- `ADS1115GSRDriver` must guard against divide-by-zero when ADC voltage approaches `V_ref` (open electrodes).
- `MAX30205Driver` must decode two's-complement negative temperatures cleanly (`0.00390625 C/LSB`).
- `calibrate_sensors.py` must write valid `config/calibration_offsets.json` and a calibration Markdown report without crashing on zero variance or mock runs.

---

### Task M1.1: Shared I2C Bus & Four Wrist Sensor Drivers (`chiron.sensors`)

- **TDD RED:** Write `tests/unit/test_sensor_drivers.py` using an in-memory `FakeI2CBus` simulating exact datasheet registers (`0x68` MPU6050, `0x57` MAX30102, `0x48` ADS1115, `0x49` MAX30205) plus edge cases (wrong WHO_AM_I, finger-off IR DC, open GSR circuit, negative MAX30205 temp).
- **Implement:** `i2c_bus.py`, `mpu6050.py`, `max30102.py`, `ads1115_gsr.py`, `max30205.py`, `manager.py`.
- **Docs:** `docs/modules/sensors.md`.

### Task M1.2: Sensor Calibration & Structured Logging

- **TDD RED:** Write `tests/unit/test_calibration.py` and `tests/unit/test_logging.py`.
- **Implement:** `src/chiron/sensors/calibration.py`, `scripts/calibrate_sensors.py`, `src/chiron/core/logging_utils.py`, `tests/hardware/test_pi_sensors.py`.
- **Docs:** `docs/modules/calibration.md`.
