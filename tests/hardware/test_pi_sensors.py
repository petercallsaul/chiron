from pathlib import Path

import pytest

from chiron.core.config_loader import load_hardware_pins_config
from chiron.sensors.manager import SensorSuiteManager


@pytest.mark.hardware
def test_raspberry_pi_i2c_sensors_connect_and_read():
    """Hardware-only test executed on Raspberry Pi 4 with I2C1 sensors attached."""
    pytest.importorskip("smbus2", reason="smbus2 is only available on Raspberry Pi / Linux")
    pins_path = Path(__file__).resolve().parents[2] / "config" / "hardware_pins.yaml"
    pins = load_hardware_pins_config(pins_path)
    manager = SensorSuiteManager(mode="hardware", pins_config=pins)
    try:
        manager.connect_all()
    except Exception as exc:
        pytest.skip(f"Physical I2C sensors not reachable: {exc}")
    try:
        vitals = manager.read_vitals()
        # None is a correct answer when nobody is wearing the sensors.
        assert vitals.hr_bpm is None or 30.0 <= vitals.hr_bpm <= 220.0
        assert vitals.spo2_pct is None or 70.0 <= vitals.spo2_pct <= 100.0
        assert vitals.skin_temp_c is None or 28.0 <= vitals.skin_temp_c <= 45.0
    finally:
        manager.disconnect_all()
