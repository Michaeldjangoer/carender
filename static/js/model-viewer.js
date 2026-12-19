(function () {
  "use strict";

  var panels = document.querySelectorAll("[data-model-viewer]");
  if (!panels.length) return;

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

  Array.prototype.forEach.call(panels, function (panel) {
    var toggle = panel.querySelector("[data-model-viewer-toggle]");
    var toggleLabel = panel.querySelector("[data-model-viewer-toggle-label]");
    var stage = panel.querySelector("[data-model-viewer-stage]");
    var status = panel.querySelector("[data-model-viewer-status]");
    var hint = panel.querySelector("[data-model-viewer-hint]");
    var controls = panel.querySelector("[data-model-viewer-controls]");
    var canvas = panel.querySelector("[data-model-viewer-canvas]");
    if (!toggle || !stage || !canvas) return;

    var runtime = null;
    var loading = false;
    var open = false;

    function showStatus(message, isError) {
      if (!status) return;
      status.textContent = message;
      status.classList.add("is-visible");
      status.classList.toggle("is-error", Boolean(isError));
    }

    function setToggleState(isOpen) {
      open = isOpen;
      toggle.setAttribute("aria-expanded", isOpen ? "true" : "false");
      if (toggleLabel) {
        toggleLabel.textContent = isOpen ? "Hide 3D viewer" : "View in 3D";
      }
    }

    function bindControls() {
      var zoomIn = panel.querySelector("[data-model-viewer-zoom-in]");
      var zoomOut = panel.querySelector("[data-model-viewer-zoom-out]");
      var reset = panel.querySelector("[data-model-viewer-reset]");
      if (zoomIn) {
        zoomIn.addEventListener("click", function () {
          if (runtime) runtime.zoomBy(0.84);
        });
      }
      if (zoomOut) {
        zoomOut.addEventListener("click", function () {
          if (runtime) runtime.zoomBy(1.19);
        });
      }
      if (reset) {
        reset.addEventListener("click", function () {
          if (runtime) runtime.reset();
        });
      }
    }

    async function loadRuntime() {
      if (loading) return;
      loading = true;
      showStatus("Loading 3D viewer\u2026", false);

      if (!supportsWebGL()) {
        loading = false;
        showStatus(
          "3D preview isn't supported in this browser. You can still download the file.",
          true
        );
        return;
      }

      try {
        var module = await import("./model-viewer-runtime.js");
        runtime = await module.createModelViewer({
          canvas: canvas,
          url: panel.getAttribute("data-model-url"),
          name: panel.getAttribute("data-model-name") || "3D model",
        });
        if (controls) controls.hidden = false;
        if (hint) hint.hidden = true;
        bindControls();
        runtime.start();
        showStatus("Drag to rotate \u00b7 scroll or +/- to zoom", false);

        if ("IntersectionObserver" in window) {
          var observer = new IntersectionObserver(
            function (entries) {
              if (!runtime || !open) return;
              entries.forEach(function (entry) {
                if (entry.isIntersecting && !document.hidden) {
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
      } catch (error) {
        runtime = null;
        if (controls) controls.hidden = true;
        showStatus(
          "Couldn't load the 3D preview. You can still download the file.",
          true
        );
      } finally {
        loading = false;
      }
    }

    function openViewer() {
      stage.hidden = false;
      setToggleState(true);
      if (runtime) {
        runtime.resume();
        return;
      }
      loadRuntime();
    }

    function closeViewer() {
      if (runtime) runtime.pause();
      stage.hidden = true;
      setToggleState(false);
    }

    toggle.addEventListener("click", function () {
      if (open) {
        closeViewer();
      } else {
        openViewer();
      }
    });

    document.addEventListener("visibilitychange", function () {
      if (!runtime || !open) return;
      if (document.hidden) {
        runtime.pause();
      } else {
        runtime.resume();
      }
    });
  });
})();
