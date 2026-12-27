import { ChildProcess, spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

export interface SidecarOptions {
  repoRoot: string;
  resourcesPath?: string;
  executablePath?: string;
  configDir?: string;
  dbPath?: string;
  host?: string;
  port?: number;
  mode?: "mock" | "hardware" | "hybrid";
  cameraMode?: "mock" | "opencv" | "picamera2" | "auto";
  sensorMode?: "mock" | "hardware";
}

interface ResolvedSidecarOptions {
  repoRoot: string;
  resourcesPath?: string;
  executablePath?: string;
  configDir?: string;
  dbPath?: string;
  host: string;
  port: number;
  mode: "mock" | "hardware" | "hybrid";
  cameraMode?: "mock" | "opencv" | "picamera2" | "auto";
  sensorMode?: "mock" | "hardware";
}

export interface SidecarCommand {
  command: string;
  args: string[];
  isFrozenBinary: boolean;
}

export class PythonSidecarManager {
  private child: ChildProcess | null = null;
  private stopPromise: Promise<void> | null = null;
  private readonly opts: ResolvedSidecarOptions;
  private readonly recentLogs: string[] = [];
  public onStdout?: (chunk: string) => void;
  public onStderr?: (chunk: string) => void;
  public onError?: (err: Error) => void;

  constructor(opts: SidecarOptions) {
    this.opts = {
      repoRoot: opts.repoRoot,
      resourcesPath: opts.resourcesPath,
      executablePath: opts.executablePath,
      configDir: opts.configDir,
      dbPath: opts.dbPath,
      host: opts.host ?? "127.0.0.1",
      port: opts.port ?? 8765,
      mode: opts.mode ?? "mock",
      cameraMode: opts.cameraMode,
      sensorMode: opts.sensorMode,
    };
  }

  private pushLog(prefix: string, chunk: string): void {
    const lines = chunk
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean);
    for (const line of lines) {
      this.recentLogs.push(`${prefix}${line}`);
      if (this.recentLogs.length > 60) {
        this.recentLogs.shift();
      }
    }
  }

  public getRecentLogs(limit = 30): string[] {
    return this.recentLogs.slice(-Math.max(1, limit));
  }

  public getBaseUrl(): string {
    return `http://${this.opts.host}:${this.opts.port}`;
  }

  public updateRuntimeModes(next: {
    mode?: "mock" | "hardware" | "hybrid";
    cameraMode?: "mock" | "opencv" | "picamera2" | "auto";
    sensorMode?: "mock" | "hardware";
  }): void {
    if (next.mode !== undefined) {
      this.opts.mode = next.mode;
    }
    if (next.cameraMode !== undefined) {
      this.opts.cameraMode = next.cameraMode;
    }
    if (next.sensorMode !== undefined) {
      this.opts.sensorMode = next.sensorMode;
    }
  }

  public resolvePythonExecutable(): string {
    const isWin = process.platform === "win32";
    const venvPython = isWin
      ? path.join(this.opts.repoRoot, ".venv", "Scripts", "python.exe")
      : path.join(this.opts.repoRoot, ".venv", "bin", "python");

    if (fs.existsSync(venvPython)) {
      return venvPython;
    }
    return isWin ? "python" : "python3";
  }

  public resolveCommand(): SidecarCommand {
    const isWin = process.platform === "win32";
    const binName = isWin ? "chiron-sidecar.exe" : "chiron-sidecar";
    const candidates: string[] = [];
    if (this.opts.executablePath) {
      candidates.push(this.opts.executablePath);
    }
    if (this.opts.resourcesPath) {
      candidates.push(path.join(this.opts.resourcesPath, "sidecar", binName));
    }

    const cliArgs = [
      "--host",
      this.opts.host,
      "--port",
      String(this.opts.port),
      "--mode",
      this.opts.mode
    ];
    if (this.opts.cameraMode) {
      cliArgs.push("--camera-mode", this.opts.cameraMode);
    }
    if (this.opts.sensorMode) {
      cliArgs.push("--sensor-mode", this.opts.sensorMode);
    }
    if (this.opts.configDir) {
      cliArgs.push("--config-dir", this.opts.configDir);
    }
    if (this.opts.dbPath) {
      cliArgs.push("--db-path", this.opts.dbPath);
    }

    for (const candidate of candidates) {
      if (fs.existsSync(candidate)) {
        return { command: candidate, args: cliArgs, isFrozenBinary: true };
      }
    }

    return {
      command: this.resolvePythonExecutable(),
      args: ["-m", "chiron.api", ...cliArgs],
      isFrozenBinary: false
    };
  }

  public start(): void {
    if (this.isRunning() || this.stopPromise !== null) {
      return;
    }
    const { command, args, isFrozenBinary } = this.resolveCommand();
    const env: NodeJS.ProcessEnv = {
      ...process.env,
      CHIRON_RESOURCE_ROOT: this.opts.repoRoot
    };
    if (this.opts.dbPath) {
      env.CHIRON_DB_PATH = this.opts.dbPath;
    }
    if (!isFrozenBinary) {
      env.PYTHONPATH = path.join(this.opts.repoRoot, "src");
    }
    const cwd = isFrozenBinary ? path.dirname(command) : this.opts.repoRoot;
    const proc = spawn(command, args, {
      cwd,
      env,
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"]
    });
    this.child = proc;

    // Drain stdout/stderr unconditionally so Windows anonymous pipe buffers never deadlock.
    proc.stdout?.on("data", (data: Buffer | string) => {
      const text = data.toString();
      this.pushLog("", text);
      if (this.onStdout) {
        this.onStdout(text);
      }
    });
    proc.stderr?.on("data", (data: Buffer | string) => {
      const text = data.toString();
      this.pushLog("[err] ", text);
      if (this.onStderr) {
        this.onStderr(text);
      }
    });
    proc.once("error", (err) => {
      if (this.child === proc) {
        this.child = null;
      }
      if (this.onError) {
        this.onError(err);
      } else {
        console.error("Chiron sidecar process error:", err);
      }
    });
    proc.once("exit", () => {
      if (this.child === proc) {
        this.child = null;
      }
    });
  }

  public async stop(): Promise<void> {
    if (this.stopPromise) {
      return this.stopPromise;
    }
    if (!this.child) {
      return;
    }
    const proc = this.child;

    if (proc.exitCode !== null || proc.killed) {
      this.child = null;
      return;
    }

    this.stopPromise = (async () => {
      try {
        if (process.platform === "win32" && proc.pid) {
          await new Promise<void>((resolve) => {
            if (proc.exitCode !== null) {
              resolve();
              return;
            }
            let done = false;
            const onProcExit = () => {
              if (!done) {
                done = true;
                clearTimeout(timer);
                resolve();
              }
            };
            proc.once("exit", onProcExit);
            const killer = spawn("taskkill", ["/pid", String(proc.pid), "/t", "/f"], {
              windowsHide: true,
              stdio: "ignore"
            });
            const timer = setTimeout(onProcExit, 3000);
            killer.once("exit", () => {
              setTimeout(onProcExit, 100);
            });
            killer.once("error", () => {
              setTimeout(onProcExit, 100);
            });
          });
          return;
        }

        proc.kill("SIGTERM");
        await new Promise<void>((resolve) => {
          let forceTimer: ReturnType<typeof setTimeout> | null = null;
          const done = () => {
            clearTimeout(termTimer);
            if (forceTimer) {
              clearTimeout(forceTimer);
            }
            resolve();
          };
          const termTimer = setTimeout(() => {
            if (proc.exitCode === null) {
              proc.kill("SIGKILL");
            }
            forceTimer = setTimeout(done, 500);
          }, 2000);
          proc.once("exit", done);
        });
      } finally {
        if (this.child === proc) {
          this.child = null;
        }
        this.stopPromise = null;
      }
    })();

    return this.stopPromise;
  }

  public isRunning(): boolean {
    return this.child !== null && this.child.exitCode === null && !this.child.killed;
  }
}
