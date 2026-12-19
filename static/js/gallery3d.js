(function () {
  "use strict";

  var shell = document.querySelector("[data-gallery-3d]");
  if (!shell) return;

  var cards = Array.prototype.slice.call(
    shell.querySelectorAll("[data-gallery3d-card]")
  );
  if (!cards.length) return;

  var stage = shell.querySelector("[data-gallery3d-stage]");
  var fallback = shell.querySelector("[data-gallery3d-fallback]");
  var canvas = shell.querySelector("[data-gallery3d-canvas]");
  var status = shell.querySelector("[data-gallery3d-status]");
  var tryButton = shell.querySelector("[data-gallery3d-try]");
  var motionToggle = shell.querySelector("[data-gallery3d-motion]");
  var simpleToggle = shell.querySelector("[data-gallery3d-simple]");
  if (!stage || !canvas) return;

  var mode =
    shell.getAttribute("data-mode") === "spherical"
      ? "spherical"
      : "cylindrical";
  var items = cards.slice(0, 24).map(function (card) {
    return {
      href: card.getAttribute("href"),
      imageUrl: card.getAttribute("data-image-url"),
      title: card.getAttribute("data-title") || "",
      author: card.getAttribute("data-author") || "",
    };
  });

  var runtime = null;
  var loading = false;
  var stageActive = false;
  var controlsBound = false;
  var reducedMotion = false;
  try {
    reducedMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)"
    ).matches;
  } catch (error) {
    reducedMotion = false;
  }

  function supportsWebGL() {
    try {
      var testCanvas = document.createElement("canvas");
      return !!(
        window.WebGLRenderingContext &&
        (testCanvas.getContext("webgl2") || testCanvas.getContext("webgl"))
      );
    } catch (error) {
      return false;
    }
  }

  function connectionIsSlow() {
    var connection =
      navigator.connection ||
      navigator.mozConnection ||
      navigator.webkitConnection;
    if (!connection) return false;
    if (connection.saveData) return true;
    return /(^|-)(slow-2g|2g)$/.test(connection.effectiveType || "");
  }

  var lowMemory =
    typeof navigator.deviceMemory === "number" && navigator.deviceMemory <= 2;
  var lowCores =
    typeof navigator.hardwareConcurrency === "number" &&
    navigator.hardwareConcurrency <= 2;
  var weakDevice =
    reducedMotion || connectionIsSlow() || lowMemory || lowCores;

  function setStatus(message, isError) {
    if (!status) return;
    status.hidden = !message;
    status.textContent = message || "";
    status.classList.toggle("is-error", Boolean(isError));
  }

  function showTry(label) {
    if (!tryButton) return;
    tryButton.textContent = label;
    tryButton.hidden = false;
  }

  function showStage() {
    if (!runtime) return;
    stageActive = true;
    stage.hidden = false;
    if (fallback) fallback.hidden = true;
    shell.classList.add("is-enhanced");
    shell.classList.remove("is-simple");
    if (motionToggle) {
      motionToggle.hidden = false;
      motionToggle.textContent = runtime.isRotating()
        ? "Pause rotation"
        : "Resume rotation";
    }
    if (simpleToggle) simpleToggle.hidden = false;
    if (tryButton) tryButton.hidden = true;
    runtime.resume();
    setStatus("", false);
  }

  function showFallback() {
    if (runtime) runtime.pause();
    stageActive = false;
    stage.hidden = true;
    if (fallback) fallback.hidden = false;
    shell.classList.remove("is-enhanced");
    shell.classList.add("is-simple");
    if (motionToggle) motionToggle.hidden = true;
    if (simpleToggle) simpleToggle.hidden = true;
    setStatus("Showing classic cards. 3D gallery is paused.", false);
    showTry("Resume 3D gallery");
  }

  function setupControls() {
    if (controlsBound) return;
    controlsBound = true;

    if (motionToggle) {
      motionToggle.addEventListener("click", function () {
        if (!runtime) return;
        var next = !runtime.isRotating();
        runtime.setRotating(next);
        motionToggle.textContent = next ? "Pause rotation" : "Resume rotation";
      });
    }
    if (simpleToggle) {
      simpleToggle.addEventListener("click", showFallback);
    }

    if ("IntersectionObserver" in window) {
      var observer = new IntersectionObserver(
        function (entries) {
          if (!runtime) return;
          entries.forEach(function (entry) {
            if (entry.isIntersecting && stageActive && !document.hidden) {
              runtime.resume();
            } else {
              runtime.pause();
            }
          });
        },
        { threshold: 0.05 }
      );
      observer.observe(stage);
    }

    document.addEventListener("visibilitychange", function () {
      if (!runtime || !stageActive) return;
      if (document.hidden) {
        runtime.pause();
      } else {
        runtime.resume();
      }
    });
  }

  async function init3D() {
    if (loading || runtime) return;
    loading = true;
    if (tryButton) tryButton.hidden = true;
    setStatus("Loading 3D gallery\u2026", false);

    try {
      var module = await import("./gallery3d-runtime.js");
      runtime = await module.createGallery3D({
        canvas: canvas,
        mode: mode,
        items: items,
        autoRotate: !reducedMotion,
      });
      setupControls();
      showStage();
      runtime.start();
      setStatus("", false);
    } catch (error) {
      runtime = null;
      stage.hidden = true;
      if (fallback) fallback.hidden = false;
      shell.classList.remove("is-enhanced");
      shell.classList.add("is-simple");
      if (motionToggle) motionToggle.hidden = true;
      if (simpleToggle) simpleToggle.hidden = true;
      setStatus("3D gallery couldn't load \u2014 showing classic cards.", true);
      showTry("Try 3D again");
    } finally {
      loading = false;
    }
  }

  if (tryButton) {
    tryButton.addEventListener("click", function () {
      if (runtime) {
        showStage();
      } else {
        init3D();
      }
    });
  }

  if (!supportsWebGL()) {
    setStatus(
      "3D gallery isn't supported in this browser \u2014 showing classic cards.",
      true
    );
    return;
  }

  if (weakDevice) {
    setStatus(
      "3D gallery is paused on this device to keep things light \u2014 showing classic cards.",
      false
    );
    showTry("Try 3D anyway");
    return;
  }

  init3D();
})();
