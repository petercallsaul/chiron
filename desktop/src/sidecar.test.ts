// @vitest-environment node
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PythonSidecarManager } from "../electron/sidecar";

const tempDirs: string[] = [];

afterEach(() => {
  for (const dir of tempDirs.splice(0, tempDirs.length)) {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

describe("PythonSidecarManager", () => {
  it("resolves frozen sidecar executable when bundled under resourcesPath", () => {
    const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "chiron-sidecar-test-"));
    tempDirs.push(tmpRoot);

    const sidecarDir = path.join(tmpRoot, "sidecar");
    fs.mkdirSync(sidecarDir, { recursive: true });
    const binName = process.platform === "win32" ? "chiron-sidecar.exe" : "chiron-sidecar";
    const binPath = path.join(sidecarDir, binName);
    fs.writeFileSync(binPath, "stub");

    const manager = new PythonSidecarManager({
      repoRoot: path.join(tmpRoot, "python"),
      resourcesPath: tmpRoot,
      configDir: path.join(tmpRoot, "python", "config"),
      dbPath: path.join(tmpRoot, "userData", "chiron_local.db"),
      mode: "mock",
      port: 9876
    });

    const cmd = manager.resolveCommand();
    expect(cmd.isFrozenBinary).toBe(true);
    expect(cmd.command).toBe(binPath);
    expect(cmd.args).toEqual([
      "--host",
      "127.0.0.1",
      "--port",
      "9876",
      "--mode",
      "mock",
      "--config-dir",
      path.join(tmpRoot, "python", "config"),
      "--db-path",
      path.join(tmpRoot, "userData", "chiron_local.db")
    ]);
  });

  it("falls back to python module mode when frozen binary is absent", () => {
    const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "chiron-sidecar-dev-"));
    tempDirs.push(tmpRoot);

    const manager = new PythonSidecarManager({
      repoRoot: tmpRoot,
      mode: "mock"
    });

    const cmd = manager.resolveCommand();
    expect(cmd.isFrozenBinary).toBe(false);
    expect(cmd.args.slice(0, 2)).toEqual(["-m", "chiron.api"]);
  });

  it("drains pipes, clears dead child state, handles ENOENT errors, and stops cleanly", async () => {
    const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "chiron-sidecar-life-"));
    tempDirs.push(tmpRoot);

    const badManager = new PythonSidecarManager({
      repoRoot: tmpRoot
    });
    vi.spyOn(badManager, "resolveCommand").mockReturnValue({
      command: path.join(tmpRoot, "missing-sidecar.exe"),
      args: [],
      isFrozenBinary: true
    });
    const capturedErrors: Error[] = [];
    badManager.onError = (err) => capturedErrors.push(err);
    expect(badManager.isRunning()).toBe(false);
    badManager.start();
    await vi.waitFor(() => expect(badManager.isRunning()).toBe(false), { timeout: 3000 });
    expect(capturedErrors.length).toBeGreaterThanOrEqual(1);

    // Real child process writing >140 KB to stdout/stderr to verify pipe draining does not block
    const floodScript = path.join(tmpRoot, "flood.cjs");
    fs.writeFileSync(
      floodScript,
      [
        'console.log("x".repeat(80000));',
        'console.error("y".repeat(80000));',
        'console.log("PIPE_DRAINED_OK");',
        'setInterval(() => {}, 500);'
      ].join("\n")
    );
    const liveManager = new PythonSidecarManager({ repoRoot: tmpRoot });
    vi.spyOn(liveManager, "resolveCommand").mockReturnValue({
      command: process.execPath,
      args: [floodScript],
      isFrozenBinary: true
    });

    const stdoutChunks: string[] = [];
    liveManager.onStdout = (chunk) => stdoutChunks.push(chunk);
    liveManager.start();
    expect(liveManager.isRunning()).toBe(true);

    await vi.waitFor(
      () => expect(stdoutChunks.join("")).toContain("PIPE_DRAINED_OK"),
      { timeout: 3000 }
    );
    await liveManager.stop();
    expect(liveManager.isRunning()).toBe(false);

    // Quick-exiting child clears dead state so start() can launch again (no dead-state lock)
    const exitScript = path.join(tmpRoot, "exit1.cjs");
    fs.writeFileSync(exitScript, "process.exit(1);");
    const exitManager = new PythonSidecarManager({ repoRoot: tmpRoot });
    vi.spyOn(exitManager, "resolveCommand").mockReturnValue({
      command: process.execPath,
      args: [exitScript],
      isFrozenBinary: true
    });
    exitManager.start();
    await vi.waitFor(() => expect(exitManager.isRunning()).toBe(false), { timeout: 3000 });
    exitManager.start();
    expect(exitManager.isRunning()).toBe(true);
    await vi.waitFor(() => expect(exitManager.isRunning()).toBe(false), { timeout: 3000 });
  });

  it("excludes firebase-adminsdk and serviceAccountKey secrets in electron-builder filters", () => {
    const pkgPath = path.resolve(__dirname, "..", "package.json");
    const pkg = JSON.parse(fs.readFileSync(pkgPath, "utf8")) as {
      dependencies?: Record<string, string>;
      build: { files?: string[]; extraResources: Array<{ filter?: string[] }> };
    };
    expect(pkg.build.files).toContain("!node_modules/**/*");
    expect(Object.keys(pkg.dependencies ?? {})).toEqual([]);
    for (const res of pkg.build.extraResources) {
      expect(res.filter).toContain("!**/*firebase-adminsdk*.json");
      expect(res.filter).toContain("!**/serviceAccountKey.json");
    }
  });

  it("appends explicit --camera-mode and --sensor-mode flags when configured", () => {
    const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "chiron-sidecar-modes-"));
    tempDirs.push(tmpRoot);

    const manager = new PythonSidecarManager({
      repoRoot: tmpRoot,
      mode: "mock",
      cameraMode: "opencv",
      sensorMode: "mock",
      port: 8765,
    });

    const cmd = manager.resolveCommand();
    expect(cmd.args).toContain("--camera-mode");
    expect(cmd.args).toContain("opencv");
    expect(cmd.args).toContain("--sensor-mode");
    expect(cmd.args).toContain("mock");
  });
});
