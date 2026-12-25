/* Carender - small progressive-enhancement scripts (no dependencies). */
(function () {
  "use strict";

  /* ------------------------------------------------------------------
     Theme toggle: dark is the default Liquid Glass look. A small button
     in the header flips a data-theme attribute on <html> and stores the
     choice in localStorage; no server round-trip or preference table.
     ------------------------------------------------------------------ */
  var THEME_STORAGE_KEY = "carender-theme";

  function readStoredTheme() {
    try {
      var value = window.localStorage.getItem(THEME_STORAGE_KEY);
      return value === "light" || value === "dark" ? value : "dark";
    } catch (error) {
      return "dark";
    }
  }

  function applyTheme(theme) {
    var next = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);

    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", next === "light" ? "#eef2fb" : "#0a1030");

    var buttons = document.querySelectorAll("[data-theme-toggle]");
    Array.prototype.forEach.call(buttons, function (button) {
      var label = next === "light" ? "Switch to dark theme" : "Switch to light theme";
      button.setAttribute("aria-label", label);
      button.setAttribute("title", label);
      button.setAttribute("aria-pressed", next === "light" ? "true" : "false");
    });
  }

  function initThemeToggle() {
    var buttons = document.querySelectorAll("[data-theme-toggle]");
    Array.prototype.forEach.call(buttons, function (button) {
      button.addEventListener("click", function () {
        var current = document.documentElement.getAttribute("data-theme");
        var next = current === "light" ? "dark" : "light";
        applyTheme(next);
        try {
          window.localStorage.setItem(THEME_STORAGE_KEY, next);
        } catch (error) {
          /* Storage can be blocked; the toggle still works for this page. */
        }
      });
    });
    applyTheme(document.documentElement.getAttribute("data-theme") || readStoredTheme());
  }

  applyTheme(readStoredTheme());

  /* ------------------------------------------------------------------
     Image carousel on the post detail page.
     Images after the first are lazy-loaded via data-src so people on
     slow connections only download what they actually view.
     ------------------------------------------------------------------ */
  function initCarousel(root) {
    var slides = Array.prototype.slice.call(root.querySelectorAll("[data-slide]"));
    if (!slides.length) return;

    var stage = root.querySelector(".carousel-stage");
    var counter = root.querySelector("[data-carousel-counter]");
    var prevBtn = root.querySelector("[data-carousel-prev]");
    var nextBtn = root.querySelector("[data-carousel-next]");
    var dots = Array.prototype.slice.call(root.querySelectorAll("[data-carousel-dot]"));
    var current = 0;

    function loadSlide(index) {
      var img = slides[index].querySelector("img[data-src]");
      if (!img) return;
      img.src = img.getAttribute("data-src");
      img.removeAttribute("data-src");
      img.setAttribute("loading", "eager");
    }

    function show(index) {
      current = (index + slides.length) % slides.length;

      slides.forEach(function (slide, i) {
        var active = i === current;
        slide.classList.toggle("is-active", active);
        slide.setAttribute("aria-hidden", active ? "false" : "true");
      });

      dots.forEach(function (dot, i) {
        var active = i === current;
        dot.classList.toggle("is-active", active);
        if (active) dot.setAttribute("aria-current", "true");
        else dot.removeAttribute("aria-current");
      });

      if (counter) counter.textContent = current + 1 + " / " + slides.length;

      // Eagerly load what is visible plus the immediate neighbours.
      loadSlide(current);
      loadSlide((current + 1) % slides.length);
      loadSlide((current - 1 + slides.length) % slides.length);
    }

    if (prevBtn) prevBtn.addEventListener("click", function () { show(current - 1); });
    if (nextBtn) nextBtn.addEventListener("click", function () { show(current + 1); });

    dots.forEach(function (dot) {
      dot.addEventListener("click", function () {
        show(parseInt(dot.getAttribute("data-carousel-dot"), 10) || 0);
      });
    });

    if (stage) {
      stage.addEventListener("keydown", function (event) {
        if (event.key === "ArrowLeft") {
          event.preventDefault();
          show(current - 1);
        } else if (event.key === "ArrowRight") {
          event.preventDefault();
          show(current + 1);
        }
      });
    }

    show(0);
  }

  /* ------------------------------------------------------------------
     Create/edit post page: preview selected images, optimize them in
     the browser before upload, and show the chosen project file name.
     Large PNG/JPG/WebP files are resized to a sane max edge and encoded
     as WebP when that makes the file smaller. Animated GIFs are left
     untouched so they keep their animation. The server still validates
     every upload authoritatively; this only reduces upload payloads and
     gives earlier feedback on common mistakes.
     ------------------------------------------------------------------ */
  function initImagePicker(input, preview, status) {
    if (!input || !preview) return;
    var MAX_PREVIEWS = 8;
    var MAX_IMAGES = 10;
    var MAX_IMAGE_BYTES = 15 * 1024 * 1024;
    var MAX_EDGE = 2560;
    var WEBP_QUALITY = 0.86;
    var ALLOWED_EXTENSIONS = /\.(jpe?g|png|webp|gif)$/i;
    var GIF_EXTENSION = /\.gif$/i;
    var urls = [];
    var generation = 0;
    var processing = false;
    var blockingError = "";
    var submitting = false;
    var form = input.form || null;
    var submitButton = form ? form.querySelector('button[type="submit"]') : null;
    var submitButtonOriginalHtml = submitButton ? submitButton.innerHTML : "";

    function formatBytes(bytes) {
      if (bytes < 1024) return bytes + " B";
      if (bytes < 1024 * 1024) {
        return (bytes / 1024).toFixed(bytes < 10 * 1024 ? 1 : 0) + " KB";
      }
      return (bytes / (1024 * 1024)).toFixed(1) + " MB";
    }

    function setStatus(message, tone) {
      if (!status) return;
      status.textContent = message || "";
      status.hidden = !message;
      status.className = "upload-status" + (tone ? " upload-status-" + tone : "");
    }

    function clearPreviews() {
      urls.forEach(function (url) { URL.revokeObjectURL(url); });
      urls = [];
      preview.innerHTML = "";
    }

    function isAllowedImage(file) {
      return ALLOWED_EXTENSIONS.test(file.name || "");
    }

    function isGif(file) {
      return GIF_EXTENSION.test(file.name || "") || file.type === "image/gif";
    }

    function updateSubmitState() {
      if (!submitButton) return;
      submitButton.disabled = processing || submitting;
      submitButton.setAttribute("aria-busy", processing || submitting ? "true" : "false");
      if (submitting) {
        submitButton.textContent = "Uploading…";
      } else if (!processing) {
        submitButton.innerHTML = submitButtonOriginalHtml;
      }
    }

    function buildPreviews(results) {
      clearPreviews();
      var shown = 0;
      var validCount = 0;

      results.forEach(function (result) {
        if (!result.file || result.invalid) return;
        validCount += 1;
        if (shown >= MAX_PREVIEWS) return;

        var url = URL.createObjectURL(result.file);
        urls.push(url);
        var item = document.createElement("div");
        item.className = "preview-item";
        item.title = result.file.name;

        var img = document.createElement("img");
        img.src = url;
        img.alt = result.file.name;
        item.appendChild(img);

        var caption = document.createElement("span");
        caption.className = "preview-caption";
        if (result.changed) {
          caption.textContent = formatBytes(result.originalSize) + " → " + formatBytes(result.file.size);
        } else if (isGif(result.file)) {
          caption.textContent = "GIF · " + formatBytes(result.file.size);
        } else {
          caption.textContent = formatBytes(result.file.size);
        }
        item.appendChild(caption);
        preview.appendChild(item);
        shown += 1;
      });

      if (validCount > MAX_PREVIEWS) {
        var more = document.createElement("div");
        more.className = "preview-item preview-more";
        more.textContent = "+" + (validCount - MAX_PREVIEWS) + " more";
        preview.appendChild(more);
      }
    }

    function loadBitmap(file) {
      if (window.createImageBitmap) {
        return window.createImageBitmap(file).catch(function () {
          return window.createImageBitmap(file, { imageOrientation: "from-image" });
        });
      }
      return new Promise(function (resolve, reject) {
        var url = URL.createObjectURL(file);
        var img = new Image();
        img.onload = function () {
          URL.revokeObjectURL(url);
          resolve(img);
        };
        img.onerror = function () {
          URL.revokeObjectURL(url);
          reject(new Error("Could not read image"));
        };
        img.src = url;
      });
    }

    function closeBitmap(bitmap) {
      if (bitmap && typeof bitmap.close === "function") bitmap.close();
    }

    function optimizeImage(file) {
      return loadBitmap(file).then(function (bitmap) {
        var width = bitmap.width || bitmap.naturalWidth;
        var height = bitmap.height || bitmap.naturalHeight;
        if (!width || !height) {
          closeBitmap(bitmap);
          return { file: file, originalSize: file.size, failed: true };
        }

        var scale = Math.min(1, MAX_EDGE / Math.max(width, height));
        var targetWidth = Math.max(1, Math.round(width * scale));
        var targetHeight = Math.max(1, Math.round(height * scale));

        var canvas = document.createElement("canvas");
        canvas.width = targetWidth;
        canvas.height = targetHeight;
        var context = canvas.getContext("2d");
        if (!context) {
          closeBitmap(bitmap);
          return { file: file, originalSize: file.size, failed: true };
        }
        context.imageSmoothingEnabled = true;
        context.imageSmoothingQuality = "high";
        context.drawImage(bitmap, 0, 0, targetWidth, targetHeight);
        closeBitmap(bitmap);

        return new Promise(function (resolve) {
          canvas.toBlob(resolve, "image/webp", WEBP_QUALITY);
        }).then(function (blob) {
          if (!blob || blob.type !== "image/webp" || blob.size >= file.size) {
            return { file: file, originalSize: file.size, changed: false };
          }
          var outputName = (file.name || "image").replace(/\.[^.]+$/, "") + ".webp";
          try {
            var optimized = new File([blob], outputName, {
              type: "image/webp",
              lastModified: Date.now()
            });
            return {
              file: optimized,
              originalSize: file.size,
              width: targetWidth,
              height: targetHeight,
              changed: true
            };
          } catch (error) {
            return { file: file, originalSize: file.size, failed: true };
          }
        });
      }).catch(function () {
        return { file: file, originalSize: file.size, failed: true };
      });
    }

    function finishSelection(selectedFiles, results, failedNames) {
      var finalFiles = [];
      var invalidNames = [];
      var optimizedCount = 0;
      var hasChanges = false;

      results.forEach(function (result) {
        if (result.invalid) {
          invalidNames.push(result.file.name);
          hasChanges = true;
          return;
        }
        finalFiles.push(result.file);
        if (result.changed) {
          optimizedCount += 1;
          hasChanges = true;
        }
      });

      var replaced = false;
      if (typeof DataTransfer === "function") {
        try {
          var transfer = new DataTransfer();
          finalFiles.forEach(function (file) { transfer.items.add(file); });
          input.files = transfer.files;
          replaced = input.files.length === finalFiles.length;
        } catch (error) {
          replaced = false;
        }
      }

      var filesToCheck = replaced ? finalFiles : selectedFiles;
      var blocking = [];
      if (invalidNames.length) {
        blocking.push(
          "Unsupported image file" + (invalidNames.length === 1 ? "" : "s") + ": " +
          invalidNames.join(", ") + ". Use JPG, PNG, WebP or GIF."
        );
      }
      filesToCheck.forEach(function (file) {
        if (file.size > MAX_IMAGE_BYTES) {
          blocking.push(
            file.name + " is " + formatBytes(file.size) +
            ", over the 15 MB per-image limit. Choose a smaller file or resize it first."
          );
        }
      });
      blockingError = blocking.join(" ");

      var previewResults = replaced
        ? results
        : selectedFiles.map(function (file) {
            return { file: file, invalid: !isAllowedImage(file) };
          });
      buildPreviews(previewResults);

      if (blockingError) {
        setStatus(blockingError, "error");
        return;
      }
      if (!filesToCheck.length) {
        setStatus("");
        return;
      }

      var totalBytes = filesToCheck.reduce(function (sum, file) {
        return sum + file.size;
      }, 0);
      var appliedOptimizations = replaced ? optimizedCount : 0;
      var message = "Ready to upload " + filesToCheck.length + " image" +
        (filesToCheck.length === 1 ? "" : "s") + " (" + formatBytes(totalBytes) + " total";
      if (appliedOptimizations) message += ", " + appliedOptimizations + " optimized";
      message += ").";
      if (!replaced && optimizedCount) {
        message += " This browser could not swap in the optimized copies, so the original files will be uploaded.";
      }
      if (failedNames.length) {
        message += " Could not optimize " + failedNames.join(", ") +
          "; the original will be uploaded and checked by the server.";
      }
      if (hasChanges && replaced) {
        message += " Large images are resized and converted to WebP where it reduces size.";
      }
      setStatus(message, appliedOptimizations ? "success" : "info");
    }

    input.addEventListener("change", function () {
      generation += 1;
      var token = generation;
      processing = false;
      blockingError = "";
      clearPreviews();
      var files = Array.prototype.slice.call(input.files || []);
      if (!files.length) {
        setStatus("");
        updateSubmitState();
        return;
      }

      if (files.length > MAX_IMAGES) {
        buildPreviews(files.map(function (file) { return { file: file }; }));
        blockingError = "Please choose at most " + MAX_IMAGES + " images per upload.";
        setStatus(blockingError, "error");
        updateSubmitState();
        return;
      }

      processing = true;
      setStatus("Optimizing images…", "info");
      updateSubmitState();

      var results = [];
      var failedNames = [];
      var chain = Promise.resolve();

      files.forEach(function (file) {
        chain = chain.then(function () {
          if (token !== generation) return null;
          if (!isAllowedImage(file)) {
            results.push({ file: file, invalid: true });
            return null;
          }
          if (isGif(file)) {
            results.push({ file: file, originalSize: file.size });
            return null;
          }
          return optimizeImage(file).then(function (result) {
            if (token !== generation) return;
            if (result.failed) failedNames.push(file.name);
            results.push(result);
          });
        });
      });

      chain.then(function () {
        if (token !== generation) return;
        processing = false;
        finishSelection(files, results, failedNames);
        updateSubmitState();
      }).catch(function () {
        if (token !== generation) return;
        processing = false;
        blockingError = "Could not prepare the selected images. Try choosing them again.";
        setStatus(blockingError, "error");
        updateSubmitState();
      });
    });

    if (form) {
      form.addEventListener("submit", function (event) {
        if (processing) {
          event.preventDefault();
          setStatus("Please wait while your images finish optimizing…", "info");
          return;
        }
        if (blockingError) {
          event.preventDefault();
          setStatus(blockingError, "error");
          return;
        }
        if (submitting) {
          event.preventDefault();
          return;
        }
        submitting = true;
        updateSubmitState();
      });

      window.addEventListener("pageshow", function () {
        submitting = false;
        updateSubmitState();
      });
    }

    window.addEventListener("pagehide", clearPreviews);
  }

  function initProjectFile(input, label) {
    if (!input || !label) return;
    input.addEventListener("change", function () {
      var file = input.files && input.files[0];
      label.textContent = file ? file.name : "";
    });
  }

  /* ------------------------------------------------------------------
     Profile edit page: preview a newly chosen avatar locally before
     the form is submitted.
     ------------------------------------------------------------------ */
  function initAvatarPreview(input, preview) {
    if (!input || !preview) return;
    var url = null;

    input.addEventListener("change", function () {
      var file = input.files && input.files[0];
      if (!file || !/^image\//.test(file.type || "")) return;
      if (url) URL.revokeObjectURL(url);
      url = URL.createObjectURL(file);
      var span = document.createElement("span");
      span.className = "avatar avatar-lg avatar-img";
      var img = document.createElement("img");
      img.alt = "";
      img.src = url;
      span.appendChild(img);
      preview.innerHTML = "";
      preview.appendChild(span);
    });

    window.addEventListener("pagehide", function () {
      if (url) URL.revokeObjectURL(url);
    });
  }

  /* ------------------------------------------------------------------
     Create/edit post page: show only the fields that belong to the
     selected content type. Without JS every field stays visible and
     server-side validation still applies.
     ------------------------------------------------------------------ */
  function initKindFields() {
    var select = document.getElementById("id_kind");
    if (!select) return;
    var sections = document.querySelectorAll("[data-content-for]");

    function update() {
      var kind = select.value || "render3d";
      Array.prototype.forEach.call(sections, function (section) {
        var kinds = (section.getAttribute("data-content-for") || "").split(/\s+/);
        section.hidden = kinds.indexOf(kind) === -1;
      });
    }

    select.addEventListener("change", update);
    update();
  }

  /* ------------------------------------------------------------------
     Messages quietly fade out after a while (click still dismisses by
     the next request; this just keeps the page tidy).
     ------------------------------------------------------------------ */
  function initMessages() {
    var nodes = document.querySelectorAll(".messages .message");
    Array.prototype.forEach.call(nodes, function (node) {
      window.setTimeout(function () {
        node.style.transition = "opacity 0.6s ease, transform 0.6s ease";
        node.style.opacity = "0";
        node.style.transform = "translateY(-6px)";
        window.setTimeout(function () {
          if (node.parentNode) node.parentNode.removeChild(node);
        }, 650);
      }, 6000);
    });
  }

  /* ------------------------------------------------------------------
     Scroll reveal: only elements below the fold are opted in, so
     above-the-fold content never flashes. Skipped entirely when the
     visitor prefers reduced motion.
     ------------------------------------------------------------------ */
  function initReveal() {
    if (!("IntersectionObserver" in window)) return;
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    var selector = [
      ".post-card",
      ".product-card",
      ".project-card",
      ".panel",
      ".auth-card",
      ".empty-state",
      ".gallery-tools",
      ".seller-listing",
      ".pagination"
    ].join(",");

    var nodes = Array.prototype.slice.call(document.querySelectorAll(selector));
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        var el = entry.target;
        observer.unobserve(el);
        el.classList.add("is-revealed");
        window.setTimeout(function () {
          el.classList.remove("reveal", "is-revealed");
          el.style.transitionDelay = "";
        }, 700);
      });
    }, { threshold: 0.08 });

    nodes.forEach(function (el, index) {
      if (el.getBoundingClientRect().top < window.innerHeight * 0.92) return;
      el.style.transitionDelay = (index % 6) * 45 + "ms";
      el.classList.add("reveal");
      observer.observe(el);
    });
  }

  /* ------------------------------------------------------------------
     Ambient background: gently parallax the background orbs toward the
     pointer. Desktop fine pointers only; skipped for reduced motion,
     coarse pointers and data-saver connections. Values are lerped in a
     single requestAnimationFrame loop, so there is no work at rest.
     ------------------------------------------------------------------ */
  function initAmbient() {
    var layer = document.querySelector("[data-ambient]");
    if (!layer || !window.matchMedia) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    if (!window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    var connection = navigator.connection;
    if (connection && connection.saveData) return;

    var targetX = 0;
    var targetY = 0;
    var currentX = 0;
    var currentY = 0;
    var frame = 0;

    layer.classList.add("is-reactive");

    function tick() {
      frame = 0;
      currentX += (targetX - currentX) * 0.08;
      currentY += (targetY - currentY) * 0.08;
      layer.style.setProperty("--mx", currentX.toFixed(3));
      layer.style.setProperty("--my", currentY.toFixed(3));
      if (Math.abs(targetX - currentX) > 0.002 || Math.abs(targetY - currentY) > 0.002) {
        frame = window.requestAnimationFrame(tick);
      }
    }

    function schedule() {
      if (!frame) frame = window.requestAnimationFrame(tick);
    }

    function aim(clientX, clientY) {
      targetX = Math.max(-1, Math.min(1, (clientX / window.innerWidth) * 2 - 1));
      targetY = Math.max(-1, Math.min(1, (clientY / window.innerHeight) * 2 - 1));
      schedule();
    }

    function reset() {
      targetX = 0;
      targetY = 0;
      schedule();
    }

    window.addEventListener("pointermove", function (event) {
      if (event.pointerType && event.pointerType !== "mouse" && event.pointerType !== "pen") return;
      aim(event.clientX, event.clientY);
    }, { passive: true });

    document.addEventListener("mouseleave", reset);
    window.addEventListener("blur", reset);
  }

  document.addEventListener("DOMContentLoaded", function () {
    Array.prototype.forEach.call(document.querySelectorAll("[data-carousel]"), initCarousel);
    initImagePicker(
      document.getElementById("id_images"),
      document.getElementById("image-preview"),
      document.getElementById("image-status")
    );
    initProjectFile(
      document.getElementById("id_project_file"),
      document.getElementById("project-file-name")
    );
    initAvatarPreview(
      document.getElementById("id_avatar"),
      document.getElementById("avatar-preview")
    );
    initMessages();
    initKindFields();
    initReveal();
    initAmbient();
    initThemeToggle();
  });
})();
