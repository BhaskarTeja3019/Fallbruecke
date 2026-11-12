// Small progressive enhancements. Every page works without JavaScript.
(function () {
  "use strict";

  function onReady(fn) {
    if (document.readyState !== "loading") fn(); else document.addEventListener("DOMContentLoaded", fn);
  }

  // Theme toggle
  document.addEventListener("click", function (e) {
    var t = e.target.closest("[data-theme-toggle]");
    if (!t) return;
    var dark = document.documentElement.classList.toggle("dark");
    try { localStorage.setItem("aia-theme", dark ? "dark" : "light"); } catch (err) { /* ignore */ }
  });

  // Mobile sidebar
  document.addEventListener("click", function (e) {
    var t = e.target.closest("[data-sidebar-toggle]");
    if (!t) return;
    var s = document.getElementById("sidebar");
    if (!s) return;
    var open = s.classList.toggle("hidden") === false;
    s.classList.toggle("is-open", open);
    t.setAttribute("aria-expanded", open ? "true" : "false");
  });

  // Busy state for slow forms (AI analysis, uploads)
  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (!form.matches("[data-busy]")) return;
    form.classList.add("is-busy");
    var buttons = form.querySelectorAll("button[type=submit]");
    window.setTimeout(function () { buttons.forEach(function (b) { b.disabled = true; }); }, 0);
  });

  // Fingerprint files in the browser before upload; the server compares it with its own.
  async function sha256Hex(file) {
    var buf = await file.arrayBuffer();
    var digest = await crypto.subtle.digest("SHA-256", buf);
    return Array.from(new Uint8Array(digest)).map(function (b) { return b.toString(16).padStart(2, "0"); }).join("");
  }
  document.addEventListener("change", async function (e) {
    var input = e.target;
    if (!input.matches("input[type=file][data-hash-file]")) return;
    var form = input.form;
    var target = form && form.querySelector("[data-sha-target]");
    var display = form && form.querySelector("[data-sha-display]");
    if (!target) return;
    target.value = "";
    if (!input.files.length || !window.crypto || !crypto.subtle) return;
    try {
      var hex = await sha256Hex(input.files[0]);
      target.value = hex;
      if (display) { display.textContent = "Fingerprint (SHA-256): " + hex.slice(0, 16) + "…"; display.classList.remove("hidden"); }
    } catch (err) { /* the server still fingerprints the file */ }
  });

  // Keep message threads scrolled to the newest message
  function scrollThreads() {
    document.querySelectorAll("[data-thread]").forEach(function (el) { el.scrollTop = el.scrollHeight; });
  }
  onReady(scrollThreads);
  document.addEventListener("htmx:afterSwap", function (e) {
    scrollThreads();
    if (e.target && e.target.matches && e.target.matches("[data-thread]")) {
      var form = document.querySelector("form[data-reset-after]");
      if (form && e.detail.requestConfig && e.detail.requestConfig.verb === "post") form.reset();
    }
  });
})();

// Toasts disappear after a few seconds
(function () {
  function hide() {
    document.querySelectorAll("[data-toast]").forEach(function (el) {
      window.setTimeout(function () {
        el.classList.add("is-leaving");
        el.addEventListener("animationend", function () { el.remove(); }, { once: true });
      }, 6000);
    });
  }
  if (document.readyState !== "loading") hide(); else document.addEventListener("DOMContentLoaded", hide);
})();

// Copy a draft into an editable box (lawyer brief -> message)
document.addEventListener("click", function (e) {
  var b = e.target.closest("[data-fill-from]");
  if (!b) return;
  var from = document.querySelector(b.getAttribute("data-fill-from"));
  var into = document.querySelector(b.getAttribute("data-fill-into"));
  if (from && into) { into.value = from.value; into.focus(); into.scrollIntoView({ block: "center", behavior: "smooth" }); }
});
