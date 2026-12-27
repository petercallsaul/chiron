import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import {
  createStudioEnvironment,
  resizeRenderer,
  ResourceTracker
} from "../engine/threeUtils";
import {
  createBrushedMetalTexture,
  createPulseShaderMaterial,
  createWearablePcbTexture
} from "../engine/proceduralTextures";

interface ChironScene3DProps {
  explodeProgress: number;
  heroOffsetX?: number;
  cameraMode?: "hero" | "optical" | "pcb" | "explode";
}

export function ChironScene3D({
  explodeProgress,
  heroOffsetX = 0.0,
  cameraMode = "hero"
}: ChironScene3DProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const explodeRef = useRef(explodeProgress);
  const offsetXRef = useRef(heroOffsetX);
  const modeRef = useRef(cameraMode);
  const [fallbackActive, setFallbackActive] = useState(false);

  explodeRef.current = explodeProgress;
  offsetXRef.current = heroOffsetX;
  modeRef.current = cameraMode;

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const prefersReduced =
      window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
      document.documentElement.dataset.motion === "reduced";

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: "high-performance"
      });
    } catch {
      setFallbackActive(true);
      return;
    }

    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.24;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.display = "block";
    renderer.domElement.style.cursor = "grab";
    container.appendChild(renderer.domElement);

    const tracker = new ResourceTracker();
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(34, 1, 0.1, 100);
    camera.position.set(0, 1.9, 6.4);
    camera.lookAt(0, 0.25, 0);

    scene.environment = createStudioEnvironment(renderer, tracker);

    // High-contrast 3-point studio lighting + optical glow
    const keyLight = new THREE.DirectionalLight(0xffffff, 2.5);
    keyLight.position.set(4.5, 6.5, 5.2);
    scene.add(keyLight);

    const rimLeft = new THREE.DirectionalLight(0x99f6e4, 2.1);
    rimLeft.position.set(-5.5, 2.5, -4.5);
    scene.add(rimLeft);

    const rimBack = new THREE.DirectionalLight(0xe2e8f0, 1.3);
    rimBack.position.set(0.5, 1.5, -6.5);
    scene.add(rimBack);

    const ppgLight = new THREE.PointLight(0x14b8a6, 26, 7.5, 2);
    ppgLight.position.set(0, 0.7, 0.2);
    scene.add(ppgLight);

    const redLedLight = new THREE.PointLight(0xfb7185, 8, 3, 2);
    redLedLight.position.set(-0.22, 0.72, 0.08);
    scene.add(redLedLight);

    // Procedural PBR Textures
    const brushedRoughness = createBrushedMetalTexture(tracker);
    const pcbColorMap = createWearablePcbTexture(tracker);

    const titaniumMat = tracker.track(
      new THREE.MeshPhysicalMaterial({
        color: 0x161b24,
        metalness: 0.92,
        roughness: 0.28,
        roughnessMap: brushedRoughness,
        clearcoat: 0.55,
        clearcoatRoughness: 0.18
      })
    );
    const darkStrapMat = tracker.track(
      new THREE.MeshStandardMaterial({
        color: 0x0b0f15,
        metalness: 0.14,
        roughness: 0.72,
        roughnessMap: brushedRoughness
      })
    );
    const goldMat = tracker.track(
      new THREE.MeshStandardMaterial({
        color: 0xdfb259,
        metalness: 0.98,
        roughness: 0.18
      })
    );
    const steelMat = tracker.track(
      new THREE.MeshStandardMaterial({
        color: 0xcbd5e1,
        metalness: 0.94,
        roughness: 0.22
      })
    );
    const pcbTopMat = tracker.track(
      new THREE.MeshPhysicalMaterial({
        map: pcbColorMap,
        metalness: 0.38,
        roughness: 0.34,
        clearcoat: 0.35
      })
    );
    const pcbEdgeMat = tracker.track(
      new THREE.MeshStandardMaterial({ color: 0x071311, metalness: 0.3, roughness: 0.5 })
    );
    const chipMat = tracker.track(
      new THREE.MeshStandardMaterial({ color: 0x141920, metalness: 0.55, roughness: 0.34 })
    );
    const glassMat = tracker.track(
      new THREE.MeshPhysicalMaterial({
        color: 0x0b161b,
        metalness: 0.02,
        roughness: 0.05,
        clearcoat: 1.0,
        clearcoatRoughness: 0.03,
        transmission: 0.84,
        thickness: 0.52,
        ior: 1.62,
        iridescence: 0.65,
        iridescenceIOR: 1.38
      })
    );
    const pulseMatTeal = createPulseShaderMaterial(0x2dd4bf, 0.45, tracker);
    const pulseMatSilver = createPulseShaderMaterial(0xe2e8f0, 0.28, tracker);

    const rig = new THREE.Group();
    scene.add(rig);

    // Subtle grounded studio calibration ring below wearable
    const floorRing = new THREE.Mesh(
      new THREE.TorusGeometry(2.35, 0.008, 8, 96),
      pulseMatTeal
    );
    floorRing.rotation.x = Math.PI / 2;
    floorRing.position.y = -0.68;
    rig.add(floorRing);

    const floorRingOuter = new THREE.Mesh(
      new THREE.TorusGeometry(2.85, 0.005, 8, 96),
      tracker.track(
        new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.08 })
      )
    );
    floorRingOuter.rotation.x = Math.PI / 2;
    floorRingOuter.position.y = -0.68;
    rig.add(floorRingOuter);

    // === LAYER 0: Sculpted Titanium Unibody Strap, Lugs & Fluted Crown ===
    const bandLayer = new THREE.Group();

    // Contoured anatomical medical strap band
    const strap = new THREE.Mesh(
      new THREE.TorusGeometry(1.52, 0.165, 36, 120),
      darkStrapMat
    );
    strap.rotation.x = Math.PI / 2;
    strap.scale.set(1.06, 0.82, 2.05);
    bandLayer.add(strap);

    // Dual brushed titanium edge trims cradling the band
    for (const sign of [-1, 1]) {
      const trim = new THREE.Mesh(
        new THREE.TorusGeometry(1.52, 0.018, 12, 120),
        titaniumMat
      );
      trim.rotation.x = Math.PI / 2;
      trim.scale.set(1.06, 0.82, 1.0);
      trim.position.y = sign * 0.28;
      bandLayer.add(trim);
    }

    // Precision lower titanium chassis cradle
    const cradle = new THREE.Mesh(
      new THREE.CylinderGeometry(1.02, 1.08, 0.28, 72),
      titaniumMat
    );
    cradle.position.y = 0.36;
    bandLayer.add(cradle);

    // Dual machined lugs flanking the chassis
    for (const side of [-1, 1]) {
      const lug = new THREE.Mesh(
        new THREE.BoxGeometry(0.42, 0.18, 0.72),
        titaniumMat
      );
      lug.position.set(side * 1.12, 0.32, 0);
      bandLayer.add(lug);
    }

    // Tactile fluted side crown wheel (InstancedMesh = 1 draw call!)
    const crownBase = new THREE.Mesh(
      new THREE.CylinderGeometry(0.14, 0.14, 0.16, 32),
      goldMat
    );
    crownBase.rotation.z = Math.PI / 2;
    crownBase.position.set(1.09, 0.44, 0.32);
    bandLayer.add(crownBase);

    const teethGeo = new THREE.BoxGeometry(0.12, 0.018, 0.018);
    const crownTeeth = new THREE.InstancedMesh(teethGeo, steelMat, 18);
    const dummy = new THREE.Object3D();
    for (let i = 0; i < 18; i++) {
      const a = (i / 18) * Math.PI * 2;
      dummy.position.set(
        1.09,
        0.44 + Math.cos(a) * 0.145,
        0.32 + Math.sin(a) * 0.145
      );
      dummy.rotation.set(a, 0, 0);
      dummy.updateMatrix();
      crownTeeth.setMatrixAt(i, dummy.matrix);
    }
    crownTeeth.instanceMatrix.needsUpdate = true;
    bandLayer.add(crownTeeth);

    // 8 laser-cut perimeter chassis fastener screws (InstancedMesh)
    const screwGeo = new THREE.CylinderGeometry(0.032, 0.032, 0.025, 16);
    const screws = new THREE.InstancedMesh(screwGeo, steelMat, 8);
    for (let i = 0; i < 8; i++) {
      const a = (i / 8) * Math.PI * 2 + Math.PI / 8;
      dummy.position.set(Math.cos(a) * 0.94, 0.505, Math.sin(a) * 0.94);
      dummy.rotation.set(0, 0, 0);
      dummy.updateMatrix();
      screws.setMatrixAt(i, dummy.matrix);
    }
    screws.instanceMatrix.needsUpdate = true;
    bandLayer.add(screws);

    // Gold chamfered inner seating ring
    const collar = new THREE.Mesh(
      new THREE.TorusGeometry(0.92, 0.022, 16, 72),
      goldMat
    );
    collar.rotation.x = Math.PI / 2;
    collar.position.y = 0.5;
    bandLayer.add(collar);
    rig.add(bandLayer);

    // === LAYER 1: High-Detail Matte-Black Multi-Sensor I2C PCB ===
    const pcbLayer = new THREE.Group();
    const pcbDisc = new THREE.Mesh(
      new THREE.CylinderGeometry(0.86, 0.86, 0.06, 64),
      [pcbEdgeMat, pcbTopMat, pcbEdgeMat]
    );
    pcbDisc.position.y = 0.52;
    pcbLayer.add(pcbDisc);

    // Metallic RF shield can (center)
    const rfShield = new THREE.Mesh(
      new THREE.BoxGeometry(0.42, 0.085, 0.42),
      steelMat
    );
    rfShield.position.set(0, 0.59, 0);
    pcbLayer.add(rfShield);

    // Secondary sensor IC packages
    for (const c of [
      { x: -0.42, z: 0.24, w: 0.24, h: 0.055, d: 0.22 },
      { x: 0.44, z: -0.22, w: 0.26, h: 0.06, d: 0.2 },
      { x: 0.24, z: 0.42, w: 0.2, h: 0.045, d: 0.2 },
      { x: -0.28, z: -0.42, w: 0.22, h: 0.05, d: 0.16 }
    ]) {
      const ic = new THREE.Mesh(new THREE.BoxGeometry(c.w, c.h, c.d), chipMat);
      ic.position.set(c.x, 0.55 + c.h / 2, c.z);
      pcbLayer.add(ic);
    }

    // 24 gold contact perimeter pads (InstancedMesh)
    const padGeo = new THREE.BoxGeometry(0.046, 0.014, 0.095);
    const pads = new THREE.InstancedMesh(padGeo, goldMat, 24);
    for (let i = 0; i < 24; i++) {
      const a = (i / 24) * Math.PI * 2;
      dummy.position.set(Math.cos(a) * 0.74, 0.556, Math.sin(a) * 0.74);
      dummy.rotation.set(0, -a + Math.PI / 2, 0);
      dummy.updateMatrix();
      pads.setMatrixAt(i, dummy.matrix);
    }
    pads.instanceMatrix.needsUpdate = true;
    pcbLayer.add(pads);

    // 32 SMD micro-capacitors & resistors (InstancedMesh)
    const smdGeo = new THREE.BoxGeometry(0.042, 0.024, 0.022);
    const smds = new THREE.InstancedMesh(smdGeo, steelMat, 32);
    for (let i = 0; i < 32; i++) {
      const a = (i / 32) * Math.PI * 2;
      const r = i % 2 === 0 ? 0.54 : 0.63;
      dummy.position.set(Math.cos(a) * r, 0.562, Math.sin(a) * r);
      dummy.rotation.set(0, -a, 0);
      dummy.updateMatrix();
      smds.setMatrixAt(i, dummy.matrix);
    }
    smds.instanceMatrix.needsUpdate = true;
    pcbLayer.add(smds);
    rig.add(pcbLayer);

    // === LAYER 2: Crystal-Clear Optical Sapphire Dome + Visible Dual PPG LEDs ===
    const lensLayer = new THREE.Group();

    const bezelOuter = new THREE.Mesh(
      new THREE.TorusGeometry(0.86, 0.052, 28, 72),
      titaniumMat
    );
    bezelOuter.rotation.x = Math.PI / 2;
    bezelOuter.position.y = 0.66;
    lensLayer.add(bezelOuter);

    // Clear transmissive sapphire dome showing internal emitter array!
    const dome = new THREE.Mesh(
      new THREE.CylinderGeometry(0.82, 0.85, 0.11, 72),
      glassMat
    );
    dome.position.y = 0.66;
    lensLayer.add(dome);

    // Internal collimator optics rings
    const innerRing = new THREE.Mesh(
      new THREE.TorusGeometry(0.46, 0.016, 12, 64),
      steelMat
    );
    innerRing.rotation.x = Math.PI / 2;
    innerRing.position.y = 0.64;
    lensLayer.add(innerRing);

    // Dual MAX30102 optical diodes visible THROUGH clear sapphire
    const tealLed = new THREE.Mesh(
      new THREE.CylinderGeometry(0.085, 0.095, 0.04, 24),
      tracker.track(new THREE.MeshBasicMaterial({ color: 0x2dd4bf }))
    );
    tealLed.position.set(0.18, 0.625, 0);
    lensLayer.add(tealLed);

    const redLed = new THREE.Mesh(
      new THREE.CylinderGeometry(0.068, 0.075, 0.036, 24),
      tracker.track(new THREE.MeshBasicMaterial({ color: 0xfb7185 }))
    );
    redLed.position.set(-0.2, 0.625, 0.06);
    lensLayer.add(redLed);

    // Rotating precision calibrated reticle ring hovering slightly above glass
    const reticleRing = new THREE.Mesh(
      new THREE.TorusGeometry(1.16, 0.008, 8, 96),
      pulseMatSilver
    );
    reticleRing.rotation.x = Math.PI / 2;
    reticleRing.position.y = 0.72;
    lensLayer.add(reticleRing);

    // 3D curved telemetry pulse arc orbiting around the optical dome
    const arcPts: THREE.Vector3[] = [];
    for (let i = 0; i <= 48; i++) {
      const t = (i / 48) * Math.PI * 1.45;
      arcPts.push(new THREE.Vector3(Math.cos(t) * 1.48, 0.55 + Math.sin(t * 2) * 0.25, Math.sin(t) * 1.48));
    }
    const arcCurve = new THREE.CatmullRomCurve3(arcPts);
    const arcTube = new THREE.Mesh(
      new THREE.TubeGeometry(arcCurve, 64, 0.012, 8, false),
      pulseMatTeal
    );
    lensLayer.add(arcTube);
    rig.add(lensLayer);

    // === LAYER 3: Fine Bio-Telemetry Orbital Particle Field ===
    const pCount = 560;
    const pPos = new Float32Array(pCount * 3);
    for (let i = 0; i < pCount; i++) {
      const r = 1.7 + Math.random() * 1.65;
      const a = Math.random() * Math.PI * 2;
      const y = (Math.random() - 0.5) * 1.85;
      pPos[i * 3] = Math.cos(a) * r;
      pPos[i * 3 + 1] = y;
      pPos[i * 3 + 2] = Math.sin(a) * r;
    }
    const pGeo = new THREE.BufferGeometry();
    pGeo.setAttribute("position", new THREE.BufferAttribute(pPos, 3));
    const pMat = tracker.track(
      new THREE.PointsMaterial({
        color: 0x5eead4,
        size: 0.024,
        transparent: true,
        opacity: 0.48,
        depthWrite: false,
        blending: THREE.AdditiveBlending
      })
    );
    const particles = new THREE.Points(pGeo, pMat);
    rig.add(particles);

    tracker.track(rig);

    let pointerX = 0;
    let pointerY = 0;
    let isDragging = false;
    let dragStartX = 0;
    let userYaw = -0.45;
    let targetYaw = -0.45;
    let currentExplode = explodeRef.current;

    const camGoal = new THREE.Vector3(0, 1.9, 6.4);
    const lookGoal = new THREE.Vector3(0, 0.25, 0);
    const lookCurr = new THREE.Vector3(0, 0.25, 0);

    const onMove = (e: PointerEvent) => {
      pointerX = (e.clientX / window.innerWidth) * 2 - 1;
      pointerY = (e.clientY / window.innerHeight) * 2 - 1;
      if (isDragging) {
        targetYaw += (e.clientX - dragStartX) * 0.0085;
        dragStartX = e.clientX;
      }
    };
    const onDown = (e: PointerEvent) => {
      isDragging = true;
      dragStartX = e.clientX;
      renderer.domElement.style.cursor = "grabbing";
    };
    const onUp = () => {
      isDragging = false;
      renderer.domElement.style.cursor = "grab";
    };

    window.addEventListener("pointermove", onMove, { passive: true });
    renderer.domElement.addEventListener("pointerdown", onDown);
    window.addEventListener("pointerup", onUp, { passive: true });

    const onResize = () => resizeRenderer(renderer, camera, container);
    onResize();
    window.addEventListener("resize", onResize);

    let rafId = 0;
    let elapsed = 0;
    let lastSec = performance.now() / 1000;

    const renderFrame = (nowMs: number) => {
      const nowSec = nowMs / 1000;
      const dt = Math.min(0.05, Math.max(0, nowSec - lastSec));
      lastSec = nowSec;
      elapsed += dt;

      const mode = modeRef.current;
      const desiredExplode = mode === "explode" ? 1 : mode === "pcb" ? 0.68 : mode === "optical" ? 0.42 : explodeRef.current;
      currentExplode += (desiredExplode - currentExplode) * 0.09;

      // Physically separate layers with refined axial rotation
      bandLayer.position.y = -0.68 * currentExplode;
      pcbLayer.position.y = 0.06 * currentExplode;
      lensLayer.position.y = 1.02 * currentExplode;
      pcbLayer.rotation.y = currentExplode * 0.55;
      lensLayer.rotation.y = -currentExplode * 0.35;
      reticleRing.rotation.z = elapsed * 0.35;

      // Camera choreography per mode
      if (mode === "optical") {
        camGoal.set(0.8, 2.35, 3.6);
        lookGoal.set(0, 0.95, 0);
      } else if (mode === "pcb") {
        camGoal.set(-0.6, 2.85, 3.4);
        lookGoal.set(0, 0.42, 0);
      } else if (mode === "explode") {
        camGoal.set(0.4, 1.55, 6.9);
        lookGoal.set(0, 0.15, 0);
      } else {
        camGoal.set(0, 1.9, 6.45);
        lookGoal.set(0, 0.2, 0);
      }
      camera.position.lerp(camGoal, 0.06);
      lookCurr.lerp(lookGoal, 0.08);
      camera.lookAt(lookCurr);

      if (!isDragging && !prefersReduced) {
        targetYaw += dt * 0.12;
      }
      userYaw += (targetYaw - userYaw) * 0.075;

      rig.position.x = offsetXRef.current * (1 - currentExplode * 0.45);
      rig.rotation.y = userYaw + pointerX * 0.14;
      rig.rotation.x = 0.22 + pointerY * 0.08 + currentExplode * 0.12;
      rig.position.y = 0.48 + Math.sin(elapsed * 1.15) * 0.055;

      // Dual-LED PPG heartbeat (72 bpm)
      const beat = Math.pow(Math.max(0, Math.sin(elapsed * Math.PI * 2 * 1.2)), 9);
      ppgLight.intensity = 18 + beat * 30;
      redLedLight.intensity = 5 + beat * 12;

      pulseMatTeal.uniforms.uTime.value = elapsed;
      pulseMatSilver.uniforms.uTime.value = elapsed;
      particles.rotation.y = -elapsed * 0.06;

      renderer.render(scene, camera);

      if (!prefersReduced) {
        rafId = requestAnimationFrame(renderFrame);
      }
    };

    const onLost = (e: Event) => {
      e.preventDefault();
      cancelAnimationFrame(rafId);
    };
    const onRestored = () => {
      lastSec = performance.now() / 1000;
      rafId = requestAnimationFrame(renderFrame);
    };
    renderer.domElement.addEventListener("webglcontextlost", onLost);
    renderer.domElement.addEventListener("webglcontextrestored", onRestored);

    rafId = requestAnimationFrame(renderFrame);

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      renderer.domElement.removeEventListener("pointerdown", onDown);
      renderer.domElement.removeEventListener("webglcontextlost", onLost);
      renderer.domElement.removeEventListener("webglcontextrestored", onRestored);
      tracker.disposeAll();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, []);

  if (fallbackActive) {
    return (
      <img
        src={`${import.meta.env.BASE_URL}media/hero-device.jpg`}
        alt="Chiron wearable wrist sensor"
        className="hero-media"
      />
    );
  }

  return (
    <div
      ref={containerRef}
      className="scene3d-host"
      aria-label="Interactive 3D Chiron wearable sensor assembly — drag to rotate"
    />
  );
}
