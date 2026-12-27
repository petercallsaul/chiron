import { app, BrowserWindow, dialog, ipcMain } from "electron";
import fs from "node:fs";
import path from "node:path";
import { PythonSidecarManager } from "./sidecar";

let mainWindow: BrowserWindow | null = null;
let sidecar: PythonSidecarManager | null = null;

const isKioskRequested = process.argv.includes("--kiosk") || process.env.CHIRON_KIOSK === "1";

function resolveRepoRoot(): string {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, "python");
  }
  return path.resolve(__dirname, "..", "..");
}

function getRuntimeDataDir(): string {
  if (process.env.CHIRON_DB_PATH?.trim()) {
    return path.dirname(path.resolve(process.env.CHIRON_DB_PATH.trim()));
  }
  return app.isPackaged ? app.getPath("userData") : resolveRepoRoot();
}

function loadSavedRuntimePrefs(dataDir: string): {
  cameraMode?: "mock" | "opencv" | "picamera2" | "auto";
  sensorMode?: "mock" | "hardware";
} {
  try {
    const prefsFile = path.join(dataDir, "runtime_prefs.json");
    if (!fs.existsSync(prefsFile)) {
      return {};
    }
    const raw = JSON.parse(fs.readFileSync(prefsFile, "utf8")) as Record<string, unknown>;
    const cameraMode =
      raw.camera_mode === "mock" ||
      raw.camera_mode === "opencv" ||
      raw.camera_mode === "picamera2" ||
      raw.camera_mode === "auto"
        ? raw.camera_mode
        : undefined;
    const sensorMode =
      raw.sensor_mode === "mock" || raw.sensor_mode === "hardware"
        ? raw.sensor_mode
        : undefined;
    return { cameraMode, sensorMode };
  } catch {
    return {};
  }
}

function readLocalDotEnv(dataDir: string): Record<string, string> {
  const envFile = path.join(dataDir, ".env");
  const out: Record<string, string> = {};
  if (!fs.existsSync(envFile)) {
    return out;
  }
  const lines = fs.readFileSync(envFile, "utf8").split(/\r?\n/);
  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#")) continue;
    const eq = line.indexOf("=");
    if (eq <= 0) continue;
    const key = line.slice(0, eq).trim();
    const val = line.slice(eq + 1).trim().replace(/^["']|["']$/g, "");
    out[key] = val;
  }
  return out;
}

function writeLocalDotEnv(dataDir: string, updates: Record<string, string | null>): void {
  fs.mkdirSync(dataDir, { recursive: true });
  const envFile = path.join(dataDir, ".env");
  const existing = readLocalDotEnv(dataDir);
  for (const [k, v] of Object.entries(updates)) {
    if (v === null) {
      delete existing[k];
    } else {
      existing[k] = v;
    }
  }
  const serialized = Object.entries(existing)
    .map(([k, v]) => `${k}=${v}`)
    .join("\n");
  fs.writeFileSync(envFile, serialized ? `${serialized}\n` : "", { encoding: "utf8", mode: 0o600 });
}

function resolveWindowIcon(): string | undefined {
  const candidates = [
    path.join(__dirname, "..", "build", "icon.ico"),
    path.join(__dirname, "..", "build", "icon.png"),
    path.join(__dirname, "..", "dist", "chiron-icon.png"),
  ];
  return candidates.find((p) => fs.existsSync(p));
}

function createWindow(): void {
  const windowIcon = resolveWindowIcon();
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 760,
    minHeight: 680,
    kiosk: isKioskRequested,
    autoHideMenuBar: true,
    backgroundColor: "#EEF2F9",
    icon: windowIcon,
    titleBarStyle: "hidden",
    ...(process.platform === "win32"
      ? {
          titleBarOverlay: {
            color: "#FFFFFF",
            symbolColor: "#3A405B",
            height: 48,
          },
        }
      : {}),
    title: "Chiron — Pre-Operation Fitness-to-Operate Screening",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false
    }
  });

  const devUrl = process.env.VITE_DEV_SERVER_URL;
  if (devUrl) {
    void mainWindow.loadURL(devUrl);
  } else {
    void mainWindow.loadFile(path.join(__dirname, "..", "dist", "index.html"));
  }

  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

