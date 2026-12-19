import * as THREE from "three";

function extrudeProfile(points, depth, bevel, material) {
  var shape = new THREE.Shape();
  shape.moveTo(points[0][0], points[0][1]);
  for (var index = 1; index < points.length; index += 1) {
    shape.lineTo(points[index][0], points[index][1]);
  }
  shape.closePath();

  var geometry = new THREE.ExtrudeGeometry(shape, {
    depth: depth,
    bevelEnabled: true,
    bevelThickness: bevel,
    bevelSize: bevel,
    bevelSegments: 2,
    curveSegments: 6,
  });
  geometry.translate(0, 0, -depth / 2);
  return new THREE.Mesh(geometry, material);
}

function makeShadowTexture() {
  var canvas = document.createElement("canvas");
  canvas.width = 256;
  canvas.height = 128;
  var context = canvas.getContext("2d");
  var gradient = context.createRadialGradient(128, 64, 4, 128, 64, 120);
  gradient.addColorStop(0, "rgba(3, 5, 16, 0.7)");
  gradient.addColorStop(0.55, "rgba(3, 5, 16, 0.28)");
  gradient.addColorStop(1, "rgba(3, 5, 16, 0)");
  context.fillStyle = gradient;
  context.fillRect(0, 0, 256, 128);
  var texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

function buildCar() {
  var car = new THREE.Group();

  var paint = new THREE.MeshStandardMaterial({
    color: 0x5b6cff,
    metalness: 0.65,
    roughness: 0.3,
  });
  var glass = new THREE.MeshStandardMaterial({
    color: 0x0b1233,
    metalness: 0.5,
    roughness: 0.16,
    transparent: true,
    opacity: 0.92,
  });
  var tire = new THREE.MeshStandardMaterial({
    color: 0x05060f,
    roughness: 0.88,
    metalness: 0.1,
  });
  var rim = new THREE.MeshStandardMaterial({
    color: 0xcfd8ff,
    metalness: 0.85,
    roughness: 0.25,
  });
  var headlight = new THREE.MeshStandardMaterial({
    color: 0xf6f8ff,
    emissive: 0x9fb4ff,
    emissiveIntensity: 1.8,
    roughness: 0.25,
  });
  var taillight = new THREE.MeshStandardMaterial({
    color: 0xff4d68,
    emissive: 0xff2244,
    emissiveIntensity: 1.5,
    roughness: 0.3,
  });
  var trim = new THREE.MeshStandardMaterial({
    color: 0x10152e,
    metalness: 0.4,
    roughness: 0.5,
  });

  // Lower body profile (side view extruded across the car width).
  var lowerBody = extrudeProfile(
    [
      [-2.35, 0.5],
      [-2.42, 0.72],
      [-2.22, 0.96],
      [-1.5, 1.02],
      [-0.7, 1.04],
      [0.8, 0.99],
      [1.75, 0.86],
      [2.34, 0.72],
      [2.42, 0.58],
      [2.22, 0.42],
      [-2.18, 0.42],
    ],
    1.9,
    0.05,
    paint
  );
  car.add(lowerBody);

  // Dark glass canopy.
  var canopy = extrudeProfile(
    [
      [-1.42, 0.99],
      [-0.82, 1.5],
      [0.32, 1.5],
      [1.12, 0.97],
    ],
    1.56,
    0.05,
    glass
  );
  car.add(canopy);

  // Roof rail / accent strip gives the cabin some structure.
  var roofStrip = new THREE.Mesh(
    new THREE.BoxGeometry(1.15, 0.07, 1.58),
    paint
  );
  roofStrip.position.set(-0.25, 1.51, 0);
  car.add(roofStrip);

  // Side sill shadow and front splitter.
  var sill = new THREE.Mesh(
    new THREE.BoxGeometry(3.35, 0.12, 1.96),
    trim
  );
  sill.position.set(-0.05, 0.4, 0);
  car.add(sill);

  var splitter = new THREE.Mesh(
    new THREE.BoxGeometry(0.5, 0.07, 1.8),
    trim
  );
  splitter.position.set(2.18, 0.38, 0);
  car.add(splitter);

  // Wheels — cylinder axis rotated to run across the car width (Z).
  var tireGeometry = new THREE.CylinderGeometry(0.46, 0.46, 0.32, 22);
  tireGeometry.rotateX(Math.PI / 2);
  var rimGeometry = new THREE.CylinderGeometry(0.25, 0.25, 0.335, 16);
  rimGeometry.rotateX(Math.PI / 2);
  var hubGeometry = new THREE.CylinderGeometry(0.08, 0.08, 0.35, 12);
  hubGeometry.rotateX(Math.PI / 2);
  var wheelPositions = [
    [1.5, 0.46, 0.9],
    [1.5, 0.46, -0.9],
    [-1.5, 0.46, 0.9],
    [-1.5, 0.46, -0.9],
  ];
  wheelPositions.forEach(function (position) {
    var wheel = new THREE.Group();
    wheel.add(new THREE.Mesh(tireGeometry, tire));
    wheel.add(new THREE.Mesh(rimGeometry, rim));
    wheel.add(new THREE.Mesh(hubGeometry, paint));
    wheel.position.set(position[0], position[1], position[2]);
    car.add(wheel);
  });

  // Headlights and rear light bar.
  [-0.56, 0.56].forEach(function (z) {
    var light = new THREE.Mesh(
      new THREE.BoxGeometry(0.14, 0.12, 0.34),
      headlight
    );
    light.position.set(2.33, 0.67, z);
    car.add(light);
  });
  var rearBar = new THREE.Mesh(
    new THREE.BoxGeometry(0.08, 0.11, 1.45),
    taillight
  );
  rearBar.position.set(-2.39, 0.8, 0);
  car.add(rearBar);

  // Side mirrors.
  [-1, 1].forEach(function (side) {
    var mirror = new THREE.Mesh(
      new THREE.BoxGeometry(0.24, 0.09, 0.2),
      glass
    );
    mirror.position.set(0.62, 1.04, side * 1.0);
    car.add(mirror);
  });

  return car;
}

export function createCarBackground({ canvas, autoRotate }) {
  var renderer = new THREE.WebGLRenderer({
    canvas: canvas,
    antialias: true,
    alpha: true,
    powerPreference: "low-power",
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.setClearColor(0x000000, 0);

  var scene = new THREE.Scene();
  var camera = new THREE.PerspectiveCamera(32, 1, 0.1, 100);

  scene.add(new THREE.HemisphereLight(0xc8d6ff, 0x1b1438, 1.7));
  var keyLight = new THREE.DirectionalLight(0xffffff, 2.6);
  keyLight.position.set(5, 8, 6);
  scene.add(keyLight);
  var rimLight = new THREE.DirectionalLight(0x8f7dff, 2.2);
  rimLight.position.set(-6, 2, -5);
  scene.add(rimLight);
  var tailLight = new THREE.PointLight(0xff4d68, 2.2, 12);
  tailLight.position.set(-3.2, 1.1, 1.2);
  scene.add(tailLight);

  var shadowTexture = makeShadowTexture();
  var shadow = new THREE.Mesh(
    new THREE.PlaneGeometry(6.4, 3.4),
    new THREE.MeshBasicMaterial({
      map: shadowTexture,
      transparent: true,
      depthWrite: false,
      opacity: 0.62,
    })
  );
  shadow.rotation.x = -Math.PI / 2;
  shadow.position.y = 0.01;
  scene.add(shadow);

  var car = buildCar();
  car.position.y = 0.03;
  car.rotation.y = -0.55;
  scene.add(car);

  camera.position.set(5.8, 2.6, 7.6);
  camera.lookAt(0, 0.68, 0);

  var rotating = autoRotate !== false;
  var running = false;
  var rafId = 0;
  var lastTime = 0;

  function resize() {
    var host = canvas.parentElement || canvas;
    // The hero canvas is intentionally narrower than the hero itself, so
    // prefer the canvas's CSS box to keep the WebGL aspect ratio correct.
    var width = canvas.clientWidth || host.clientWidth || 640;
    var height = canvas.clientHeight || host.clientHeight || 280;
    if (width < 1 || height < 1) return;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();

    var distanceScale = camera.aspect < 1.15 ? 1.32 : 1;
    camera.position.set(
      5.8 * distanceScale,
      2.6 * distanceScale,
      7.6 * distanceScale
    );
    camera.lookAt(0, 0.68, 0);
  }

  function animate(now) {
    if (!running) return;
    var time = typeof now === "number" ? now : performance.now();
    var delta = lastTime ? Math.min((time - lastTime) / 1000, 0.05) : 0.016;
    lastTime = time;

    if (rotating) {
      car.rotation.y += delta * 0.34;
    }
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

  var resizeObserver = null;
  if ("ResizeObserver" in window) {
    resizeObserver = new ResizeObserver(resize);
    resizeObserver.observe(canvas.parentElement || canvas);
  } else {
    window.addEventListener("resize", resize);
  }

  function dispose() {
    pause();
    if (resizeObserver) {
      resizeObserver.disconnect();
    } else {
      window.removeEventListener("resize", resize);
    }
    shadowTexture.dispose();
    scene.traverse(function (object) {
      if (object.geometry) object.geometry.dispose();
      if (object.material) {
        var materials = Array.isArray(object.material)
          ? object.material
          : [object.material];
        materials.forEach(function (material) {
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
    dispose: dispose,
  };
}
