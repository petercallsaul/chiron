# Module Guide: Cross-Platform Camera Drivers (`chiron.camera`)

## What It Does
This module provides one unified [`CameraInterface`](../../src/chiron/camera/interfaces.py) contract across three interchangeable camera implementations:

- [`MockCamera`](../../src/chiron/camera/mock_camera.py): Deterministic simulator generating synthetic frames and repeatable camera failure scenarios (`dark`, `no_face`, `tilted`, `high_motion`) on Windows PC and CI.
- [`OpenCVCamera`](../../src/chiron/camera/opencv_camera.py): Universal webcam driver using OpenCV (`CAP_DSHOW` on Windows, V4L2 on Raspberry Pi 4 USB webcams) that converts BGR frames to RGB and computes mean brightness (`luma_mean`).
- [`PiCamera2Driver`](../../src/chiron/camera/picamera2_driver.py): Native Raspberry Pi 4 CSI camera driver that lazy-imports `picamera2` inside `open()` so Windows machines never crash on import.
- [`CameraManager`](../../src/chiron/camera/manager.py): Single entry point that picks `"mock"`, `"opencv"`, `"picamera2"`, or `"auto"` based on OS and hardware config ([`hardware_pins.yaml`](../../config/hardware_pins.yaml)).

---

## Why It Exists
Chiron must run natively on Windows developer laptops **and** on the Raspberry Pi 4 bedside unit. Keeping every camera backend behind `CameraInterface` means computer vision algorithms (`quality_gate`, `face_metrics`, `hands_tremor`, `rppg`) receive identical RGB `CameraFrame` objects regardless of where the app runs—and **zero video is ever written to disk**.

---

## Key Formulas & Thresholds

- **Image Color Conversion:** OpenCV captures pixels in `BGR` order; Chiron immediately converts them via `cv2.cvtColor(..., cv2.COLOR_BGR2RGB)` into standard `RGB` arrays (`uint8`).
- **Mean Scene Brightness (`luma_mean`):** Average pixel intensity in $[0, 255]$ used directly by the C5 Quality Gate.
- **Target Resolution & Rate (`config/hardware_pins.yaml`):** `640 x 480` at `30 fps` (fast enough for real-time 30 Hz processing on a Raspberry Pi 4 CPU without dropping frames).

---

## How It Is Tested
- **Unit tests ([`test_camera_drivers.py`](../../tests/unit/test_camera_drivers.py)):** Injects `_FakeVideoCapture` and a simulated missing `picamera2` module to verify BGR-to-RGB color channel ordering, `luma_mean` calculation, `CameraIOError` on missing devices, and `CameraManager` backend switching.
- **Hardware smoke test ([`test_pi_camera.py`](../../tests/hardware/test_pi_camera.py)):** Marked `@pytest.mark.hardware`; skipped offline and executed when a physical USB or CSI camera is plugged in.

---

## Likely Judge Questions & Strong Answers

**Q: Why use OpenCV `BGR -> RGB` conversion instead of reading frames straight into MediaPipe?**  
A: OpenCV defaults to BGR channel order, whereas MediaPipe expects RGB. Explicit conversion inside [`OpenCVCamera`](../../src/chiron/camera/opencv_camera.py) prevents subtle red/blue channel swaps across all downstream modules.

**Q: How does `PiCamera2Driver` avoid crashing when the app runs on Windows?**  
A: `from picamera2 import Picamera2` is deferred inside `open()`. Simply importing Chiron or running automated Windows tests never loads Linux-only CSI libraries.

**Q: Does the camera save video clips during screening?**  
A: No. `CameraFrame` objects stay transiently in RAM, extract numeric features only, and are discarded immediately for surgeon privacy.
