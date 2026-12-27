# Sensor Calibration, Reference Devices & Offset Report

- **Generated (UTC):** `2026-11-30T19:41:59+00:00`
- **Calibration Execution Status:** `pending_hardware_run`
- **Config File Reference (`config/calibration_offsets.json`):** `reference_device = "uncalibrated_default"`, `calibrated_at_utc = None`

## 1. Executive Summary
All physical sensors apply zero-point and bias offsets loaded from `config/calibration_offsets.json` via `SensorSuiteManager`. In the current repository state, `config/calibration_offsets.json` contains **uncalibrated default zero offsets** (`reference_device: "uncalibrated_default"`); live reference calibration on Raspberry Pi 4 hardware is **`pending_hardware_run`**.

## 2. Target Hardware Calibration Matrix (`config/hardware_pins.yaml`, I2C Bus `1`)
| Sensor (`Address`) | Parameter | Planned Reference Instrument | Calibration Function (`chiron.sensors.calibration`) | Status |
| :--- | :--- | :--- | :--- | :--- |
| **MPU6050** (`0x68`) | Gyro & Accel zero-bias | Stationary bench surface (0°/s, 1g) | `calibrate_gyro_accel_bias()` | `pending_hardware_run` |
| **MAX30102** (`0x57`) | HR & SpO2 offset | Clinical pulse oximeter (e.g., Masimo Radical-7) | `calibrate_scalar_offsets()` | `pending_hardware_run` |
| **ADS1115 + AD8232 ECG** (`0x48`) | `3.3V` midrail (`1.65 V`, `1.1 V/mV`) | Calibrated single-lead ECG simulator / midrail short (`0.0 mV`) | `calibrate_scalar_offsets()` | `pending_hardware_run` |
| **MAX30205 / MLX90614** (`0x49` / `0x5A`) | Skin temperature offset | Calibrated IR / immersion reference thermometer | `calibrate_scalar_offsets()` | `pending_hardware_run` |

## 3. Current `config/calibration_offsets.json` Snapshot
```json
{
  "schema_version": "1.0",
  "calibrated_at_utc": null,
  "reference_device": "uncalibrated_default",
  "offsets": {
    "hr_bpm_offset": 0.0,
    "spo2_pct_offset": 0.0,
    "skin_temp_c_offset": 0.0,
    "ecg_mv_offset": 0.0,
    "gyro_bias_dps": [
      0.0,
      0.0,
      0.0
    ],
    "accel_bias_g": [
      0.0,
      0.0,
      0.0
    ]
  }
}
```

## 4. How to Run Live Hardware Calibration on Pi 4
```bash
python -m pytest tests/unit/test_calibration.py -v
python -c "from pathlib import Path; from chiron.sensors.manager import SensorSuiteManager; from chiron.sensors.calibration import run_calibration_session; print('Connect Pi 4 I2C bus 1 and invoke run_calibration_session()')"
```
