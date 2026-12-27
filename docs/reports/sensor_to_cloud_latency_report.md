# End-to-End Latency, Timing Budget & Offline Sync Report

- **Generated (UTC):** `2026-11-30T19:41:59+00:00`
- **Pi 4 I2C & CSI Hardware Latency Status:** `pending_hardware_run`
- **Local SQLite (`OfflineSyncQueue`) Latency Status:** `measured_on_host` (20 writes)
- **Cloud Firestore Probe Status:** `skipped_in_offline_run`

## 1. Configured Protocol Timing Budget (`config/chiron_thresholds.yaml`)
| Protocol Window | Configured Budget | Hardware 1.0x Wall-Clock Status | Purpose |
| :--- | :--- | :--- | :--- |
| Consent + C5 Quality Gate + Dispatch Headroom | `10 s` | `pending_hardware_run` | Identity tap, lighting/pose verification, alert dispatch |
| Baseline Vitals & ECG HRV | `30 s` | Fixed sample window | HR, SpO2, Skin Temp, AD8232 ECG & HRV collection |
| Hand Tremor Test | `20 s` | Fixed sample window | 4-12 Hz MPU6050 FFT + C4 hand cross-check |
| Facial Alertness | `30 s` | Fixed sample window | C1-C3 EAR, blink rate, PERCLOS, yawns, head droop |
| **Total Max Allowed Protocol Budget** | **`<= 90 s`** | **`80 s` scheduled windows (+ `10 s` margin)** | Compliant with `<= 90 s` architectural budget |

## 2. Sensor-to-Sidecar Bus Budget (`config/hardware_pins.yaml`, I2C Bus `1`)
| Peripheral (`Address`) | Configured Sample Rate | Period Budget | Measured Pi 4 Latency | Status |
| :--- | :--- | :--- | :--- | :--- |
| **MPU6050** (`0x68`) | `100.0 Hz` | `10.0 ms` | `pending_hardware_run` | `pending_hardware_run` |
| **MAX30102** (`0x57`) | `100.0 Hz` | `10.0 ms` | `pending_hardware_run` | `pending_hardware_run` |
| **ADS1115 + AD8232 ECG** (`0x48`) | `125.0 Hz` | `8.0 ms` | `pending_hardware_run` | `pending_hardware_run` |
| **MAX30205** (`0x49`) | `5.0 Hz` | `200.0 ms` | `pending_hardware_run` | `pending_hardware_run` |
| **Camera (640x480)** | `30 FPS` | `33.3 ms` | `pending_hardware_run` | `pending_hardware_run` |

## 3. Measured Offline Sync Queue & Cloud Probe Telemetry
- **SQLite `OfflineSyncQueue` Enqueue Latency (`20` temp writes):**
  - Min: **`3.938 ms`**
  - Median: **`4.947 ms`**
  - 95th Percentile (P95): **`6.668 ms`**
- **Cloud Firestore Read-Only Probe:** **skipped_in_offline_run** (Network cloud probe disabled (pass --probe-cloud or run CLI directly).)
- **Zero-Loss Offline Buffering:** Verified via unit tests (`tests/unit/test_sync_queue.py`) simulating network loss and automatic flush on reconnection.

## 4. Verification Commands
```bash
python -m pytest tests/integration/test_screening_flow.py tests/unit/test_sync_queue.py -v
```
