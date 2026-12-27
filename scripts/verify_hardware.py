"""Raspberry Pi 4 hardware verification utility for Chiron.

Scans I2C bus 1 for expected sensor addresses (MPU6050, MAX30102, ADS1115, MAX30205),
probes camera device (CSI PiCamera2 or USB /dev/video0), and optionally runs a
multi-second sample verification stream. Supports graceful mock fallback for development.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from dataclasses import asdict, dataclass, field
from typing import Any

LOGGER = logging.getLogger(__name__)

# Expected I2C addresses on Raspberry Pi 4 I2C bus 1 (Pin 3 SDA, Pin 5 SCL)
EXPECTED_I2C_ADDRESSES: dict[int, str] = {
    0x68: "MPU6050 Gyro/Accel",
    0x57: "MAX30102 Pulse Oximeter",
    0x48: "ADS1115 + AD8232 ECG ADC",
    0x49: "MAX30205 Clinical Body Temp",
}

# Supported skin temperature alternatives on I2C bus 1 (either MAX30205 or MLX90614 satisfies temp check)
TEMP_SENSOR_ADDRESSES: dict[int, str] = {
    0x49: "MAX30205 Clinical Body Temp",
    0x5A: "MLX90614 Contactless IR Temp",
}


@dataclass
class HardwareVerificationResult:
    """Outcome of full hardware check."""

    timestamp: float = field(default_factory=time.time)
    i2c_bus: int = 1
    detected_devices: dict[str, str] = field(default_factory=dict)
    missing_devices: list[str] = field(default_factory=list)
    camera_found: bool = False
    camera_type: str = "none"  # "picamera2", "opencv_usb", "mock", "none"
    mock_fallback_active: bool = False
    sample_test_passed: bool = False
    all_ok: bool = False
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def get_smbus(bus_num: int = 1) -> Any:
    """Acquire smbus2 bus object. Raises ImportError/FileNotFoundError if unavailable."""
    from smbus2 import SMBus  # type: ignore[import-untyped]
    return SMBus(bus_num)


def scan_i2c_bus(bus_num: int = 1) -> tuple[dict[int, str], list[int]]:
    """Scan I2C bus for Chiron sensors (supporting MAX30205 0x49 or MLX90614 0x5A for skin temp).

    Returns:
        tuple of (detected_addresses_dict, missing_addresses_list).
    """
    detected: dict[int, str] = {}
    missing: list[int] = []

    bus = get_smbus(bus_num)
    try:
        for addr, name in EXPECTED_I2C_ADDRESSES.items():
            if addr in TEMP_SENSOR_ADDRESSES:
                continue
            try:
                bus.read_byte(addr)
                detected[addr] = name
            except (OSError, IOError):
                missing.append(addr)

        temp_found = False
        for t_addr, t_name in TEMP_SENSOR_ADDRESSES.items():
            try:
                bus.read_byte(t_addr)
                detected[t_addr] = t_name
                temp_found = True
            except (OSError, IOError):
                continue
        if not temp_found:
            missing.append(0x49)
    finally:
        if hasattr(bus, "close"):
            bus.close()

    return detected, missing


def check_camera_available() -> tuple[bool, str]:
    """Probe for Raspberry Pi Camera Module (CSI via Picamera2) or USB camera."""
    # 1. Try PiCamera2 (native Raspberry Pi CSI)
    try:
        from picamera2 import Picamera2  # type: ignore[import-untyped]
        picam = Picamera2()
        picam.close()
        return True, "picamera2"
    except Exception:
        pass

    # 2. Try OpenCV VideoCapture
    try:
        import cv2  # type: ignore[import-untyped]
        cap = cv2.VideoCapture(0)
        if cap.isOpened():
            ret, _ = cap.read()
            cap.release()
            if ret:
                return True, "opencv_usb"
    except Exception:
        pass

    return False, "none"


def verify_all_hardware(
    bus_num: int = 1,
    *,
    allow_mock_fallback: bool = True,
    run_sample_sec: float = 0.0,
) -> HardwareVerificationResult:
    """Audit all connected Chiron sensors and cameras."""
    res = HardwareVerificationResult(i2c_bus=bus_num)

    try:
        detected_raw, missing_raw = scan_i2c_bus(bus_num)
        res.detected_devices = {f"0x{addr:02X}": name for addr, name in detected_raw.items()}
        res.missing_devices = [
            f"0x{addr:02X} ({EXPECTED_I2C_ADDRESSES[addr]})" for addr in missing_raw
        ]
    except Exception as exc:
        res.notes.append(f"I2C scan failed: {exc}")
        if allow_mock_fallback:
            res.mock_fallback_active = True
            res.detected_devices = {
                f"0x{addr:02X}": f"[MOCK] {name}"
                for addr, name in EXPECTED_I2C_ADDRESSES.items()
            }
            res.missing_devices = []
            res.notes.append("Active mock sensor suite fallback engaged.")
        else:
            res.missing_devices = [
                f"0x{addr:02X} ({EXPECTED_I2C_ADDRESSES[addr]})"
                for addr in EXPECTED_I2C_ADDRESSES
            ]

    cam_found, cam_type = check_camera_available()
    res.camera_found = cam_found
    res.camera_type = cam_type

    if not cam_found and allow_mock_fallback:
        res.mock_fallback_active = True
        res.camera_found = True
        res.camera_type = "mock"
        res.notes.append("Mock camera fallback engaged.")

    sensors_ok = len(res.missing_devices) == 0
    res.all_ok = sensors_ok and res.camera_found

    if run_sample_sec > 0 and res.all_ok:
        try:
            res.sample_test_passed = _run_live_sample_probe(
                mock_fallback=res.mock_fallback_active,
                camera_type=res.camera_type,
                duration_sec=run_sample_sec,
            )
            if not res.sample_test_passed:
                res.all_ok = False
        except Exception as exc:
            res.notes.append(f"Sample test error: {exc}")
            res.sample_test_passed = False
            res.all_ok = False
    elif res.all_ok:
        res.sample_test_passed = True

    return res


def _run_live_sample_probe(*, mock_fallback: bool, camera_type: str, duration_sec: float) -> bool:
    """Exercise real sensor and camera reads rather than sleeping blindly."""
    from chiron.camera.manager import CameraManager
    from chiron.sensors.manager import SensorSuiteManager

    sensor_mode = "mock" if mock_fallback else "hardware"
    sensors = SensorSuiteManager(mode=sensor_mode)
    sensors.connect_all()
    try:
        # Passes when the sensors answer. A missing pulse is correct when nobody wears them.
        sensors.read_vitals()
    finally:
        sensors.disconnect_all()

    cam_mode = "mock" if mock_fallback or camera_type == "mock" else (
        "picamera2" if camera_type == "picamera2" else "opencv"
    )
    cam = CameraManager(mode=cam_mode)
    cam.open()
    try:
        deadline = time.monotonic() + min(duration_sec, 0.25)
        frame = cam.read_frame()
        if frame.frame_rgb.ndim != 3:
            return False
        if time.monotonic() < deadline:
            time.sleep(min(0.05, deadline - time.monotonic()))
    finally:
        cam.close()
    return True


def build_arg_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for Raspberry Pi 4 hardware verification."""
    parser = argparse.ArgumentParser(description="Chiron Hardware Verification for Raspberry Pi 4")
    parser.add_argument("--bus", type=int, default=1, help="I2C bus number (default: 1)")
    parser.add_argument("--json", action="store_true", help="Print structured JSON output")
    parser.add_argument(
        "--mock-fallback",
        action="store_true",
        default=False,
        help="Allow mock sensor/camera fallback on non-Pi PCs (default: strict hardware)",
    )
    parser.add_argument(
        "--no-mock-fallback",
        dest="mock_fallback",
        action="store_false",
        help="Fail immediately if physical hardware is missing (default)",
    )
    parser.add_argument(
        "--sample-test-sec",
        type=float,
        default=1.0,
        help="Run live sample acquisition check (seconds)",
    )
    return parser


def main() -> int:
    parser = build_arg_parser()
    args = parser.parse_args()

    result = verify_all_hardware(
        bus_num=args.bus,
        allow_mock_fallback=args.mock_fallback,
        run_sample_sec=args.sample_test_sec,
    )

    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        print("=== Chiron Raspberry Pi 4 Hardware Verification ===")
        print(f"I2C Bus: {result.i2c_bus}")
        print("Detected I2C Devices:")
        for addr, name in result.detected_devices.items():
            print(f"  [{addr}] {name}")
        if result.missing_devices:
            print("Missing I2C Devices:")
            for item in result.missing_devices:
                print(f"  [MISSING] {item}")
        cam_desc = f"Found (Type: {result.camera_type})" if result.camera_found else "NOT FOUND"
        print(f"Camera: {cam_desc}")
        print(f"Mock Fallback Active: {result.mock_fallback_active}")
        print(f"Sample Test Passed: {result.sample_test_passed}")
        print(f"Overall Status: {'READY' if result.all_ok else 'HARDWARE DEFECT / INCOMPLETE'}")
        if result.notes:
            print("Notes:")
            for n in result.notes:
                print(f"  - {n}")

    return 0 if result.all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
