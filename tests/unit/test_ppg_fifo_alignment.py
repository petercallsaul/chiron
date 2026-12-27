"""A failed FIFO read must never shift later samples by a byte.

Seen on the real Pi: the pulse sensor's FIFO register moves on with every byte read, so
retrying a failed read returned bytes from the wrong place (IR 0x3b85 became 0x271a).
"""

import numpy as np
import pytest

from chiron.sensors.i2c_bus import SensorIOError, SMBusI2CBus
from chiron.sensors.max30102 import MAX30102Driver, _beat_periodicity, _compute_ppg_metrics

CHIPS = {
    # part id: (write ptr, overflow, read ptr, data register, slots, bytes per sample)
    0x11: (0x02, 0x03, 0x04, 0x05, 16, 4),
    0x15: (0x04, 0x05, 0x06, 0x07, 32, 6),
}


class FifoChip:
    """Byte-accurate FIFO: a failed read still consumes a byte, reading a pointer realigns."""

    def __init__(self, part_id: int, failing_reads: set[int]) -> None:
        self.part_id = part_id
        self.wr, self.ovf, self.rd, self.data, self.slots, self.width = CHIPS[part_id]
        self.failing_reads = failing_reads
        self.samples: list[tuple[int, int]] = []
        self.pos = self.byte = self.reads = 0

    def _sample_bytes(self, red: int, ir: int) -> list[int]:
        if self.width == 4:
            return [ir >> 8, ir & 0xFF, red >> 8, red & 0xFF]
        return [red >> 16, (red >> 8) & 0xFF, red & 0xFF, ir >> 16, (ir >> 8) & 0xFF, ir & 0xFF]

    def read_byte_data(self, _addr: int, reg: int) -> int:
        self.byte = 0
        return {0xFF: self.part_id, self.wr: len(self.samples) % self.slots, self.rd: self.pos % self.slots}.get(reg, 0)

    def write_byte_data(self, *_args: int) -> None:
        pass

    def _next_byte(self) -> int:
        value = self._sample_bytes(*self.samples[self.pos])[self.byte] if self.pos < len(self.samples) else 0
        self.byte += 1
        if self.byte == self.width:
            self.byte, self.pos = 0, self.pos + 1
        return value

    def read_i2c_block_data(self, _addr: int, reg: int, length: int) -> list[int]:
        assert reg == self.data
        self.reads += 1
        if self.reads in self.failing_reads or -1 in self.failing_reads:
            self._next_byte()
            raise OSError(121, "Remote I/O error")
        return [self._next_byte() for _ in range(length)]

    def close(self) -> None:
        pass


def _driver(chip: FifoChip) -> MAX30102Driver:
    bus = SMBusI2CBus.__new__(SMBusI2CBus)
    bus._bus_num, bus._bus = 1, chip
    driver = MAX30102Driver(bus_factory=lambda _n: bus)
    driver.connect()
    return driver


@pytest.mark.parametrize("part_id", CHIPS)
def test_failed_fifo_read_does_not_corrupt_or_lose_samples(part_id):
    chip = FifoChip(part_id, failing_reads={3, 12, 13, 25})
    driver = _driver(chip)
    sent = [(7000 + 11 * k, 15000 + 7 * k) for k in range(60)]
    for start in range(0, len(sent), 10):
        chip.samples += sent[start : start + 10]
        driver.read_sample()
    np.testing.assert_array_equal(list(driver._red_buf), [s[0] for s in sent])
    np.testing.assert_array_equal(list(driver._ir_buf), [s[1] for s in sent])


@pytest.mark.parametrize("part_id", CHIPS)
def test_disconnected_fifo_still_reports_an_error(part_id):
    chip = FifoChip(part_id, failing_reads={-1})
    driver = _driver(chip)
    chip.samples += [(7000, 15000)] * 5
    with pytest.raises(SensorIOError):
        driver.read_sample()


def _finger(level_change: float, rate_bpm: float, pulse: float, fs: float = 50.0):
    t = np.arange(int(8 * fs)) / fs
    level = 1.0 + level_change / (1.0 + np.exp(-(t - 5.5) * 6.0))
    wave = np.sin(2 * np.pi * rate_bpm / 60.0 * t)
    ir = 29000.0 * level * (1.0 + pulse * wave)
    red = 23000.0 * (1.0 + 0.45 * (level - 1.0)) * (1.0 + 0.5 * pulse * wave)
    return red, ir


def test_moving_finger_is_not_reported_as_a_slow_pulse():
    """On the real Pi a 26 % level swing gave 53 bpm seconds before a clean 83 bpm pulse."""
    red, ir = _finger(level_change=0.26, rate_bpm=54.0, pulse=0.02)
    assert _compute_ppg_metrics(red, ir, sample_rate_hz=50.0)[3] is False


@pytest.mark.parametrize("pulse", [0.004, 0.03])
def test_still_finger_with_a_small_level_drift_is_measured(pulse):
    red, ir = _finger(level_change=0.05, rate_bpm=83.0, pulse=pulse)
    hr, _spo2, _corr, ok = _compute_ppg_metrics(red, ir, sample_rate_hz=50.0)
    assert ok and hr == pytest.approx(83.0, abs=2.0)


def _driver_with(rhythm_sec: float, rate_bpm: float = 52.0):
    """A driver whose sensor sat idle, then saw something rhythmic for `rhythm_sec`."""
    driver = _driver(FifoChip(0x11, failing_reads=set()))
    rng = np.random.default_rng(3)
    t = np.arange(int(20 * 50)) / 50.0
    wave = np.where(t >= 20 - rhythm_sec, 0.01 * np.sin(2 * np.pi * rate_bpm / 60.0 * t), 0.0)
    driver._ir_buf.extend(20000.0 * (1.0 + wave) + rng.normal(0, 12, len(t)))
    driver._red_buf.extend(15000.0 * (1.0 + 1.2 * wave) + rng.normal(0, 12, len(t)))
    return driver


def test_one_lucky_window_is_not_shown_as_a_pulse():
    """Unworn on the real Pi, a single window passed and 52 bpm / 78 % stayed up for 3 s."""
    driver = _driver_with(rhythm_sec=8.0)
    assert _compute_ppg_metrics(
        list(driver._red_buf)[-400:], list(driver._ir_buf)[-400:], sample_rate_hz=50.0
    )[3], "the fixture must fool a single window"
    sample = driver.read_sample()
    assert sample.quality_ok is False
    assert sample.values["hr_bpm"] == sample.values["spo2_pct"] == 0.0
    assert driver.waveform() is None


def test_a_pulse_that_keeps_repeating_is_shown():
    driver = _driver_with(rhythm_sec=11.5, rate_bpm=66.0)
    assert driver.read_sample().values["hr_bpm"] == pytest.approx(66.0, abs=2.0)
    assert driver.waveform() is not None


def test_signal_without_any_repeat_is_no_pulse_not_a_crash():
    assert _beat_periodicity(np.linspace(-1.0, 1.0, 400) ** 3, 50.0)[0] < 0.7
    ramp = np.concatenate([np.ones(200), -np.ones(200)]) + 1e-3 * np.sin(np.arange(400) * 0.4)
    assert _beat_periodicity(ramp, 50.0)[0] < 0.7
    x = np.zeros(400)
    x[:60], x[340:] = 1.0, -1.0
    x += 1e-3 * np.sin(np.arange(400) * 0.4)
    assert _beat_periodicity(x, 50.0)[0] < 0.7
