"""The ECG counts as connected only while the electrodes hold contact, not for a brief touch."""

import types

import numpy as np
import pytest

from chiron.core.schemas import SensorType
from chiron.sensors import ads1115_ecg
from chiron.sensors.ads1115_ecg import ADS1115ECGDriver

RATE_HZ = 125


@pytest.fixture
def feed(monkeypatch):
    """Drive the background-sampling path with a list of (voltage, leads_off) samples."""
    clock = {"now": 100.0}
    monkeypatch.setattr(ads1115_ecg.time, "monotonic", lambda: clock["now"])
    bus = types.SimpleNamespace(
        write_i2c_block_data=lambda *_a: None, read_byte_data=lambda *_a: 0x85, close=lambda: None
    )
    driver = ADS1115ECGDriver(bus_factory=lambda _n: bus)
    driver.connect()
    driver._bg_thread = types.SimpleNamespace(is_alive=lambda: True, join=lambda timeout=None: None)

    def run(samples):
        for voltage, leads_off in samples:
            clock["now"] += 1.0 / RATE_HZ
            driver._process_voltage_locked(voltage, leads_off)
        return driver.read_sample()

    return run


def _ecg(seconds):
    t = np.arange(int(seconds * RATE_HZ)) / RATE_HZ
    beat = np.exp(-(((t % 0.9) - 0.45) ** 2) / (2 * 0.012**2))
    return [(1.65 + 1.1 * v, False) for v in beat]


def test_brief_touch_is_not_connected(feed):
    sample = feed([(0.0, True)] * 250 + _ecg(0.5))
    assert sample.sensor_type == SensorType.ADS1115_ECG
    assert sample.quality_ok is False
    assert sample.values["leads_off"] == 1.0


def test_flickering_contact_is_not_connected(feed):
    # Recorded on the Pi: about 0.2 s of contact, then 0.1 s without.
    flicker = ([(1.55, False)] * 25 + [(0.0, False)] * 12) * 12 + [(1.55, False)] * 20
    assert feed(flicker).quality_ok is False


def test_steady_contact_is_connected_and_measured(feed):
    sample = feed([(0.0, True)] * 50 + _ecg(8))
    assert sample.quality_ok is True
    assert sample.values["leads_off"] == 0.0
    assert sample.values["hr_bpm"] == pytest.approx(66.7, abs=2.0)


def test_one_bad_sample_does_not_drop_a_steady_contact(feed):
    assert feed(_ecg(5) + [(3.2, False)] + _ecg(0.2)).quality_ok is True


def test_lost_contact_is_reported_at_once(feed):
    assert feed(_ecg(5) + [(0.0, True)]).quality_ok is False
