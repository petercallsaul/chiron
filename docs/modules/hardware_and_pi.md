# Module Guide: Raspberry Pi 4 Hardware Integration & Electrical Safety

## 1. What is This Module?
The **Raspberry Pi 4 Hardware Module** (`scripts/setup_raspberry_pi.sh`, `scripts/verify_hardware.py`, `scripts/run_sidecar.py`, `config/hardware_pins.yaml`) manages the physical embedded computing platform, I2C sensor bus communication, camera interface, and system services for the standalone Chiron pre-op kiosk.

---

## 2. Hardware Architecture & Pin Mapping

The Raspberry Pi 4 Model B communicates with four physical sensors via a shared 400 kHz Fast-Mode **I2C Bus 1** and connects to the official Raspberry Pi Camera Module v2/v3 via a dedicated MIPI CSI-2 ribbon cable.

```
       Raspberry Pi 4 40-Pin Header
       ┌──────────────────────────┐
 Pin 1 │ [3.3V Power] ────────────┼──▶ Power to MPU6050, MAX30102, ADS1115, MAX30205
 Pin 3 │ [GPIO 2 / I2C1 SDA] ─────┼──▶ Shared I2C Data Line (with 4.7k pull-up)
 Pin 5 │ [GPIO 3 / I2C1 SCL] ─────┼──▶ Shared I2C Clock Line (400 kHz)
 Pin 6 │ [GND Ground] ────────────┼──▶ Common Ground Reference
       └──────────────────────────┘
```

### Sensor Address Map
| Sensor | I2C Hex Address | Target Physiological Parameter | Sample Rate |
| :--- | :--- | :--- | :--- |
| **MPU6050** | `0x68` | 3-axis angular velocity (tremor FFT) & acceleration | 100 Hz |
| **MAX30102** | `0x57` | Photoplethysmography (Heart Rate, SpO2) | 100 Hz |
| **ADS1115 + AD8232** | `0x48` | 16-bit ADC reading AD8232 Single-Lead ECG (`3.3V` analog) | 125 Hz |
| **MAX30205** | `0x49` | Clinical skin temperature ($\pm 0.1^\circ\text{C}$ ASTM) | 5 Hz |
| **PiCamera v2/v3** | CSI Bus | Face tracking (C1-C3), Hand steadiness (C4), Quality (C5) | 30 FPS |

---

## 3. Low-Voltage Electrical Safety & Power Design
In hospital and pre-operative scrub areas, electrical safety is paramount:
1. **Low-Voltage Isolation:** Chiron operates entirely on **5.0V DC** (USB-C) and **3.3V DC** (sensor logic). It is completely isolated from 110V/220V AC mains electricity.
2. **Battery Power Option:** The kiosk is designed to run from an internal 5V/3A LiFePO4 battery pack or standard USB-C PD power bank, providing up to 8 hours of untethered operation.
3. **Current Limiting:** Total sensor current draw across all 4 I2C devices is $< 35\text{ mA}$ at 3.3V, well within the Pi 4's 50 mA 3.3V rail limit.
4. **Patient Safety Standard Rationale:** Using battery-powered low voltage eliminates ground-fault loop hazards and leakage current risks in scrub-room environments, aligning with IEC 60601-1 principles for medical electrical equipment.

---

## 4. Software Setup & Services
On Raspberry Pi OS (64-bit):
```bash
# 1. Run automated hardware provisioning (installs APT, udev rules, systemd service)
sudo bash scripts/setup_raspberry_pi.sh

# 2. Run strict hardware diagnostic probe (pass --mock-fallback for PC dev without hardware)
python scripts/verify_hardware.py

# 3. Check background sidecar status
sudo systemctl status chiron-sidecar
```

### Systemd Service Configuration (`/etc/systemd/system/chiron-sidecar.service`)
`scripts/setup_raspberry_pi.sh` generates this managed system daemon template (replacing `<CURRENT_USER>` and `<CHIRON_DIR>` with the provisioning user and checkout path) with automatic restart on failure:
```ini
[Unit]
Description=Chiron Acute Pre-Op Fitness Screening Engine Sidecar
After=network.target

[Service]
Type=simple
User=<CURRENT_USER>
WorkingDirectory=<CHIRON_DIR>
Environment="PYTHONUNBUFFERED=1"
Environment="CHIRON_MODE=hardware"
Environment="CHIRON_API_HOST=127.0.0.1"
Environment="CHIRON_API_PORT=8765"
ExecStart=<CHIRON_DIR>/.venv/bin/python scripts/run_sidecar.py --mode hardware --host 127.0.0.1 --port 8765
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

---

## 5. Science Fair Judge Q&A

### Q1: How does the software run on a standard PC if hardware is not connected?
> **Answer:** Chiron includes a dual-mode hardware abstraction architecture (`SensorSuiteManager` and `CameraManager`). When launched with `--mode mock` (or when running on Windows/macOS), the system seamlessly routes through physical sensor simulators that reproduce genuine biometric waveforms, tremor harmonics, and facial video without changing any downstream algorithmic code.

### Q2: What prevents bus contention with multiple sensors sharing the same I2C lines?
> **Answer:** Each sensor possesses a unique 7-bit hardware I2C address (`0x68`, `0x57`, `0x48`, `0x49`). The Raspberry Pi's hardware I2C controller addresses each peripheral sequentially via time-division multiplexing. Total bus utilization at 400 kHz Fast-Mode is under $12\%$, leaving ample timing margin.

---

## 6. Verification Commands
```bash
# Verify Pi hardware scripts and address tables:
python -m pytest tests/unit/test_pi_hardware_scripts.py -v

# Run live hardware scan on PC with mock fallback:
python scripts/verify_hardware.py --mock-fallback
```

## MediaPipe Tasks Model Provisioning (Raspberry Pi 4)

- `scripts/setup_raspberry_pi.sh` checks `$CHIRON_DIR/models/face_landmarker.task` and `$CHIRON_DIR/models/hand_landmarker.task` during provisioning and downloads missing `.task` bundles from Google Storage into `models/` when internet access is available so offline Pi screening boots cleanly without runtime downloads.
