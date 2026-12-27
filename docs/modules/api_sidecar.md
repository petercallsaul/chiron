# Module Guide: `chiron.api` (Local FastAPI & WebSocket Sidecar)

## What It Does
`chiron.api` runs a lightweight local web service inside the surgeon's computer (Windows PC or Raspberry Pi 4) on `127.0.0.1:8765`. The Electron desktop app talks to it over REST endpoints (to start/stop screening or read thresholds) and a live WebSocket (`/ws/telemetry`) that streams heart rate, oxygen level, temperature, sweat conductivity, gyroscope motion, and camera quality status twice per second.

## Why It Exists
Splitting the app into a **Python brain** (`chiron`) and a **React/Electron interface** (`desktop`) lets us use Python's scientific ecosystem (NumPy, SciPy, MediaPipe, scikit-learn, Raspberry Pi I2C drivers) while delivering a smooth, responsive desktop UI—and keeping everything 100% local on `127.0.0.1` so zero patient/surgeon video ever leaves the device.

## Key Contracts & Endpoints
- `GET /api/v1/health`: Reports engine status, running mode (`mock` or `hardware`), OS platform, and number of queued offline screenings waiting for cloud sync.
- `GET /api/v1/config`: Sends the validated `config/chiron_thresholds.yaml` rules to the desktop UI.
- `POST /api/v1/session/start` & `POST /api/v1/session/consent`: Enforces the privacy gate—refuses with HTTP `400` unless consent is explicitly accepted.
- `POST /api/v1/mock/profile`: Lets anyone test how simulated inputs (`fit`, `caution_fatigue`, `unfit_tremor`, `unfit_vitals`, `uncertain`) and camera defects (`dark`, `no_face`, `tilted`, `high_motion`) immediately change live readings.
- `WS /ws/telemetry`: Streams `TelemetryFrame` JSON packets every `0.5 s`.

## How It Is Tested
- `tests/integration/test_api_server.py`: Uses FastAPI `TestClient` (in-process, no external port conflict) to test `/health`, `/config`, consent rejection (`400`) vs acceptance (`200`), abort flow, and switching `/mock/profile` to verify WebSocket telemetry reflects changed SpO2 and failed quality gate immediately.

## Likely Judge Questions & Answers
1. **Q: Since it uses FastAPI/WebSocket, is Chiron a public website?**  
   **A:** No. It binds strictly to loopback (`127.0.0.1`) inside the Electron desktop app, spawned and stopped automatically by the desktop shell. It never exposes a website to the internet.
2. **Q: How is consent enforced technically, not just visually?**  
   **A:** The backend session state machine blocks transition out of `CONSENT` and returns HTTP `400` if `accepted=False`.
