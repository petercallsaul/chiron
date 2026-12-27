"""Unit tests for Raspberry Pi 4 hardware verification and sidecar launcher scripts."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts.run_sidecar import build_arg_parser
from scripts.verify_hardware import (
    EXPECTED_I2C_ADDRESSES,
    HardwareVerificationResult,
    scan_i2c_bus,
    verify_all_hardware,
)


def test_expected_i2c_addresses_match_hardware_pins():
    """Verify I2C address constants match Chiron hardware specifications."""
    assert EXPECTED_I2C_ADDRESSES == {
        0x68: "MPU6050 Gyro/Accel",
        0x57: "MAX30102 Pulse Oximeter",
        0x48: "ADS1115 + AD8232 ECG ADC",
        0x49: "MAX30205 Clinical Body Temp",
    }


def test_scan_i2c_bus_with_mocked_smbus():
    """Test I2C scanning when smbus2 is mocked with detected addresses."""
    mock_bus = MagicMock()
    # Simulate devices at 0x68, 0x57, 0x48, 0x49 responding without error, others throwing OSError
    def fake_read_byte(addr):
        if addr in (0x68, 0x57, 0x48, 0x49):
            return 0
        raise OSError("Device not found")

    mock_bus.read_byte.side_effect = fake_read_byte

    with patch("scripts.verify_hardware.get_smbus", return_value=mock_bus):
        detected, missing = scan_i2c_bus(bus_num=1)
        assert set(detected.keys()) == {0x68, 0x57, 0x48, 0x49}
        assert missing == []


def test_scan_i2c_bus_accepts_mlx90614_as_temp_sensor():
    """Verify MLX90614 (0x5A) satisfies skin temperature sensor detection without flagging 0x49."""
    mock_bus = MagicMock()

    def fake_read_byte(addr):
        if addr in (0x68, 0x57, 0x48, 0x5A):
            return 0
        raise OSError("Device not found")

    mock_bus.read_byte.side_effect = fake_read_byte

    with patch("scripts.verify_hardware.get_smbus", return_value=mock_bus):
        detected, missing = scan_i2c_bus(bus_num=1)
        assert set(detected.keys()) == {0x68, 0x57, 0x48, 0x5A}
        assert missing == []


def test_scan_i2c_bus_reports_missing_devices():
    """Test I2C scanning when some devices are missing."""
    mock_bus = MagicMock()
    # Only MPU6050 and ADS1115 present
    def fake_read_byte(addr):
        if addr in (0x68, 0x48):
            return 0
        raise OSError("Device not found")

    mock_bus.read_byte.side_effect = fake_read_byte

    with patch("scripts.verify_hardware.get_smbus", return_value=mock_bus):
        detected, missing = scan_i2c_bus(bus_num=1)
        assert set(detected.keys()) == {0x68, 0x48}
        assert 0x57 in missing
        assert 0x49 in missing


def test_verify_all_hardware_mock_fallback_on_pc():
    """On PC without physical I2C, return structured result with mock_fallback."""
    with patch(
        "scripts.verify_hardware.get_smbus",
        side_effect=ImportError("No module named smbus2"),
    ):
        result = verify_all_hardware(allow_mock_fallback=True, run_sample_sec=0.1)
        assert isinstance(result, HardwareVerificationResult)
        assert result.mock_fallback_active is True
        assert result.all_ok is True
        assert result.sample_test_passed is True


def test_verify_hardware_cli_defaults_strict_without_mock_fallback():
    """Verify verify_hardware.py CLI defaults to strict hardware checks (--mock-fallback off)."""
    from scripts.verify_hardware import build_arg_parser as vh_parser

    parser = vh_parser()
    default_args = parser.parse_args([])
    assert default_args.mock_fallback is False
    fallback_args = parser.parse_args(["--mock-fallback"])
    assert fallback_args.mock_fallback is True


def test_run_sidecar_argument_parser(monkeypatch):
    """Verify run_sidecar argument parser parses default, empty-env, and explicit flags."""
    monkeypatch.setenv("CHIRON_API_PORT", "")
    monkeypatch.setenv("CHIRON_API_HOST", "")
    parser = build_arg_parser()
    args = parser.parse_args(["--mode", "mock", "--port", "8008", "--host", "127.0.0.1"])
    assert args.mode == "mock"
    assert args.port == 8008
    assert args.host == "127.0.0.1"

    default_args = parser.parse_args([])
    assert default_args.mode in ("hardware", "mock")
    assert default_args.port == 8765
    assert default_args.host == "127.0.0.1"


def test_setup_raspberry_pi_script_exists_and_contains_required_sections():
    """Verify setup_raspberry_pi.sh exists with valid Bookworm packages, udev, and systemd."""
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "setup_raspberry_pi.sh"
    assert script_path.exists(), f"Missing script: {script_path}"
    content = script_path.read_text(encoding="utf-8")

    assert "i2c-tools" in content
    assert "python3-smbus2" in content
    assert "python3-picamera2" in content
    assert "libatlas-base-dev" not in content
    assert "pip install -r requirements.txt || true" not in content
    assert "pip install -e . || true" not in content
    assert "chiron-sidecar.service" in content
    assert "--port 8765" in content
    assert "systemctl enable" in content
    assert "face_landmarker.task" in content
    assert "hand_landmarker.task" in content
    assert "models/" in content or 'models"' in content or "MODELS_DIR" in content
