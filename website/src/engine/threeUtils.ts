import * as THREE from "three";

export class ResourceTracker {
  private readonly disposables = new Set<{ dispose: () => void }>();

  track<T>(resource: T): T {
    if (
      resource &&
      typeof resource === "object" &&
      "dispose" in resource &&
      typeof (resource as { dispose?: unknown }).dispose === "function"
    ) {
      this.disposables.add(resource as { dispose: () => void });
    }
    if (resource instanceof THREE.Object3D) {
      resource.traverse((obj) => {
        if ("geometry" in obj && obj.geometry) this.track(obj.geometry);
        if ("material" in obj && obj.material) {
          const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
          for (const m of mats) {
            this.track(m);
            for (const val of Object.values(m)) {
              if (val instanceof THREE.Texture) this.track(val);
            }
            if ("uniforms" in m && m.uniforms && typeof m.uniforms === "object") {
              for (const u of Object.values(
                m.uniforms as Record<string, { value: unknown }>
              )) {
                if (u?.value instanceof THREE.Texture) this.track(u.value);
              }
            }
          }
        }
      });
    }
    return resource;
  }

  disposeAll() {
    for (const item of this.disposables) {
      item.dispose();
    }
    this.disposables.clear();
  }
}

/**
 * Generates a procedural studio softbox PMREM environment map locally
 * (zero external HDR fetch, crisp reflections on dark anodized aluminum & glass).
 */
export function createStudioEnvironment(
  renderer: THREE.WebGLRenderer,
  tracker: ResourceTracker
): THREE.Texture {
  const pmrem = new THREE.PMREMGenerator(renderer);
  pmrem.compileEquirectangularShader();

  const envScene = new THREE.Scene();
  envScene.background = new THREE.Color(0x040608);

  // Soft overhead white key strip
  const topStrip = new THREE.Mesh(
    new THREE.PlaneGeometry(14, 4),
    new THREE.MeshBasicMaterial({ color: new THREE.Color(3.2, 3.3, 3.6) })
  );
  topStrip.position.set(0, 7, 2);
  topStrip.rotation.x = Math.PI / 2;
  envScene.add(topStrip);

  // Cool silver rim panel left
  const leftRim = new THREE.Mesh(
    new THREE.PlaneGeometry(6, 10),
    new THREE.MeshBasicMaterial({ color: new THREE.Color(1.6, 1.8, 2.2) })
  );
  leftRim.position.set(-8, 1, -2);
  leftRim.lookAt(0, 0, 0);
  envScene.add(leftRim);

  // Subtle surgical-teal accent reflection panel right-rear
  const tealRim = new THREE.Mesh(
    new THREE.PlaneGeometry(7, 8),
    new THREE.MeshBasicMaterial({ color: new THREE.Color(0.25, 2.4, 2.15) })
  );
  tealRim.position.set(8, 2, -5);
  tealRim.lookAt(0, 0, 0);
  envScene.add(tealRim);

  const rt = pmrem.fromScene(envScene, 0.04);
  tracker.track(rt);
  tracker.track(rt.texture);

  envScene.traverse((obj) => {
    if (obj instanceof THREE.Mesh) {
      obj.geometry.dispose();
      if (obj.material instanceof THREE.Material) obj.material.dispose();
    }
  });
  pmrem.dispose();

  return rt.texture;
}

export function resizeRenderer(
  renderer: THREE.WebGLRenderer,
  camera: THREE.PerspectiveCamera,
  container: HTMLElement
) {
  const width = Math.max(1, container.clientWidth);
  const height = Math.max(1, container.clientHeight);
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(width, height, false);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
}

export function runViewTransition(updateDom: () => void) {
  const doc = document as Document & {
    startViewTransition?: (cb: () => void) => { finished: Promise<void> };
  };
  const reduced =
    window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
    document.documentElement.dataset.motion === "reduced";

  if (!doc.startViewTransition || reduced) {
    updateDom();
    return;
  }

  const vt = doc.startViewTransition(() => {
    updateDom();
  });
  vt.finished.catch(() => {
    // Ignore aborted transitions cleanly
  });
}