let isQuitting = false;

const gotInstanceLock = app.requestSingleInstanceLock();
if (!gotInstanceLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) {
        mainWindow.restore();
      }
      mainWindow.focus();
    }
  });

  type CameraModePref = "mock" | "opencv" | "picamera2" | "auto";
  type SensorModePref = "mock" | "hardware";

  const normalizeCameraMode = (raw: string | undefined, fallback: CameraModePref): CameraModePref =>
    raw === "mock" || raw === "opencv" || raw === "picamera2" || raw === "auto" ? raw : fallback;

  const normalizeSensorMode = (raw: string | undefined, fallback: SensorModePref): SensorModePref =>
    raw === "mock" || raw === "hardware" ? raw : fallback;

  const resolveEngineLaunchModes = (
    dataDir: string
  ): {
    mode: "mock" | "hardware" | "hybrid";
    cameraMode: CameraModePref;
    sensorMode: SensorModePref;
  } => {
    const savedPrefs = loadSavedRuntimePrefs(dataDir);
    const explicitMode = process.env.CHIRON_MODE;
    const sensorMode = normalizeSensorMode(
      process.env.CHIRON_SENSOR_MODE ?? savedPrefs.sensorMode,
      explicitMode === "hardware" ? "hardware" : "mock"
    );
    const cameraMode = normalizeCameraMode(
      process.env.CHIRON_CAMERA_MODE ?? savedPrefs.cameraMode,
      explicitMode === "hardware" || explicitMode === "hybrid" ? "auto" : "mock"
    );

    const mode: "mock" | "hardware" | "hybrid" =
      explicitMode === "hardware" || explicitMode === "hybrid" || explicitMode === "mock"
        ? explicitMode
        : sensorMode === "hardware" && cameraMode !== "mock"
          ? "hardware"
          : sensorMode === "mock" && cameraMode === "mock"
            ? "mock"
            : "hybrid";

    return { mode, cameraMode, sensorMode };
  };

  app.whenReady().then(() => {
    const repoRoot = resolveRepoRoot();
    const dataDir = getRuntimeDataDir();
    const launchModes = resolveEngineLaunchModes(dataDir);

    const dbPath =
      process.env.CHIRON_DB_PATH ??
      (app.isPackaged ? path.join(app.getPath("userData"), "chiron_local.db") : undefined);
    const configDir = path.join(repoRoot, "config");
    sidecar = new PythonSidecarManager({
      repoRoot,
      resourcesPath: app.isPackaged ? process.resourcesPath : undefined,
      configDir,
      dbPath,
      mode: launchModes.mode,
      cameraMode: launchModes.cameraMode,
      sensorMode: launchModes.sensorMode,
    });
    sidecar.start();

    ipcMain.handle("chiron:get-runtime-info", () => ({
      platform: process.platform,
      arch: process.arch,
      isPackaged: app.isPackaged,
      isKiosk: mainWindow?.isKiosk() ?? isKioskRequested,
      engineRunning: sidecar?.isRunning() ?? false,
      userDataDir: dataDir,
      recentLogs: sidecar?.getRecentLogs(25) ?? [],
    }));

    ipcMain.handle("chiron:restart-engine", async () => {
      if (sidecar && !isQuitting) {
        await sidecar.stop();
        if (!isQuitting) {
          sidecar.updateRuntimeModes(resolveEngineLaunchModes(dataDir));
          sidecar.start();
        }
      }
      return { engineRunning: sidecar?.isRunning() ?? false };
    });

    ipcMain.handle("chiron:toggle-kiosk", () => {
      if (!mainWindow) {
        return { isKiosk: false };
      }
      const next = !mainWindow.isKiosk();
      mainWindow.setKiosk(next);
      return { isKiosk: next };
    });

    ipcMain.handle("chiron:get-cloud-setup-info", () => {
      const envMap = readLocalDotEnv(dataDir);
      const userDataCred = path.join(dataDir, "manus-firebase-adminsdk.json");
      const rawCred = envMap.GOOGLE_APPLICATION_CREDENTIALS || (fs.existsSync(userDataCred) ? userDataCred : "");
      const resolvedCred = rawCred
        ? path.isAbsolute(rawCred)
          ? rawCred
          : path.resolve(dataDir, rawCred)
        : null;
      return {
        userDataDir: dataDir,
        credentialsConfigured: Boolean(resolvedCred && fs.existsSync(resolvedCred)),
        credentialsPath: resolvedCred && fs.existsSync(resolvedCred) ? resolvedCred : null,
        projectId: envMap.FIREBASE_PROJECT_ID || null,
      };
    });

    ipcMain.handle("chiron:import-firebase-key", async () => {
      const openDialogOptions: Electron.OpenDialogOptions = {
        title: "Select Firebase Admin Service Account JSON",
        filters: [{ name: "JSON Key Files", extensions: ["json"] }],
        properties: ["openFile"],
      };
      const result =
        mainWindow && !mainWindow.isDestroyed()
          ? await dialog.showOpenDialog(mainWindow, openDialogOptions)
          : await dialog.showOpenDialog(openDialogOptions);
      if (result.canceled || result.filePaths.length === 0) {
        return { ok: false, cancelled: true };
      }
      const selectedPath = result.filePaths[0];
      try {
        const parsed = JSON.parse(fs.readFileSync(selectedPath, "utf8")) as Record<string, unknown>;
        if (
          parsed.type !== "service_account" ||
          typeof parsed.project_id !== "string" ||
          typeof parsed.private_key !== "string" ||
          typeof parsed.client_email !== "string"
        ) {
          return {
            ok: false,
            error: "Selected file is not a valid Firebase Admin service_account JSON key.",
          };
        }

        fs.mkdirSync(dataDir, { recursive: true });
        const destPath = path.join(dataDir, "manus-firebase-adminsdk.json");
        fs.copyFileSync(selectedPath, destPath);
        try {
          fs.chmodSync(destPath, 0o600);
        } catch {
          // Windows ACL handles user AppData isolation automatically
        }
        writeLocalDotEnv(dataDir, {
          FIREBASE_PROJECT_ID: parsed.project_id,
          GOOGLE_APPLICATION_CREDENTIALS: destPath,
        });

        const engineBase = sidecar?.getBaseUrl() ?? "http://127.0.0.1:8765";
        try {
          await fetch(`${engineBase}/api/v1/cloud/connect`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              credentials_path: destPath,
              project_id: parsed.project_id,
            }),
          });
        } catch {
          // Sidecar may still be restarting; `.env` is persisted for next connection
        }

        return {
          ok: true,
          projectId: parsed.project_id,
          credentialsPath: destPath,
        };
      } catch (err) {
        return {
          ok: false,
          error: err instanceof Error ? err.message : "Failed to import Firebase credentials.",
        };
      }
    });

    ipcMain.handle("chiron:clear-firebase-key", async () => {
      try {
        const destPath = path.join(dataDir, "manus-firebase-adminsdk.json");
        if (fs.existsSync(destPath)) {
          fs.unlinkSync(destPath);
        }
        writeLocalDotEnv(dataDir, {
          FIREBASE_PROJECT_ID: null,
          GOOGLE_APPLICATION_CREDENTIALS: null,
        });
        const engineBase = sidecar?.getBaseUrl() ?? "http://127.0.0.1:8765";
        try {
          await fetch(`${engineBase}/api/v1/cloud/connect`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ disconnect: true }),
          });
        } catch {
          // Ignore if sidecar offline
        }
        return { ok: true };
      } catch (err) {
        return {
          ok: false,
          error: err instanceof Error ? err.message : "Failed to remove Firebase credentials.",
        };
      }
    });

    createWindow();
  });
}

app.on("before-quit", (event) => {
  if (!sidecar || !sidecar.isRunning() || isQuitting) {
    isQuitting = true;
    return;
  }
  event.preventDefault();
  isQuitting = true;
  void sidecar.stop().finally(() => {
    app.quit();
  });
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});
