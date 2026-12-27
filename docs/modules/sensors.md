# Module Guide: Wrist Sensor Drivers (`chiron.sensors`)

## What It Does
This module talks to all four wrist-worn physical sensors on the Raspberry Pi 4 over a single two-wire **I2C1 bus** (GPIO 2 SDA, GPIO 3 SCL), while letting the exact same application code run seamlessly on Windows using the deterministic `mock` simulator:

| Chip | I2C Address | What It Measures | Driver Class |
| :--- | :--- | :--- | :--- |
| **MPU6050** | `0x68` | Hand rotation rate (deg/s) & tilt acceleration (g) | [`MPU6050Driver`](../../src/chiron/sensors/mpu6050.py) |
| **MAX30102** | `0x57` | Heart rate (BPM) & blood oxygen (`SpO2 %`) via Red/IR PPG | [`MAX30102Driver`](../../src/chiron/sensors/max30102.py) |
| **ADS1115 + AD8232 ECG** | `0x48` | Single-lead ECG (`mV`) & beat-to-beat HRV (`ms`) | [`ADS1115ECGDriver`](../../src/chiron/sensors/ads1115_ecg.py) |
| **MAX30205** | `0x49` | Clinical skin temperature (`C`) | [`MAX30205Driver`](../../src/chiron/sensors/max30205.py) |

[`SensorSuiteManager`](../../src/chiron/sensors/manager.py) wraps either the four real I2C drivers (`mode="hardware"`) or [`MockSensorSuite`](../../src/chiron/sensors/mock_sensors.py) (`mode="mock"`) behind identical calls (`connect_all`, `read_vitals`, `read_imu_window`, `apply_calibration`).

---

## Why It Exists
- **Zero Arduino dependency:** Every sensor connects directly to the Raspberry Pi 4 hardware I2C pins.
- **Cross-platform safety:** Windows laptops do not have Linux `/dev/i2c-1` ports. By lazy-importing `smbus2` inside [`SMBusI2CBus`](../../src/chiron/sensors/i2c_bus.py) and isolating bus calls behind the `I2CBus` protocol, all sensor math, fault guards, and byte conversions run on Windows during development and automated CI tests without failing imports.
- **Bad-contact protection:** If a finger slips off the MAX30102 or an AD8232 ECG lead detaches (rail saturation), the driver flags `quality_ok=False` instead of feeding impossible numbers into the readiness score.

---

## Key Formulas & Thresholds

1. **Two's-Complement 16-bit Decoding (`to_signed_16`):**
   $$\text{raw} = (\text{MSB} \ll 8) \mid \text{LSB}, \quad \text{signed} = \text{raw} - 65536 \text{ if } \text{raw} \ge 32768$$

2. **MPU6050 Scaling (`+/- 250 dps`, `+/- 2g` default):**
   $$\omega_i = \frac{\text{raw}_{i}}{131.0} - \text{bias}_{\text{gyro}, i}, \qquad a_i = \frac{\text{raw}_{i}}{16384.0} - \text{bias}_{\text{accel}, i}$$

3. **MAX30102 Heart Rate & SpO2 (`estimate_hr_spo2`):**
   - **Finger-on guard:** Requires $\text{IR}_{\text{DC}} \ge 5000$ counts and $\text{Red}_{\text{DC}} \ge 1000$ counts; otherwise returns `quality_ok=False`.
   - **Heart rate:** Finds peak spectral magnitude of the zero-mean Hann-windowed IR AC waveform inside the human cardiac band $0.6\text{--}3.5\text{ Hz}$ ($36\text{--}210\text{ BPM}$), refined with parabolic sub-bin interpolation.
   - **Blood oxygen (`SpO2`):** Beer-Lambert ratio-of-ratios approximation:
     $$R = \frac{\text{Red}_{\text{AC,RMS}} / \text{Red}_{\text{DC}}}{\text{IR}_{\text{AC,RMS}} / \text{IR}_{\text{DC}}}, \qquad \text{SpO}_2 = \text{clip}(110 - 25R,\; 70,\; 100)$$

4. **ADS1115 + AD8232 Single-Lead ECG (`3.3V` Analog):**
   - Converts 16-bit ADC counts at Gain=1 ($\pm 4.096\text{ V}$ full-scale) to voltage $V_{\text{out}} = \text{raw} \times \frac{4.096}{32768}$.
   - Centered around the AD8232 midrail reference ($V_{\text{mid}} = 1.65\text{ V}$, nominal gain $G_{\text{ecg}} = 1.1\text{ V/mV}$):
     $$V_{\text{ECG}}(\text{mV}) = \frac{V_{\text{out}} - V_{\text{mid}}}{G_{\text{ecg}}} + \text{offset}_{\text{ecg}}$$
   - **Leads-off / rail guard:** Marks `quality_ok=False` whenever $V_{\text{out}} \le 0.05\text{ V}$ or $V_{\text{out}} \ge V_{\text{ref}} - 0.05\text{ V}$, and computes rolling beat-to-beat RMSSD HRV (`ecg_hrv_ms`).

5. **MAX30205 Skin Temperature:**
   $$T_{\text{skin}} = \text{signed}_{16} \times 0.00390625\text{ }^\circ\text{C} + \text{offset}_{\text{temp}}$$
   Marks `quality_ok=False` if temperature falls outside physiological skin bounds ($20\text{--}45\text{ }^\circ\text{C}$).

---

## How It Is Tested
- **Unit tests (`tests/unit/test_sensor_drivers.py`):** Uses an in-memory `FakeI2CBus` that injects exact register bytes, `WHO_AM_I` (`0x68`) / `PART_ID` (`0x15`) mismatch errors, synthetic $75\text{ BPM}$ Red/IR sine waves, finger-off flatline signals, ADS1115 rail-saturated voltage (`3.29 V`), and negative MAX30205 temperatures (`-1.0 C`).
- **Pi 4 Hardware test (`tests/hardware/test_pi_sensors.py`):** Marked `@pytest.mark.hardware`; skipped automatically on Windows and run directly on the Raspberry Pi 4 when physical chips are wired to `I2C1`.

---

## Likely Judge Questions & Strong Answers

**Q: Why connect four sensors to the same two GPIO pins (`GPIO 2` and `GPIO 3`) without conflicts?**  
A: I2C is an addressed shared bus. Each chip has a unique 7-bit hardware address (`0x68`, `0x57`, `0x48`, `0x49`), so the Raspberry Pi master addresses one sensor at a time over the same `SDA/SCL` lines.

**Q: Why verify `WHO_AM_I` (`0x68`) and `PART_ID` (`0x15`) during `connect()`?**  
A: It guarantees fail-fast fault detection at startup: if a wire comes loose or the wrong module is plugged into the bus, Chiron catches the hardware fault immediately instead of logging garbage numbers as surgical vitals.

**Q: Why is there a separate `quality_ok` check for finger-off or detached AD8232 ECG leads?**  
A: In safety-critical screening, an unplugged sensor must turn into an explicit `"UNCERTAIN"` or `"MISSING"` warning rather than silently pretending the surgeon has a heart rate of zero or zero stress.
