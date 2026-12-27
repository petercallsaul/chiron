import { contextBridge, ipcRenderer } from "electron";

export interface RuntimeInfoResponse {
  platform: string;
  arch: string;
  isPackaged: boolean;
  isKiosk: boolean;
  engineRunning: boolean;
  userDataDir?: string;
  recentLogs?: string[];
}

export interface CloudSetupInfoResponse {
  userDataDir: string;
  credentialsConfigured: boolean;
  credentialsPath: string | null;
  projectId: string | null;
}

export interface ImportFirebaseKeyResponse {
  ok: boolean;
  cancelled?: boolean;
  projectId?: string | null;
  credentialsPath?: string;
  error?: string;
}

export interface ChironDesktopBridge {
  getRuntimeInfo: () => Promise<RuntimeInfoResponse>;
  restartEngine: () => Promise<{ engineRunning: boolean }>;
  toggleKiosk: () => Promise<{ isKiosk: boolean }>;
  getCloudSetupInfo: () => Promise<CloudSetupInfoResponse>;
  importFirebaseAdminKey: () => Promise<ImportFirebaseKeyResponse>;
  clearFirebaseAdminKey: () => Promise<{ ok: boolean; error?: string }>;
}

const bridge: ChironDesktopBridge = {
  getRuntimeInfo: () => ipcRenderer.invoke("chiron:get-runtime-info"),
  restartEngine: () => ipcRenderer.invoke("chiron:restart-engine"),
  toggleKiosk: () => ipcRenderer.invoke("chiron:toggle-kiosk"),
  getCloudSetupInfo: () => ipcRenderer.invoke("chiron:get-cloud-setup-info"),
  importFirebaseAdminKey: () => ipcRenderer.invoke("chiron:import-firebase-key"),
  clearFirebaseAdminKey: () => ipcRenderer.invoke("chiron:clear-firebase-key"),
};

contextBridge.exposeInMainWorld("chironDesktop", bridge);
