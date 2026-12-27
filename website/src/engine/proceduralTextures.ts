import * as THREE from "three";
import { ResourceTracker } from "./threeUtils";

/**
 * Generates a high-resolution 1024x1024 brushed-anodized roughness map
 * so metallic surfaces catch authentic directional specular streaks.
 */
export function createBrushedMetalTexture(tracker: ResourceTracker): THREE.CanvasTexture {
  const size = 512;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d")!;

  ctx.fillStyle = "#5a5a5a";
  ctx.fillRect(0, 0, size, size);

  for (let i = 0; i < 640; i++) {
    const y = Math.random() * size;
    const alpha = 0.04 + Math.random() * 0.14;
    const light = Math.random() > 0.5 ? 210 : 30;
    ctx.strokeStyle = `rgba(${light},${light},${light},${alpha})`;
    ctx.lineWidth = 0.6 + Math.random() * 1.2;
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(size, y + (Math.random() - 0.5) * 4);
    ctx.stroke();
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(3, 2);
  tracker.track(tex);
  return tex;
}

/**
 * Generates a 1024x1024 circular matte-black/emerald wearable PCB texture
 * with copper trace buses, via rings, gold pads, and crisp silkscreen markings.
 */
export function createWearablePcbTexture(tracker: ResourceTracker): THREE.CanvasTexture {
  const s = 1024;
  const c = s / 2;
  const canvas = document.createElement("canvas");
  canvas.width = s;
  canvas.height = s;
  const ctx = canvas.getContext("2d")!;

  ctx.fillStyle = "#06110f";
  ctx.fillRect(0, 0, s, s);

  // Fine copper ground pour grid
  ctx.strokeStyle = "rgba(20, 184, 166, 0.08)";
  ctx.lineWidth = 2;
  for (let r = 80; r < 490; r += 34) {
    ctx.beginPath();
    ctx.arc(c, c, r, 0, Math.PI * 2);
    ctx.stroke();
  }

  // Radial copper signal traces from center IC to perimeter pads
  for (let i = 0; i < 24; i++) {
    const a = (i / 24) * Math.PI * 2;
    ctx.strokeStyle = i % 3 === 0 ? "rgba(212, 168, 83, 0.72)" : "rgba(45, 212, 191, 0.48)";
    ctx.lineWidth = i % 3 === 0 ? 5 : 3;
    ctx.beginPath();
    ctx.moveTo(c + Math.cos(a) * 115, c + Math.sin(a) * 115);
    ctx.lineTo(c + Math.cos(a + 0.08) * 260, c + Math.sin(a + 0.08) * 260);
    ctx.lineTo(c + Math.cos(a) * 410, c + Math.sin(a) * 410);
    ctx.stroke();

    // Gold plated via hole
    ctx.fillStyle = "#d4a853";
    ctx.beginPath();
    ctx.arc(c + Math.cos(a) * 320, c + Math.sin(a) * 320, 8, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#05070a";
    ctx.beginPath();
    ctx.arc(c + Math.cos(a) * 320, c + Math.sin(a) * 320, 3.5, 0, Math.PI * 2);
    ctx.fill();
  }

  // Outer calibrated silkscreen ring
  ctx.strokeStyle = "rgba(255,255,255,0.42)";
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.arc(c, c, 456, 0, Math.PI * 2);
  ctx.stroke();

  ctx.fillStyle = "rgba(255,255,255,0.72)";
  ctx.font = "600 22px monospace";
  ctx.textAlign = "center";
  ctx.fillText("CHIRON-W1 · REV 1.4", c, c + 382);
  ctx.fillStyle = "rgba(45,212,191,0.8)";
  ctx.font = "600 18px monospace";
  ctx.fillText("I2C 3.3V · MAX30102 / MPU6050", c, c - 368);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tracker.track(tex);
  return tex;
}

/**
 * Generates a 1024x680 matte-black Raspberry Pi 4 Carrier PCB texture
 * with authentic silkscreen chip identifiers, mitered copper buses, and gold fingers.
 */
export function createPiPcbTexture(tracker: ResourceTracker): THREE.CanvasTexture {
  const w = 1024;
  const h = 680;
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d")!;

  ctx.fillStyle = "#07100f";
  ctx.fillRect(0, 0, w, h);

  // Subtle architectural solder-mask grid
  ctx.strokeStyle = "rgba(255,255,255,0.035)";
  ctx.lineWidth = 1.5;
  for (let x = 0; x < w; x += 32) {
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, h);
    ctx.stroke();
  }
  for (let y = 0; y < h; y += 32) {
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(w, y);
    ctx.stroke();
  }

  // Border frame silkscreen
  ctx.strokeStyle = "rgba(255,255,255,0.22)";
  ctx.lineWidth = 4;
  ctx.strokeRect(20, 20, w - 40, h - 40);

  // Gold edge connector fingers bottom-center
  for (let i = 0; i < 24; i++) {
    ctx.fillStyle = "#d4a853";
    ctx.fillRect(280 + i * 19, h - 38, 11, 24);
  }

  // Helper to draw silkscreen box + label
  const drawChipLegend = (cx: number, cy: number, title: string, addr: string) => {
    ctx.strokeStyle = "rgba(45, 212, 191, 0.45)";
    ctx.lineWidth = 2.5;
    ctx.strokeRect(cx - 86, cy - 66, 172, 132);
    ctx.fillStyle = "rgba(255,255,255,0.82)";
    ctx.font = "700 20px monospace";
    ctx.textAlign = "center";
    ctx.fillText(title, cx, cy + 90);
    ctx.fillStyle = "rgba(45, 212, 191, 0.9)";
    ctx.font = "600 16px monospace";
    ctx.fillText(addr, cx, cy + 112);
  };

  drawChipLegend(188, 195, "MPU6050", "0x68 · 100 Hz");
  drawChipLegend(188, 480, "MAX30102", "0x57 · 100 Hz");
  drawChipLegend(478, 520, "ADS1115 + AD8232", "0x48 · 125 Hz");
  drawChipLegend(812, 205, "MAX30205", "0x49 · 5 Hz");
  drawChipLegend(812, 485, "CSI CAM", "30 FPS · C1-C6");

  // Main Pi SoC Legend
  ctx.fillStyle = "rgba(255,255,255,0.52)";
  ctx.font = "600 18px monospace";
  ctx.textAlign = "center";
  ctx.fillText("RPI 4B · I2C BUS 1 · 3.3V LOGIC", w / 2, 64);

  // Subtle decorative mitered copper lines
  ctx.strokeStyle = "rgba(212, 168, 83, 0.32)";
  ctx.lineWidth = 3;
  for (let i = 0; i < 6; i++) {
    const y = 260 + i * 28;
    ctx.beginPath();
    ctx.moveTo(274, y);
    ctx.lineTo(340, y);
    ctx.lineTo(380, y - 35);
    ctx.lineTo(460, y - 35);
    ctx.stroke();
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tracker.track(tex);
  return tex;
}

/**
 * Custom GLSL ES 3.00 traveling-pulse shader for 3D telemetry arcs & PCB traces.
 */
export function createPulseShaderMaterial(
  colorHex: number,
  speed: number,
  tracker: ResourceTracker
): THREE.ShaderMaterial {
  const mat = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    uniforms: {
      uTime: { value: 0 },
      uSpeed: { value: speed },
      uColor: { value: new THREE.Color(colorHex) }
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uTime;
      uniform float uSpeed;
      uniform vec3 uColor;
      varying vec2 vUv;
      void main() {
        float flow = fract(vUv.x * 2.0 - uTime * uSpeed);
        float head = smoothstep(0.68, 0.96, flow) * (1.0 - smoothstep(0.96, 1.0, flow));
        float tail = smoothstep(0.15, 0.92, flow) * 0.25;
        float alpha = clamp(head * 1.15 + tail + 0.12, 0.0, 1.0);
        gl_FragColor = vec4(uColor * (1.0 + head * 1.6), alpha);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }
    `
  });
  tracker.track(mat);
  return mat;
}
