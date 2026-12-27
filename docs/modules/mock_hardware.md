# Module Guide: Mock Hardware (`chiron.sensors` & `chiron.camera` Interfaces)

## What It Does
This module creates two universal contracts—`SensorInterface` and `CameraInterface`—plus simulator versions (`MockSensorSuite` and `MockCamera`) that behave just like the real Raspberry Pi 4 sensors and camera.

## Why It Exists
You cannot plug a Raspberry Pi I2C wristband into a Windows laptop, yet the entire screening pipeline, UI, and tests must work natively on Windows and be testable without hardware. Because both real drivers (M1/M2) and mock simulators obey the exact same Python interface, the rest of Chiron does not care where the numbers come from.

## Key Formulas & Simulation Rules
- **Simulated Tremor Waveforms:** During the 20-second tremor window, `MockSensorSuite.read_imu_window()` generates:
  $$\omega_x(t) = A \sin(2\pi f t) + \epsilon(t) - b_x$$
  where `FIT` uses gentle sway ($A = 0.6^\circ/\text{s}$, $f = 1.2\text{ Hz}$) and `UNFIT_TREMOR` injects a strong $6.5\text{ Hz}$ physiological/pathological tremor ($A = 18.0^\circ/\text{s}$) right inside the 4–12 Hz band.
- **Calibration Offset Application:** Corrected reading $= \text{raw reading} + \text{saved offset}$ (and for gyroscope bias: $\omega_{\text{corrected}} = \omega_{\text{raw}} - b_{\text{bias}}$).
- **Camera Defect Injection:** `MockCamera.set_defect()` switches synthetic image brightness (`DARK` mean luma `~22 < 55`), missing face (`NO_FACE`), tilted head (`28°` yaw > `18°`), or blur/motion (`24 px > 12 px`) so we can prove the quality gate rejects bad frames.

## How It Is Tested
- `tests/unit/test_mock_sensors.py`: Confirms all four sensors implement `SensorInterface`, switching `MockProfile` visibly shifts HR/SpO2/ECG HRV/gyro output, and calibration offsets shift readings accurately.
- `tests/unit/test_mock_camera.py`: Verifies RGB frame shape, dtype (`uint8`), brightness changes under `DARK`, and metadata flags under `NO_FACE`.

## Likely Judge Questions & Answers
1. **Q: Are mock sensors "fake data" used to train your AI models?**  
   **A:** No! We never train AI models on simulated data. AI models are trained strictly on public datasets (UTA-RLDD and WESAD). `MockSensorSuite` is only a software test harness so we can test the app on a PC without the Pi attached.
2. **Q: How do you prove outputs change when inputs change?**  
   **A:** Switching `MockProfile` from `fit` to `unfit_vitals` or `unfit_tremor` immediately drops SpO2 below 92% or spikes 6.5 Hz gyro amplitude by >3x, which flows all the way to the live dashboard and fusion verdict.
