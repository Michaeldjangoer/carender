import * as THREE from "three";
import { GLTFLoader } from "./vendor/three/loaders/GLTFLoader.js";

function clamp(value, min, max) {
  return Math.max(min, Math.min(max, value));
}

export async function createModelViewer({ canvas, url }) {
  var renderer = new THREE.WebGLRenderer({
    canvas: canvas,
    antialias: true,
    alpha: true,
    powerPreference: "low-power",
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.setClearColor(0x000000, 0);

  var scene = new THREE.Scene();
  var camera = new THREE.PerspectiveCamera(40, 1, 0.01, 2000);

  scene.add(new THREE.HemisphereLight(0xffffff, 0x28315a, 1.8));
  var keyLight = new THREE.DirectionalLight(0xffffff, 2.4);
  keyLight.position.set(4, 6, 5);
  scene.add(keyLight);
  var fillLight = new THREE.DirectionalLight(0x8fa6ff, 1.3);
  fillLight.position.set(-5, 2, -4);
  scene.add(fillLight);

  var pivot = new THREE.Group();
  scene.add(pivot);

  var gltf;
  try {
    gltf = await new GLTFLoader().loadAsync(url);
  } catch (error) {
    renderer.dispose();
    throw error;
  }

  var model = gltf.scene || (gltf.scenes && gltf.scenes[0]);
  if (!model) {
    renderer.dispose();
    throw new Error("The model has no scene.");
  }

  // Centre the model and normalise its size so any scale works in the panel.
  model.updateMatrixWorld(true);
  var box = new THREE.Box3().setFromObject(model);
  var size = box.getSize(new THREE.Vector3());
  var center = box.getCenter(new THREE.Vector3());
  var maxDimension = Math.max(size.x, size.y, size.z) || 1;
  model.position.sub(center);
  pivot.add(model);
  pivot.scale.setScalar(3.0 / maxDimension);

  var prefersReducedMotion = window.matchMedia(
    "(prefers-reduced-motion: reduce)"
  ).matches;
  var defaultDistance = 5.8;
  var targetYaw = 0.35;
  var targetPitch = 0.12;
  var yaw = targetYaw;
  var pitch = targetPitch;
  var targetDistance = defaultDistance;
  var distance = defaultDistance;
  var dragging = false;
  var lastX = 0;
  var lastY = 0;
  var running = false;
  var rafId = 0;
  var lastTime = 0;

  function resize() {
    var host = canvas.parentElement || canvas;
    var width = host.clientWidth || canvas.clientWidth || 640;
    var height = host.clientHeight || Math.round(width * 0.625);
    if (width < 1 || height < 1) return;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  }

  function animate(now) {
    if (!running) return;
    var time = typeof now === "number" ? now : performance.now();
    var delta = lastTime ? Math.min((time - lastTime) / 1000, 0.05) : 0.016;
    lastTime = time;

    if (!dragging && !prefersReducedMotion) {
      targetYaw += delta * 0.32;
    }

    var ease = 1 - Math.exp(-delta * 9);
    yaw += (targetYaw - yaw) * ease;
    pitch += (targetPitch - pitch) * ease;
    distance += (targetDistance - distance) * ease;

    pivot.rotation.x = pitch;
    pivot.rotation.y = yaw;
    camera.position.set(0, 1.05, distance);
    camera.lookAt(0, 0, 0);
    renderer.render(scene, camera);

    rafId = window.requestAnimationFrame(animate);
  }

  function start() {
    if (running) return;
    running = true;
    lastTime = 0;
    resize();
    rafId = window.requestAnimationFrame(animate);
  }

  function pause() {
    running = false;
    if (rafId) {
      window.cancelAnimationFrame(rafId);
      rafId = 0;
    }
    lastTime = 0;
  }

  function resume() {
    start();
  }

  function zoomBy(factor) {
    targetDistance = clamp(targetDistance * factor, 3.2, 12);
  }

  function reset() {
    targetYaw = 0.35;
    targetPitch = 0.12;
    targetDistance = defaultDistance;
  }

  function onPointerDown(event) {
    dragging = true;
    lastX = event.clientX;
    lastY = event.clientY;
    canvas.classList.add("is-dragging");
    if (canvas.setPointerCapture) {
      try {
        canvas.setPointerCapture(event.pointerId);
      } catch (error) {
        /* pointer capture is optional */
      }
    }
  }

  function onPointerMove(event) {
    if (!dragging) return;
    var dx = event.clientX - lastX;
    var dy = event.clientY - lastY;
    lastX = event.clientX;
    lastY = event.clientY;
    targetYaw += dx * 0.008;
    targetPitch = clamp(targetPitch + dy * 0.008, -1.2, 1.2);
  }

  function endDrag(event) {
    if (!dragging) return;
    dragging = false;
    canvas.classList.remove("is-dragging");
    if (event && canvas.releasePointerCapture) {
      try {
        canvas.releasePointerCapture(event.pointerId);
      } catch (error) {
        /* pointer capture is optional */
      }
    }
  }

  function onWheel(event) {
    event.preventDefault();
    targetDistance = clamp(
      targetDistance * (event.deltaY > 0 ? 1.1 : 0.9),
      3.2,
      12
    );
  }

  function onKeyDown(event) {
    switch (event.key) {
      case "ArrowLeft":
        targetYaw -= 0.18;
        break;
      case "ArrowRight":
        targetYaw += 0.18;
        break;
      case "ArrowUp":
        targetPitch = clamp(targetPitch - 0.12, -1.2, 1.2);
        break;
      case "ArrowDown":
        targetPitch = clamp(targetPitch + 0.12, -1.2, 1.2);
        break;
      case "+":
      case "=":
        zoomBy(0.84);
        break;
      case "-":
      case "_":
        zoomBy(1.19);
        break;
      case "Home":
        reset();
        break;
      default:
        return;
    }
    event.preventDefault();
  }

  canvas.addEventListener("pointerdown", onPointerDown);
  canvas.addEventListener("pointermove", onPointerMove);
  canvas.addEventListener("pointerup", endDrag);
  canvas.addEventListener("pointercancel", endDrag);
  canvas.addEventListener("wheel", onWheel, { passive: false });
  canvas.addEventListener("keydown", onKeyDown);

  var resizeObserver = null;
  if ("ResizeObserver" in window) {
    resizeObserver = new ResizeObserver(resize);
    resizeObserver.observe(canvas.parentElement || canvas);
  } else {
    window.addEventListener("resize", resize);
  }

  function dispose() {
    pause();
    canvas.removeEventListener("pointerdown", onPointerDown);
    canvas.removeEventListener("pointermove", onPointerMove);
    canvas.removeEventListener("pointerup", endDrag);
    canvas.removeEventListener("pointercancel", endDrag);
    canvas.removeEventListener("wheel", onWheel);
    canvas.removeEventListener("keydown", onKeyDown);
    if (resizeObserver) {
      resizeObserver.disconnect();
    } else {
      window.removeEventListener("resize", resize);
    }
    scene.traverse(function (object) {
      if (object.geometry) object.geometry.dispose();
      if (object.material) {
        var materials = Array.isArray(object.material)
          ? object.material
          : [object.material];
        materials.forEach(function (material) {
          Object.keys(material).forEach(function (key) {
            var value = material[key];
            if (value && value.isTexture) value.dispose();
          });
          material.dispose();
        });
      }
    });
    renderer.dispose();
  }

  return {
    start: start,
    pause: pause,
    resume: resume,
    zoomBy: zoomBy,
    reset: reset,
    dispose: dispose,
  };
}
