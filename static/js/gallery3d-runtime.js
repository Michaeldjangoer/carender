import * as THREE from "three";

var CARD_WIDTH = 2.5;
var IMAGE_HEIGHT = 1.72;
var CAPTION_HEIGHT = 0.4;
var GAP = 0.04;
var CARD_HEIGHT = IMAGE_HEIGHT + GAP + CAPTION_HEIGHT;

function clamp(value, min, max) {
  return Math.max(min, Math.min(max, value));
}

function truncate(text, length) {
  text = String(text || "");
  if (text.length <= length) return text;
  return text.slice(0, length - 1) + "\u2026";
}

function loadImage(url) {
  return new Promise(function (resolve, reject) {
    var image = new Image();
    var settled = false;
    var timer = window.setTimeout(function () {
      if (settled) return;
      settled = true;
      image.onload = null;
      image.onerror = null;
      reject(new Error("Gallery image timed out."));
    }, 25000);

    image.decoding = "async";
    image.onload = function () {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      resolve(image);
    };
    image.onerror = function () {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      reject(new Error("Could not load gallery image."));
    };
    image.src = url;
  });
}

function makeImageTexture(image, renderer) {
  // Downscale decoded images so slow devices keep GPU memory and uploads small.
  var maxWidth = 640;
  var sourceWidth = image.naturalWidth || image.width || 640;
  var sourceHeight = image.naturalHeight || image.height || 480;
  var scale = Math.min(1, maxWidth / sourceWidth);
  var width = Math.max(1, Math.round(sourceWidth * scale));
  var height = Math.max(1, Math.round(sourceHeight * scale));
  var canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  var context = canvas.getContext("2d");
  context.drawImage(image, 0, 0, width, height);
  var texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
  return texture;
}

