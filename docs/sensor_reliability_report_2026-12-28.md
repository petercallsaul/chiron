# Chiron sensor reliability report

Work done on 27–28 December 2026: why the kiosk showed false readings, what was fixed, what was
measured on the real Raspberry Pi, and what is still open.

## 1. Where things stand

| Part | State |
|---|---|
| Heart rate and SpO2 | Real readings shown on the Pi while worn, about 70% of the time in the best run. Not compared with a medical oximeter. |
| Skin temperature | Real readings while the sensor faces skin. Accuracy not checked. |
| Motion sensor (MPU6050) | Works, but its wiring still drops out at times. |
| ECG heart rate and HRV | **Not working.** The electrodes never held contact long enough to measure a heartbeat. |
| Full screening on the Pi | **Not run** with the new code. |
| Stricter pulse rule (section 4.9) | On this PC only, **not on the Pi**. |
| Git | Nothing committed. All changes are in the working tree of `D:\Cap`. |

## 2. The problem

The sensors "hallucinated": the kiosk showed vital signs when nobody was wearing it.

A 35-second recording of the Pi with the original code, with the thermometer reading 20.1 °C
(room temperature), showed:

- heart rate of 55–98 bpm
- SpO2 stuck at 70%
- no ECG (leads off)
- a constant gyroscope offset of about [1.18, 4.45, 0.17] °/s at rest

## 3. Root cause

Every layer filled in a number when it had no measurement:

1. **Drivers** accepted noise as a signal.
2. **The sensor manager** ignored the drivers' quality flag and reused old values or 36.5 °C.
3. **The screening runner** gave the stress model computer-generated ECG and pulse waves, even on
   real hardware.
4. **The screens** contained fixed text such as "98.5%", "33.6°C" and "Index Finger Locked".

Offline tests of the original code, using noise only:

| Test | Result |
|---|---|
| Noise accepted as a pulse | 344 of 400 and 329 of 400 runs |
| Heart rate found in ECG noise | 200 of 200 runs, median 133 bpm |
| HRV with no data at all | 52 ms |
| True 70 bpm ECG sampled at 100 Hz / 85 Hz | Read as 87.5 / 102.9 bpm |

Real hardware then showed three more causes: loose I2C wiring, misaligned pulse data after a wiring
glitch, and finger movement being read as a pulse.

**Principle used for every fix:** `None` means "not measured", and the screen shows `--`. Old values,
textbook defaults and synthetic waveforms never stand in for a measurement.

## 4. What was changed

### 4.1 Pulse sensor: evidence checks (`src/chiron/sensors/max30102.py`)

A reading needs all of these:

- 8-second window (at least 5.9 s)
- red and infrared correlation of at least 0.80
- a wave that repeats (autocorrelation of at least 0.70) at the same rate the spectrum shows
- perfusion index between 0.0003 and 0.15
- raw SpO2 between 70 and 107, otherwise SpO2 is "not measured"

A last clean value may be held for up to 2.5 s during brief movement.

### 4.2 ECG (`src/chiron/sensors/ads1115_ecg.py`)

- Heartbeats must stand out at least 6 times above the noise, with at least 5 consistent beats.
- Heart rate uses the real sample times instead of the configured rate.
- The default HRV of 52 ms is gone.
- A possible deadlock in `read_sample` was removed.

### 4.3 Temperature and motion (`mlx90614.py`, `mpu6050.py`)

- No invented 22 °C ambient temperature.
- Gyroscope noise is filtered, and its rest offset is learned only while the sensor is still.

### 4.4 Manager, screening, scoring and server

- `sensors/manager.py`: respects the quality flag; below 28 °C the thermometer is not looking at skin.
- `api/screening_runner.py`: synthetic waveforms only in mock mode; averages need 25% coverage.
- `fusion/fusion_engine.py`, `ml/stress_inference.py`: missing signals give an uncertain result with a
  reason. Truly critical measured values still fail.
- `core/schemas.py`, `api/server.py`: vitals can be empty; added `leads_status`.
- `sensors/calibration.py`: refuses to calibrate on missing signals.
- `scripts/verify_hardware.py`, `pi_sensors_dash.py`: no longer treat missing data as a value.

### 4.5 Screens (`desktop/src`)

Fixed text was replaced by measured values or `--` in `App.tsx`, `StatusShell.tsx`,
`DashboardViews.tsx` and `KioskViews.tsx`.

### 4.6 Misaligned pulse data (`i2c_bus.py`, `max30102.py`)

The pulse sensor's FIFO register moves on with every byte read. After a wiring glitch the code retried
the read and got bytes from the wrong place, so IR `0x3b85` became `0x271a`. This affected 28 of 1,478
samples and spoiled most 8-second windows. FIFO reads are no longer retried blindly; the driver starts
again from the chip's pointers. The next recording had 0 jumps in 1,500 samples.

### 4.7 Finger movement read as a pulse (`max30102.py`)

A recording gave 53 bpm, then a clean 83 bpm a few seconds later. The light level had moved by over 25%
during the false reading and 4.8% during the real one. Windows that drift more than 12% are now refused.

### 4.8 ECG "connected" (`ads1115_ecg.py`)

One good sample was enough to show "connected". Contact must now hold for about 2 seconds with at most
5% lost. In a replay of the real recording, "connected" frames went from 6 to 0 of 147.

### 4.9 Stricter pulse rule: on this PC only

A later check showed 52 bpm and SpO2 78% for about 3 seconds. The value was frozen, which fits one
window passing by chance and then being held.

- The same rate must now appear in three windows: now, 1.5 s earlier and 3 s earlier.
- The pulse size must stay even; a burst after a flat signal is refused.
- A crash in `_beat_periodicity`, when nothing in the signal repeats, was fixed.

