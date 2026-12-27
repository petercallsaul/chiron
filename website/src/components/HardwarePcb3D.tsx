import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import {
  createStudioEnvironment,
  resizeRenderer,
  ResourceTracker
} from "../engine/threeUtils";
import {
  createBrushedMetalTexture,
  createPiPcbTexture,
  createPulseShaderMaterial
} from "../engine/proceduralTextures";

interface HardwarePcb3DProps {
  selectedId: string;
  onSelect: (id: string) => void;
}

const CHIP_POSITIONS: Record<string, { x: number; z: number; w: number; d: number; h: number }> = {
  mpu6050: { x: -1.52, z: -0.72, w: 0.72, d: 0.72, h: 0.22 },
  max30102: { x: -1.52, z: 0.68, w: 0.76, d: 0.6, h: 0.2 },
  ads1115_ecg: { x: -0.14, z: 0.88, w: 0.94, d: 0.66, h: 0.24 },
  max30205: { x: 1.4, z: -0.68, w: 0.72, d: 0.72, h: 0.22 },
  camera: { x: 1.4, z: 0.72, w: 0.82, d: 0.82, h: 0.42 }
};

export function HardwarePcb3D({ selectedId, onSelect }: HardwarePcb3DProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const selectedRef = useRef(selectedId);
  const onSelectRef = useRef(onSelect);
  const [fallback, setFallback] = useState(false);

  selectedRef.current = selectedId;
  onSelectRef.current = onSelect;

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      setFallback(true);
      return;
    }

    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.24;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.display = "block";
    container.appendChild(renderer.domElement);

    const tracker = new ResourceTracker();
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 100);
    camera.position.set(0, 4.3, 4.8);

    scene.environment = createStudioEnvironment(renderer, tracker);

    const key = new THREE.DirectionalLight(0xffffff, 2.5);
    key.position.set(4, 7, 4.5);
    scene.add(key);

    const tealRim = new THREE.DirectionalLight(0x5eead4, 1.8);
    tealRim.position.set(-5, 3, -5);
    scene.add(tealRim);

    const focusLight = new THREE.PointLight(0x14b8a6, 26, 5.5, 2);
    focusLight.position.set(0, 1.15, 0);
    scene.add(focusLight);

    const pcbTex = createPiPcbTexture(tracker);
    const brushedRough = createBrushedMetalTexture(tracker);

    const boardSideMat = tracker.track(
      new THREE.MeshStandardMaterial({ color: 0x091614, metalness: 0.3, roughness: 0.45 })
    );
    const boardTopMat = tracker.track(
      new THREE.MeshPhysicalMaterial({
        map: pcbTex,
        metalness: 0.34,
        roughness: 0.36,
        clearcoat: 0.32
      })
    );
    const goldMat = tracker.track(
      new THREE.MeshStandardMaterial({ color: 0xdfb259, metalness: 0.98, roughness: 0.18 })
    );
    const steelMat = tracker.track(
      new THREE.MeshStandardMaterial({
        color: 0xcbd5e1,
        metalness: 0.94,
        roughness: 0.24,
        roughnessMap: brushedRough
      })
    );
    const heatsinkMat = tracker.track(
      new THREE.MeshStandardMaterial({
        color: 0x161c24,
        metalness: 0.92,
        roughness: 0.25,
        roughnessMap: brushedRough
      })
    );
    const chipMat = tracker.track(
      new THREE.MeshPhysicalMaterial({
        color: 0x10151c,
        metalness: 0.48,
        roughness: 0.32,
        clearcoat: 0.35
      })
    );
    const activeChipMat = tracker.track(
      new THREE.MeshPhysicalMaterial({
        color: 0x0b2623,
        metalness: 0.55,
        roughness: 0.22,
        clearcoat: 0.65,
        emissive: 0x14b8a6,
        emissiveIntensity: 0.55
      })
    );

    const pulseTraceMat = createPulseShaderMaterial(0x2dd4bf, 0.8, tracker);
    const idleTraceMat = tracker.track(
      new THREE.MeshBasicMaterial({ color: 0x14b8a6, transparent: true, opacity: 0.22 })
    );

    const group = new THREE.Group();
    scene.add(group);

    // Matte-Black Textured PCB with Silkscreen
    const board = new THREE.Mesh(
      new THREE.BoxGeometry(4.8, 0.15, 3.2),
      [boardSideMat, boardSideMat, boardTopMat, boardSideMat, boardSideMat, boardSideMat]
    );
    group.add(board);

    // 4 gold mounting standoffs
    for (const [hx, hz] of [
      [-2.14, -1.36],
      [2.14, -1.36],
      [-2.14, 1.36],
      [2.14, 1.36]
    ]) {
      const ring = new THREE.Mesh(new THREE.TorusGeometry(0.11, 0.036, 12, 24), goldMat);
      ring.rotation.x = Math.PI / 2;
      ring.position.set(hx, 0.08, hz);
      group.add(ring);
    }

    // 40-Pin Gold GPIO Header Array (InstancedMesh = 1 draw call!)
    const gpioShroud = new THREE.Mesh(
      new THREE.BoxGeometry(2.08, 0.12, 0.24),
      tracker.track(new THREE.MeshStandardMaterial({ color: 0x0c0f14, roughness: 0.7 }))
    );
    gpioShroud.position.set(0, 0.135, -1.38);
    group.add(gpioShroud);

    const pinGeo = new THREE.CylinderGeometry(0.015, 0.015, 0.22, 8);
    const gpioPins = new THREE.InstancedMesh(pinGeo, goldMat, 40);
    const dummy = new THREE.Object3D();
    for (let i = 0; i < 40; i++) {
      const col = Math.floor(i / 2);
      const row = i % 2;
      dummy.position.set(-0.95 + col * 0.1, 0.22, -1.425 + row * 0.09);
      dummy.rotation.set(0, 0, 0);
      dummy.updateMatrix();
      gpioPins.setMatrixAt(i, dummy.matrix);
    }
    gpioPins.instanceMatrix.needsUpdate = true;
    group.add(gpioPins);

    // Central Pi 4 SoC + Anodized Heatsink Fins (InstancedMesh)
    const socBase = new THREE.Mesh(new THREE.BoxGeometry(0.95, 0.1, 0.95), steelMat);
    socBase.position.set(0, 0.12, -0.25);
    group.add(socBase);

    const finGeo = new THREE.BoxGeometry(0.05, 0.36, 0.88);
    const fins = new THREE.InstancedMesh(finGeo, heatsinkMat, 9);
    for (let i = 0; i < 9; i++) {
      dummy.position.set(-0.36 + i * 0.09, 0.33, -0.25);
      dummy.updateMatrix();
      fins.setMatrixAt(i, dummy.matrix);
    }
    fins.instanceMatrix.needsUpdate = true;
    group.add(fins);

    // 24 SMD Decoupling Capacitors (InstancedMesh)
    const smdGeo = new THREE.BoxGeometry(0.06, 0.04, 0.036);
    const smds = new THREE.InstancedMesh(smdGeo, steelMat, 24);
    for (let i = 0; i < 24; i++) {
      const side = i < 12 ? -0.78 : 0.78;
      dummy.position.set(side, 0.095, -0.95 + (i % 12) * 0.15);
      dummy.updateMatrix();
      smds.setMatrixAt(i, dummy.matrix);
    }
    smds.instanceMatrix.needsUpdate = true;
    group.add(smds);

    // Interactive sensor chips + curved 3D GLSL bus traces
    const clickableMeshes: THREE.Mesh[] = [];
    const chipMeshes: Record<string, THREE.Mesh> = {};
    const traceMeshes: Record<string, THREE.Mesh> = {};

    for (const [id, spec] of Object.entries(CHIP_POSITIONS)) {
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(spec.w, spec.h, spec.d), chipMat);
      mesh.position.set(spec.x, 0.075 + spec.h / 2, spec.z);
      mesh.userData.nodeId = id;
      group.add(mesh);
      clickableMeshes.push(mesh);
      chipMeshes[id] = mesh;

      // Silver QFN lead bevel strip
      const leadStrip = new THREE.Mesh(
        new THREE.BoxGeometry(spec.w + 0.06, 0.024, spec.d + 0.06),
        steelMat
      );
      leadStrip.position.set(spec.x, 0.092, spec.z);
      group.add(leadStrip);

      // Curved 3D Tube trace with traveling GLSL data pulse straight to Pi 4 SoC
      const curve = new THREE.CatmullRomCurve3([
        new THREE.Vector3(spec.x, 0.09, spec.z),
        new THREE.Vector3(spec.x * 0.52, 0.12, (spec.z - 0.25) * 0.55),
        new THREE.Vector3(0, 0.09, -0.25)
      ]);
      const tube = new THREE.Mesh(
        new THREE.TubeGeometry(curve, 28, 0.022, 8, false),
        idleTraceMat
      );
      group.add(tube);
      traceMeshes[id] = tube;

      if (id === "camera") {
        const lens = new THREE.Mesh(
          new THREE.CylinderGeometry(0.24, 0.29, 0.18, 36),
          tracker.track(
            new THREE.MeshPhysicalMaterial({
              color: 0x05090d,
              metalness: 0.12,
              roughness: 0.06,
              clearcoat: 1.0,
              iridescence: 0.6
            })
          )
        );
        lens.position.set(spec.x, 0.075 + spec.h + 0.08, spec.z);
        group.add(lens);
        const lensRing = new THREE.Mesh(new THREE.TorusGeometry(0.24, 0.016, 12, 36), goldMat);
        lensRing.rotation.x = Math.PI / 2;
        lensRing.position.set(spec.x, 0.075 + spec.h + 0.16, spec.z);
        group.add(lensRing);
      }
    }

    const selectRing = new THREE.Mesh(
      new THREE.TorusGeometry(0.6, 0.026, 16, 56),
      tracker.track(new THREE.MeshBasicMaterial({ color: 0x2dd4bf }))
    );
    selectRing.rotation.x = Math.PI / 2;
    selectRing.position.y = 0.1;
    group.add(selectRing);

    tracker.track(group);

    // Raycast click-a-chip + pointer drag tilt
    const raycaster = new THREE.Raycaster();
    const ndc = new THREE.Vector2();
    let userOffset = 0;
    let isDown = false;
    let startX = 0;
    let moved = false;

    const onDown = (e: PointerEvent) => {
      isDown = true;
      moved = false;
      startX = e.clientX;
    };
    const onMove = (e: PointerEvent) => {
      if (!isDown) return;
      const dx = e.clientX - startX;
      if (Math.abs(dx) > 4) moved = true;
      userOffset = Math.max(-1.2, Math.min(1.2, userOffset + dx * 0.006));
      startX = e.clientX;
    };
    const onUp = (e: PointerEvent) => {
      isDown = false;
      if (moved) return;
      const rect = renderer.domElement.getBoundingClientRect();
      ndc.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      ndc.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(ndc, camera);
      const hits = raycaster.intersectObjects(clickableMeshes, false);
      if (hits.length > 0) {
        const nodeId = hits[0].object.userData.nodeId as string | undefined;
        if (nodeId) onSelectRef.current(nodeId);
      }
    };

    renderer.domElement.addEventListener("pointerdown", onDown);
    window.addEventListener("pointermove", onMove, { passive: true });
    window.addEventListener("pointerup", onUp, { passive: true });
    renderer.domElement.style.cursor = "pointer";

    const onResize = () => resizeRenderer(renderer, camera, container);
    onResize();
    window.addEventListener("resize", onResize);

    const lookCurr = new THREE.Vector3(0, 0, 0);
    const camGoal = new THREE.Vector3(0, 4.3, 4.8);
    let rafId = 0;
    let elapsed = 0;
    let last = performance.now() / 1000;

    const animate = (nowMs: number) => {
      const nowSec = nowMs / 1000;
      const dt = Math.min(0.05, Math.max(0, nowSec - last));
      last = nowSec;
      elapsed += dt;

      const activeId = selectedRef.current;
      const spec = CHIP_POSITIONS[activeId] ?? CHIP_POSITIONS.mpu6050;

      for (const [id, mesh] of Object.entries(chipMeshes)) {
        mesh.material = id === activeId ? activeChipMat : chipMat;
      }
      for (const [id, trace] of Object.entries(traceMeshes)) {
        trace.material = id === activeId ? pulseTraceMat : idleTraceMat;
      }

      pulseTraceMat.uniforms.uTime.value = elapsed;
      selectRing.position.x += (spec.x - selectRing.position.x) * 0.14;
      selectRing.position.z += (spec.z - selectRing.position.z) * 0.14;
      selectRing.scale.setScalar(1 + Math.sin(elapsed * 3.8) * 0.06);

      focusLight.position.x = selectRing.position.x;
      focusLight.position.z = selectRing.position.z;

      group.rotation.y += (userOffset - group.rotation.y) * 0.08;

      camGoal.set(spec.x * 0.65, 3.05, spec.z * 0.35 + 4.15);
      camera.position.lerp(camGoal, 0.06);
      lookCurr.lerp(new THREE.Vector3(spec.x * 0.45, 0.12, spec.z * 0.32), 0.08);
      camera.lookAt(lookCurr);

      renderer.render(scene, camera);
      rafId = requestAnimationFrame(animate);
    };

    const onLost = (e: Event) => {
      e.preventDefault();
      cancelAnimationFrame(rafId);
    };
    const onRestored = () => {
      last = performance.now() / 1000;
      rafId = requestAnimationFrame(animate);
    };
    renderer.domElement.addEventListener("webglcontextlost", onLost);
    renderer.domElement.addEventListener("webglcontextrestored", onRestored);

    rafId = requestAnimationFrame(animate);

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("resize", onResize);
      renderer.domElement.removeEventListener("pointerdown", onDown);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      renderer.domElement.removeEventListener("webglcontextlost", onLost);
      renderer.domElement.removeEventListener("webglcontextrestored", onRestored);
      tracker.disposeAll();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, []);

  if (fallback) {
    return (
      <img
        src={`${import.meta.env.BASE_URL}media/hardware-pcb.jpg`}
        alt="Chiron PCB module"
        style={{ width: "100%", height: "100%", objectFit: "cover", borderRadius: 10 }}
      />
    );
  }

  return (
    <div
      ref={containerRef}
      style={{
        width: "100%",
        height: 390,
        background: "#05070A",
        borderRadius: 12,
        overflow: "hidden",
        border: "1px solid rgba(255,255,255,0.09)"
      }}
      aria-label="Interactive 3D Raspberry Pi 4 I2C PCB — drag to rotate, click any chip to inspect"
    />
  );
}