function makeCaptionTexture(title, author) {
  var canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 96;
  var context = canvas.getContext("2d");
  context.fillStyle = "#0b1235";
  context.fillRect(0, 0, 512, 96);
  context.textBaseline = "middle";
  context.fillStyle = "#f3f6ff";
  context.font =
    "600 30px system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";
  context.fillText(truncate(title, 34), 18, 34, 476);
  context.fillStyle = "rgba(203, 213, 255, 0.8)";
  context.font =
    "500 22px system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";
  context.fillText(truncate(author, 42), 18, 69, 476);
  var texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

export async function createGallery3D({ canvas, mode, items, autoRotate }) {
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
  var camera = new THREE.PerspectiveCamera(50, 1, 0.1, 200);

  var imageResults = await Promise.allSettled(
    items.map(function (item) {
      return loadImage(item.imageUrl);
    })
  );

  var loaded = [];
  imageResults.forEach(function (result, index) {
    if (result.status === "fulfilled") {
      loaded.push({
        item: items[index],
        texture: makeImageTexture(result.value, renderer),
      });
    }
  });

  if (!loaded.length) {
    renderer.dispose();
    throw new Error("No gallery images could be loaded.");
  }

  var root = new THREE.Group();
  scene.add(root);
  var cardMeshes = [];

  // Fill sparse galleries by cycling the available designs around the 3D
  // shape, so a small number of posts never leaves the stage empty mid-spin.
  var minimumCards = mode === "spherical" ? 14 : 9;
  var displayItems = [];
  var targetCount = Math.max(loaded.length, minimumCards);
  for (var displayIndex = 0; displayIndex < targetCount; displayIndex += 1) {
    displayItems.push(loaded[displayIndex % loaded.length]);
  }

  function addCard(item, texture, index) {
    var card = new THREE.Group();

    var backing = new THREE.Mesh(
      new THREE.PlaneGeometry(CARD_WIDTH + 0.18, CARD_HEIGHT + 0.18),
      new THREE.MeshBasicMaterial({
        color: 0x0a1030,
        transparent: true,
        opacity: 0.92,
      })
    );
    backing.position.z = -0.012;
    card.add(backing);

    var picture = new THREE.Mesh(
      new THREE.PlaneGeometry(CARD_WIDTH, IMAGE_HEIGHT),
      new THREE.MeshBasicMaterial({ map: texture })
    );
    picture.position.y = (CAPTION_HEIGHT + GAP) / 2;
    card.add(picture);

    var caption = new THREE.Mesh(
      new THREE.PlaneGeometry(CARD_WIDTH, CAPTION_HEIGHT),
      new THREE.MeshBasicMaterial({
        map: makeCaptionTexture(item.title, item.author),
        transparent: true,
      })
    );
    caption.position.y = -(IMAGE_HEIGHT + GAP) / 2;
    card.add(caption);

    [backing, picture, caption].forEach(function (mesh) {
      mesh.userData.href = item.href;
      mesh.userData.cardIndex = index;
      cardMeshes.push(mesh);
    });

    return card;
  }

  var spinSpeed = 0.22;
  if (mode === "spherical") {
    var sphereRadius = Math.max(
      5.8,
      Math.sqrt(displayItems.length) * 1.45
    );
    displayItems.forEach(function (entry, index) {
      var y = 1 - ((index + 0.5) / displayItems.length) * 2;
      var horizontal = Math.sqrt(Math.max(0, 1 - y * y));
      var theta = index * Math.PI * (3 - Math.sqrt(5));
      var position = new THREE.Vector3(
        Math.cos(theta) * horizontal * sphereRadius,
        y * sphereRadius,
        Math.sin(theta) * horizontal * sphereRadius
      );
      var normal = position.clone().normalize();
      var card = addCard(entry.item, entry.texture, index);
      card.position.copy(position);
      card.quaternion.setFromUnitVectors(
        new THREE.Vector3(0, 0, 1),
        normal
      );
      root.add(card);
    });
    camera.position.set(0, 0.35, sphereRadius + 6.3);
    camera.lookAt(0, 0, 0);
    spinSpeed = 0.14;
  } else {
    var cylinderRadius = Math.max(
      4.1,
      (CARD_WIDTH * 1.16 * displayItems.length) / (Math.PI * 2)
    );
    displayItems.forEach(function (entry, index) {
      var angle = (index / displayItems.length) * Math.PI * 2;
      var position = new THREE.Vector3(
        Math.sin(angle) * cylinderRadius,
        0,
        -Math.cos(angle) * cylinderRadius
      );
      var inward = position.clone().multiplyScalar(-1).normalize();
      var card = addCard(entry.item, entry.texture, index);
      card.position.copy(position);
      card.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), inward);
      root.add(card);
    });
    camera.position.set(0, 0.22, 0.35);
    camera.lookAt(0, 0, -cylinderRadius * 0.8);
    spinSpeed = 0.22;
  }

  var pitchLimit = mode === "spherical" ? 0.6 : 0.35;
  var baseTilt = mode === "spherical" ? 0.06 : 0;
  var spin = 0;
  var manualYaw = 0;
  var manualPitch = 0;
  var rotating = autoRotate !== false;
  var running = false;
  var rafId = 0;
  var lastTime = 0;

  var dragging = false;
  var pointerId = null;
  var startX = 0;
  var startY = 0;
  var lastX = 0;
  var lastY = 0;
  var moved = 0;
  var downTime = 0;

  var raycaster = new THREE.Raycaster();
  var pointer = new THREE.Vector2();

  function resize() {
    var host = canvas.parentElement || canvas;
    var width = host.clientWidth || canvas.clientWidth || 640;
    var height = host.clientHeight || Math.round(width * 0.62);
    if (width < 1 || height < 1) return;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  }

  function applyRotation() {
    root.rotation.x = baseTilt + manualPitch;
    root.rotation.y = spin + manualYaw;
  }

  function animate(now) {
    if (!running) return;
    var time = typeof now === "number" ? now : performance.now();
    var delta = lastTime ? Math.min((time - lastTime) / 1000, 0.05) : 0.016;
    lastTime = time;

    if (rotating && !dragging) {
      spin += delta * spinSpeed;
    }
    applyRotation();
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

  function setRotating(value) {
    rotating = Boolean(value);
  }

  function isRotating() {
    return rotating;
  }

  function raycastHref(clientX, clientY) {
    var rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return null;
    pointer.x = ((clientX - rect.left) / rect.width) * 2 - 1;
    pointer.y = -((clientY - rect.top) / rect.height) * 2 + 1;
    root.updateMatrixWorld(true);
    camera.updateMatrixWorld(true);
    raycaster.setFromCamera(pointer, camera);
    var hits = raycaster.intersectObjects(cardMeshes, false);
    if (!hits.length) return null;
    return hits[0].object.userData.href || null;
  }

  function onPointerDown(event) {
    if (event.pointerType === "mouse" && event.button !== 0) return;
    dragging = true;
    pointerId = event.pointerId;
    startX = lastX = event.clientX;
    startY = lastY = event.clientY;
    moved = 0;
    downTime = performance.now();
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
    if (!dragging || event.pointerId !== pointerId) return;
    var dx = event.clientX - lastX;
    var dy = event.clientY - lastY;
    lastX = event.clientX;
    lastY = event.clientY;
    moved += Math.abs(dx) + Math.abs(dy);
    manualYaw += dx * 0.0065;
    manualPitch = clamp(manualPitch + dy * 0.0035, -pitchLimit, pitchLimit);
  }

  function onPointerUp(event) {
    if (!dragging || event.pointerId !== pointerId) return;
    dragging = false;
    canvas.classList.remove("is-dragging");
    if (canvas.releasePointerCapture) {
      try {
        canvas.releasePointerCapture(event.pointerId);
      } catch (error) {
        /* pointer capture is optional */
      }
    }
    var dx = event.clientX - startX;
    var dy = event.clientY - startY;
    var totalMoved = Math.max(moved, Math.abs(dx) + Math.abs(dy));
    if (
      event.type !== "pointercancel" &&
      totalMoved < 8 &&
      performance.now() - downTime < 700
    ) {
      var href = raycastHref(event.clientX, event.clientY);
      if (href) window.location.href = href;
    }
    pointerId = null;
  }

  function onKeyDown(event) {
    switch (event.key) {
      case "ArrowLeft":
        manualYaw -= 0.22;
        break;
      case "ArrowRight":
        manualYaw += 0.22;
        break;
      case "ArrowUp":
        manualPitch = clamp(manualPitch - 0.12, -pitchLimit, pitchLimit);
        break;
      case "ArrowDown":
        manualPitch = clamp(manualPitch + 0.12, -pitchLimit, pitchLimit);
        break;
      case "Home":
        manualYaw = 0;
        manualPitch = 0;
        break;
      default:
        return;
    }
    event.preventDefault();
  }

  canvas.addEventListener("pointerdown", onPointerDown);
  canvas.addEventListener("pointermove", onPointerMove);
  canvas.addEventListener("pointerup", onPointerUp);
  canvas.addEventListener("pointercancel", onPointerUp);
  canvas.addEventListener("keydown", onKeyDown);

  var resizeObserver = null;
  if ("ResizeObserver" in window) {
    resizeObserver = new ResizeObserver(resize);
    resizeObserver.observe(canvas.parentElement || canvas);
  } else {
    window.addEventListener("resize", resize);
  }

  applyRotation();

  function dispose() {
    pause();
    canvas.removeEventListener("pointerdown", onPointerDown);
    canvas.removeEventListener("pointermove", onPointerMove);
    canvas.removeEventListener("pointerup", onPointerUp);
    canvas.removeEventListener("pointercancel", onPointerUp);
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
    setRotating: setRotating,
    isRotating: isRotating,
    dispose: dispose,
  };
}