In simulation this cut false pulses from 0.56% to 0.06% (nearby movement) and from 0.18% to 0.01%
(slow drift). All simulated real pulses in that run still passed. The first reading takes about 3
seconds longer.

**This rule has not been checked against a full recording of a real pulse.** Do that before installing it.

## 5. Real measurements on the Pi

| Check | Heart rate | SpO2 | Skin temp | ECG |
|---|---|---|---|---|
| Sensors off, after the first install, 45 s | `--` in all 83 frames | `--` | `--` | disconnected |
| First worn check, 50 s | `--` | `--` | `--` | 11 of 91 frames had a value, no heartbeat |
| Worn, 15 s, after rewiring | 63–70 bpm in 13 of 25 frames | 97–98% | 34.6–34.9 °C | disconnected |
| **Worn, 2 min (00:19), best run** | 58–84 bpm, median 64, 151 of 216 frames | 97.3–98.1% | 35.2–36.0 °C | contact flickered, no heartbeat |
| ECG install check, worn, 2 min (01:02) | 52 bpm in 6 of 217 frames | 78% (doubtful) | `--` | disconnected |
| 5 minutes after that | `--` in all 543 frames | `--` | `--` | disconnected |

Notes:

- The 01:02 check was first recorded as unworn. The wearer corrected this: it **was worn**. The
  thermometer was online but read below 28 °C and the ECG had no contact, so poor placement is likely.
  This is not confirmed.
- It is not known whether the sensors were worn during the 5 minutes that followed.
- The 84 bpm peak in the best run may have been movement.
- Before rewiring, the thermometer read up to 40.6 °C. A value of 37.8 °C or more counts as high, so
  a wrong reading could cause a false fever result.

## 6. Hardware findings

- **Pulse sensor:** the chip is a MAX30100, not a MAX30102. The driver detects this by itself.
- **Thermometer:** an MLX90614 at 0x5A stands in for the MAX30205 at 0x49. The app still labels it
  `MAX30205`.
- **Addresses:** ECG converter 0x48, pulse 0x57, thermometer 0x5A, motion 0x68. ECG leads-off pins are
  GPIO 17 (LO+) and 27 (LO-).
- **Wiring:** the thermometer answered 0 of 40 checks before the wires were reseated. The motion sensor
  later answered 0 of 40, then every check after another reseat, then 203 of 259 in the 5-minute run.
- **ECG:** in the guided recording the LO- (RA, right chest) electrode was off most of the time.
- **Power:** one check reported `throttled=0xe0000`, meaning throttling had happened since boot. After a
  restart it read `0x0`.

## 7. Tests

The last full run had 176 Python tests passing: 135 unit, 21 machine learning, 8 API and 12 scenario.
The 30 screen tests and the build passed after the screen changes. Lint was not run because `ruff` is
not installed.

New test files:

- `tests/unit/test_no_fabricated_vitals.py`
- `tests/unit/test_ppg_fifo_alignment.py`
- `tests/unit/test_ecg_steady_contact.py`
- `tests/integration/test_unworn_hardware_screening.py`
- `desktop/src/unmeasuredVitals.test.tsx`

Some older tests expected invented values, or too little signal, and were updated in
`tests/unit/test_sensor_drivers.py` and `tests/hardware/test_pi_sensors.py`.

## 8. The Pi

- Project folder `/home/pi/Cap`, service `chiron-sidecar`, port 8765, Python in `/home/pi/clean_venv`.
- The service restarts by itself if it stops. `sudo` asks for a password, so installs restart the
  service by ending its process.
- The Pi's address changed between 192.168.8.165 and 192.168.8.166. Use `pi.local`.

Each install made a backup of `src/chiron` and `desktop/dist` first:

| Backup in `/home/pi` | Made before installing |
|---|---|
| `chiron-backup-20261227-233912.tgz` | main fixes (4.1–4.5) |
| `chiron-backup-20261228-000849.tgz` | misaligned pulse data (4.6) |
| `chiron-backup-20261228-001931.tgz` | finger movement (4.7) |
| `chiron-backup-20261228-010142.tgz` | ECG steady contact (4.8) |

To undo an install, run this on the Pi with the backup you want:

```bash
cd /home/pi/Cap && tar xzf /home/pi/chiron-backup-20261228-010142.tgz && kill $(systemctl show chiron-sidecar -p MainPID --value)
```

## 9. Still to do

1. **ECG:** new pads on clean, dry skin, and the plug pushed fully in. If contact still drops, try another
   cable.
2. **Placement:** a clip or strap for the finger and thermometer, so contact does not depend on holding
   still.
3. **Wiring:** secure the motion sensor and thermometer wires. Soldered or locking connectors are safer
   than loose jumpers.
4. **Pulse rule (4.9):** record raw signals while worn, check the rule against them, then install it.
5. **Accuracy:** compare heart rate, SpO2 and temperature with real medical devices.
6. **Full screening:** run one from start to finish on the kiosk, with the wearer's consent. Results may be
   saved to the cloud.
7. **Older docs:** some files in `docs/modules` still describe the old behaviour.

### Security

- The Pi password is written in `scripts/launch_kiosk.sh` and is in the Git history (commit `e1e813b`).
  Change it, and remove it from both before sharing this project.
- Anyone on the same network can read live sensor data on port 8765 without logging in.

## 10. Decisions

- **Made-up results:** a hidden button showing preset FIT, CAUTION and UNFIT results as real ones was
  requested and not built. A demo mode with the same presets, clearly labelled "DEMO DATA" and kept out of
  real records, was offered instead. It has not been built.
- **Upload:** uploading the project to a repo was requested, then cancelled. Nothing was uploaded.
