# Module Guide: `desktop` (Native Electron + React Clinical App)

## What It Does
`desktop/` wraps the Chiron user interface inside a true native desktop application using **Electron + React 18 + TypeScript**. When you open the app on **Windows** (`.exe`) or **Raspberry Pi 4** (ARM64 `.AppImage`/`.deb` or fullscreen kiosk), Electron automatically launches the local Python sidecar (`python -m chiron.api`) in the background, renders the live screening kiosk and supervisor command center, and cleanly shuts down the Python engine when you close the window.

## Why It Exists
Operating rooms and scrub stations need a dedicated, reliable application—not a browser tab that could be closed or depend on an external website. Electron runs the exact same React interface on both Windows laptops (for development/demo) and Raspberry Pi 4 64-bit OS (at the scrub sink), while talking directly to the local Python engine over `127.0.0.1:8765`.

## Key Design Rules & Thresholds
- **Dark-Mode Clinical Ergonomics:** Uses `color-scheme: dark light` and high-contrast surgical slate/cyan/emerald/amber/crimson tokens meeting WCAG `4.5:1` text contrast and `3:1` focus/border contrast.
- **Color + Icon + Text Accessibility:** Status indicators (`Engine Connected`, `Quality Gate PASS/FAIL`, `FIT/CAUTION/UNFIT`) never rely on color alone—every badge carries explicit text and iconography.
- **Process Lifecycle Safety:** `PythonSidecarManager.stop()` sends `taskkill /t /f` on Windows and `SIGTERM` (with `SIGKILL` fallback) on Linux Pi 4 during `before-quit` so no zombie Python process lingers on port `8765`.
- **Single-Click Dual Mode:** Users toggle cleanly between **Screening Kiosk** (<=90s pre-op assessment flow) and **Supervisor Dashboard** (telemetry, roster, alerts, calibration).

## How It Is Tested
- `desktop/src/App.test.tsx`: Uses Vitest + React Testing Library to verify live engine connection badge, real-time vitals display, mode switching between Kiosk and Supervisor Dashboard, and MockProfile switching via `EngineClient`.
- `npx tsc --noEmit` & `tsc -p tsconfig.node.json`: Verifies strict TypeScript types across both React UI and Electron main/preload processes.

## Likely Judge Questions & Answers
1. **Q: Why use Electron + Python instead of a website?**  
   **A:** A website in a browser cannot natively control Raspberry Pi GPIO/I2C hardware, enforce kiosk lockdown, or guarantee offline operation when hospital Wi-Fi drops. Packaging Chiron as a native desktop app lets it run offline on both Windows and Raspberry Pi 4 with one click.
2. **Q: How is the desktop app safe against accidental browser/Node leaks?**  
   **A:** `nodeIntegration` is `false` and `contextIsolation` is `true`—the React UI only accesses three typed IPC methods (`getRuntimeInfo`, `restartEngine`, `toggleKiosk`) exposed safely in `preload.ts`.

## Packaged Windows Desktop Build (`3A`)

- Production builds bundle a frozen PyInstaller `--onedir` Python sidecar (`chiron-sidecar.exe`) into `resources/sidecar/` alongside `config/` and `models/` in `resources/python/` via `electron-builder` (`npm run package:win` produces both NSIS installer with custom install directory support and Portable `.exe` under `desktop/release/`).
- Launch **`desktop/release/win-unpacked/Chiron Pre-Op Screening.exe`** directly (or install via **`Chiron Pre-Op Screening Setup 0.1.0.exe`**) for the desktop UI; `resources/sidecar/chiron-sidecar.exe` is only the headless FastAPI/WebSocket backend and should not be launched standalone for UI usage (`GET /` returns API status metadata).
- Runtime secrets (`.env`, `*firebase-adminsdk*.json`, `serviceAccountKey.json`) are **never** embedded inside `.exe` packages; place local `.env` credentials in the Electron `userData` directory (same parent directory as `chiron_local.db`) or in `resources/python/` at runtime.
