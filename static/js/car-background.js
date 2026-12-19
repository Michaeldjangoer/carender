(function () {
  "use strict";

  var hero = document.querySelector("[data-car-bg]");
  if (!hero) return;

  var toggle = hero.querySelector("[data-car-bg-toggle]");
  var canvas = hero.querySelector("[data-car-bg-canvas]");
  var label = hero.querySelector("[data-car-bg-label]");
  var status = hero.querySelector("[data-car-bg-status]");
  if (!toggle || !canvas) return;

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

  // The button stays hidden unless WebGL and the script are available, so
  // there is never a dead control on weak or older browsers.
  if (!supportsWebGL()) return;
  toggle.hidden = false;

  var reducedMotion = false;
  try {
    reducedMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)"
    ).matches;
  } catch (error) {
    reducedMotion = false;
  }

  var runtime = null;
  var modulePromise = null;
  var loading = false;
  var active = false;
  var visibilityBound = false;

  function setStatus(message) {
    if (status) status.textContent = message || "";
  }

  function loadRuntime() {
    if (!modulePromise) {
      modulePromise = import("./car-background-runtime.js")
        .then(function (module) {
          runtime = module.createCarBackground({
            canvas: canvas,
            autoRotate: !reducedMotion,
          });
          return runtime;
        })
        .catch(function (error) {
          modulePromise = null;
          runtime = null;
          throw error;
        });
    }
    return modulePromise;
  }

  function bindVisibility() {
    if (visibilityBound) return;
    visibilityBound = true;

    if ("IntersectionObserver" in window) {
      var observer = new IntersectionObserver(
        function (entries) {
          if (!runtime) return;
          entries.forEach(function (entry) {
            if (entry.isIntersecting && active && !document.hidden) {
              runtime.resume();
            } else {
              runtime.pause();
            }
          });
        },
        { threshold: 0.05 }
      );
      observer.observe(canvas);
    }

    document.addEventListener("visibilitychange", function () {
      if (!runtime || !active) return;
      if (document.hidden) {
        runtime.pause();
      } else {
        runtime.resume();
      }
    });
  }

  toggle.addEventListener("click", async function () {
    if (loading) return;

    if (active) {
      active = false;
      if (runtime) runtime.pause();
      canvas.hidden = true;
      hero.classList.remove("has-car-bg");
      toggle.setAttribute("aria-pressed", "false");
      if (label) label.textContent = "3D car background";
      setStatus("3D car background off.");
      return;
    }

    loading = true;
    toggle.disabled = true;
    if (label) label.textContent = "Loading 3D car\u2026";
    setStatus("Loading 3D car background.");

    try {
      var car = await loadRuntime();
      active = true;
      canvas.hidden = false;
      hero.classList.add("has-car-bg");
      toggle.setAttribute("aria-pressed", "true");
      toggle.disabled = false;
      if (label) label.textContent = "Hide 3D car";
      bindVisibility();
      car.start();
      setStatus("3D car background on.");
    } catch (error) {
      active = false;
      runtime = null;
      modulePromise = null;
      toggle.disabled = false;
      toggle.setAttribute("aria-pressed", "false");
      if (label) label.textContent = "3D car background";
      toggle.title = "Couldn't load the 3D background";
      canvas.hidden = true;
      hero.classList.remove("has-car-bg");
      setStatus(
        "Couldn't load the 3D background. The classic gallery still works."
      );
    } finally {
      loading = false;
    }
  });
})();
