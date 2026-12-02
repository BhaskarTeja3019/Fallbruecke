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

// Voice input: talk instead of typing. The text goes into the box; the person checks it before saving.
// Server mode (default): record in the browser, turn into text on our server, recording not stored.
// Browser mode: only after the person agreed, because the browser maker receives the audio.
(function () {
  "use strict";
  var BROWSER_LANG = { de: "de-DE", en: "en-GB", tr: "tr-TR", ar: "ar-SA", uk: "uk-UA", ru: "ru-RU", pl: "pl-PL", fa: "fa-IR", es: "es-ES" };
  var Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  var canRecord = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);

  function csrf(box) {
    var i = box.querySelector("input[name=csrfmiddlewaretoken]");
    return i ? i.value : "";
  }
  function post(box, url, body) {
    return fetch(url, { method: "POST", body: body, credentials: "same-origin", headers: { "X-CSRFToken": csrf(box) } })
      .then(function (r) { return r.json().catch(function () { return { error: "Something went wrong. Please try again." }; }); });
  }
  function insert(target, text) {
    if (!text) return;
    var before = target.value.replace(/\s+$/, "");
    target.value = before ? before + (before.length > 0 && /[.!?…]$/.test(before) ? " " : ". ") + text : text;
    target.dispatchEvent(new Event("input", { bubbles: true }));
    target.focus();
    target.scrollTop = target.scrollHeight;
  }
  function fmt(s) { return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); }

  function setup(box) {
    var target = document.querySelector(box.dataset.target);
    if (!target) return;
    var server = box.dataset.server === "1" && canRecord;
    var browserOk = box.dataset.browserOk === "1" && !!Recognition;
    var browserOffer = box.dataset.browserAllowed === "1" && !!Recognition;
    if (!server && !browserOk && !browserOffer) return; // nothing works in this browser: keep it hidden
    box.hidden = false;

    var toggle = box.querySelector("[data-voice-toggle]");
    var idle = box.querySelector("[data-voice-idle]");
    var live = box.querySelector("[data-voice-live]");
    var timer = box.querySelector("[data-voice-timer]");
    var status = box.querySelector("[data-voice-status]");
    var langSel = box.querySelector("[data-voice-lang]");
    var maxSeconds = parseInt(box.dataset.max || "300", 10);
    var useBrowser = browserOk; // the person chose the faster option earlier
    var state = { on: false, recorder: null, stream: null, chunks: [], rec: null, seconds: 0, tick: null };

    try { var saved = localStorage.getItem("aia-voice-lang"); if (saved && langSel.querySelector('option[value="' + saved + '"]')) langSel.value = saved; } catch (e) { /* ignore */ }
    langSel.addEventListener("change", function () { try { localStorage.setItem("aia-voice-lang", langSel.value); } catch (e) { /* ignore */ } });

    if (!server && !browserOk) { toggle.disabled = true; }
    if (!Recognition) { var b = box.querySelector("[data-voice-browser]"); if (b) b.hidden = true; }

    function say(msg) { status.textContent = msg; }
    function ui(on) {
      state.on = on;
      idle.hidden = on; live.hidden = !on;
      toggle.setAttribute("aria-pressed", on ? "true" : "false");
      clearInterval(state.tick);
      if (on) {
        state.seconds = 0; timer.textContent = "0:00";
        state.tick = setInterval(function () {
          state.seconds += 1; timer.textContent = fmt(state.seconds);
          if (state.seconds >= maxSeconds) stop();
        }, 1000);
      }
    }

    function startServer() {
      navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
        state.stream = stream; state.chunks = [];
        var rec = new MediaRecorder(stream);
        state.recorder = rec;
        rec.ondataavailable = function (e) { if (e.data && e.data.size) state.chunks.push(e.data); };
        rec.onstop = function () {
          stream.getTracks().forEach(function (t) { t.stop(); });
          var blob = new Blob(state.chunks, { type: rec.mimeType || "audio/webm" });
          if (!blob.size) { say("Nothing was recorded. Please try again."); return; }
          toggle.disabled = true;
          say("Turning your words into text… this can take a little while.");
          var fd = new FormData();
          fd.append("audio", blob, "recording.webm");
          fd.append("language", langSel.value);
          post(box, box.dataset.transcribeUrl, fd).then(function (res) {
            toggle.disabled = false;
            if (res.error) { say(res.error); return; }
            insert(target, res.text);
            say("Added to the box. Please read it and correct anything before you save.");
          }).catch(function () { toggle.disabled = false; say("The connection failed. Please try again."); });
        };
        rec.start();
        ui(true);
        say("Listening… press Stop when you are done.");
      }).catch(function () {
        say("The microphone is blocked. Allow it in your browser's address bar, or type instead.");
      });
    }

    function startBrowser() {
      var rec = new Recognition();
      state.rec = rec;
      var code = langSel.value === "auto" ? (document.documentElement.lang || "de").slice(0, 2) : langSel.value;
      rec.lang = BROWSER_LANG[code] || code;
      rec.continuous = true;
      rec.interimResults = false;
      rec.onresult = function (e) {
        for (var i = e.resultIndex; i < e.results.length; i++) {
          if (e.results[i].isFinal) insert(target, e.results[i][0].transcript.trim());
        }
      };
      rec.onerror = function (e) {
        say(e.error === "not-allowed" ? "The microphone is blocked. Allow it in your browser's address bar." : "Speech recognition stopped. Please try again.");
      };
      rec.onend = function () { if (state.on) { ui(false); say("Stopped. Please read the text and correct anything before you save."); } };
      rec.start();
      ui(true);
      say("Listening… the text appears as you speak. Press Stop when you are done.");
    }

    function stop() {
      if (state.recorder && state.recorder.state !== "inactive") state.recorder.stop();
      if (state.rec) { try { state.rec.stop(); } catch (e) { /* ignore */ } }
      ui(false);
    }

    toggle.addEventListener("click", function () {
      if (state.on) { stop(); return; }
      if (useBrowser) startBrowser(); else if (server) startServer();
    });

    // Consent for the browser option
    var offer = box.querySelector("[data-voice-offer]");
    var consent = box.querySelector("[data-voice-consent]");
    if (offer && consent) {
      offer.addEventListener("click", function () { consent.hidden = false; offer.hidden = true; });
      box.querySelector("[data-voice-cancel]").addEventListener("click", function () { consent.hidden = true; offer.hidden = false; });
      box.querySelector("[data-voice-accept]").addEventListener("click", function () {
        var agree = box.querySelector("[data-voice-agree]");
        if (!agree.checked) { say("Please tick “I agree” first, or keep the private option."); return; }
        var fd = new FormData(); fd.append("agree", "yes");
        post(box, box.dataset.consentUrl, fd).then(function (res) {
          if (res.error) { say(res.error); return; }
          useBrowser = true; toggle.disabled = false;
          consent.hidden = true;
          say("Your browser's speech recognition is on. Press Speak to start.");
        });
      });
    }
    var withdraw = box.querySelector("[data-voice-withdraw]");
    if (withdraw) {
      withdraw.addEventListener("click", function () {
        var fd = new FormData(); fd.append("action", "withdraw");
        post(box, box.dataset.consentUrl, fd).then(function () {
          useBrowser = false;
          withdraw.parentElement.textContent = "Stopped. Your browser's speech recognition is no longer used.";
          if (!server) toggle.disabled = true;
          say(server ? "Back to the private option: your recording is turned into text on our server." : "Voice input on this server is not set up yet.");
        });
      });
    }
  }

  function init(root) { (root || document).querySelectorAll("[data-voice]").forEach(function (box) { if (!box.dataset.ready) { box.dataset.ready = "1"; setup(box); } }); }
  if (document.readyState !== "loading") init(); else document.addEventListener("DOMContentLoaded", function () { init(); });
  document.addEventListener("htmx:afterSwap", function (e) { init(e.target); });
})();

// Read aloud with the browser's own voices (nothing is sent anywhere).
(function () {
  "use strict";
  if (!("speechSynthesis" in window)) return;
  var current = null;
  function show(root) { (root || document).querySelectorAll("[data-speak]").forEach(function (b) { b.hidden = false; }); }
  function reset() { if (current) { current.setAttribute("aria-pressed", "false"); current = null; } }
  function pickVoice(lang) {
    var voices = window.speechSynthesis.getVoices();
    var short = lang.slice(0, 2).toLowerCase();
    return voices.find(function (v) { return v.lang.toLowerCase() === lang.toLowerCase(); }) ||
           voices.find(function (v) { return v.lang.toLowerCase().indexOf(short) === 0; }) || null;
  }
  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-speak]");
    if (!b) return;
    var wasMe = current === b;
    window.speechSynthesis.cancel();
    reset();
    if (wasMe) return; // second click stops
    var el = document.querySelector(b.getAttribute("data-speak"));
    if (!el) return;
    var text = (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim();
    if (!text) return;
    var u = new SpeechSynthesisUtterance(text);
    var lang = b.getAttribute("data-speak-lang") || document.documentElement.lang || "en";
    u.lang = lang;
    var v = pickVoice(lang); if (v) u.voice = v;
    u.rate = 0.95;
    u.onend = u.onerror = reset;
    current = b; b.setAttribute("aria-pressed", "true");
    window.speechSynthesis.speak(u);
  });
  if (document.readyState !== "loading") show(); else document.addEventListener("DOMContentLoaded", function () { show(); });
  document.addEventListener("htmx:afterSwap", function (e) { show(e.target); });
})();

// Gestures: small human movements (letter, highlighter, counter, envelope). Pages work without them,
// and people who ask their device for less motion get the final state straight away.
(function () {
  "use strict";
  var reduced = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var observe = "IntersectionObserver" in window;

  // Calls fn(el, indexInBatch) once per element, when it first scrolls into view.
  function whenVisible(els, fn, threshold) {
    if (!els.length) return;
    if (!observe) { els.forEach(function (el, i) { fn(el, i); }); return; }
    var io = new IntersectionObserver(function (entries) {
      var n = 0;
      entries.forEach(function (e) {
        if (!e.isIntersecting) return;
        io.unobserve(e.target);
        fn(e.target, n++);
      });
    }, { threshold: threshold });
    els.forEach(function (el) { io.observe(el); });
  }

  function fresh(root, selector) {
    return Array.prototype.filter.call((root || document).querySelectorAll(selector), function (el) {
      if (el.getAttribute("data-gx")) return false;
      el.setAttribute("data-gx", "1");
      return true;
    });
  }

  // "6 days left": the number rolls down like a real counter, then settles as plain text.
  function roll(el) {
    var text = el.textContent.trim();
    var m = /^(\d+)(\s+days?\s+left)$/.exec(text);
    var n = m ? parseInt(m[1], 10) : 0;
    if (!m || n < 1 || reduced) return;
    var from = n + Math.min(5, Math.max(3, n));
    var win = document.createElement("span"); win.className = "odo"; win.setAttribute("aria-hidden", "true");
    var col = document.createElement("span"); col.className = "odo-col";
    for (var i = from; i >= n; i--) { var d = document.createElement("span"); d.textContent = String(i); col.appendChild(d); }
    win.appendChild(col);
    var rest = document.createElement("span"); rest.setAttribute("aria-hidden", "true"); rest.textContent = m[2];
    el.setAttribute("aria-label", text);
    el.textContent = ""; el.appendChild(win); el.appendChild(rest);
    var step = col.firstChild.getBoundingClientRect().height;
    window.requestAnimationFrame(function () {
      window.requestAnimationFrame(function () { col.style.transform = "translateY(-" + ((from - n) * step) + "px)"; });
    });
    window.setTimeout(function () { el.textContent = text; el.removeAttribute("aria-label"); }, 1300);
  }

  // A progress bar fills from empty to its value.
  function grow(el) {
    if (reduced) return;
    var target = el.value;
    el.value = 0;
    window.requestAnimationFrame(function () { window.requestAnimationFrame(function () { el.value = target; }); });
  }

  // The landing page loop: five short scenes that repeat. Pauses off screen, on hover and in a hidden tab.
  // People who prefer less motion get no autoplay; they can still click through the steps.
  function loop(root) {
    var scenes = root.querySelectorAll("[data-scene]");
    var tabs = root.querySelectorAll("[data-goto]");
    var STEP_MS = 4200, now = 0, timer = null, onScreen = false;
    function show(n) {
      now = (n + scenes.length) % scenes.length;
      scenes.forEach(function (s) { s.classList.remove("is-active"); });
      tabs.forEach(function (t) { t.classList.remove("is-active"); });
      void root.offsetWidth; // so the new scene's animations start from the beginning
      scenes[now].classList.add("is-active");
      tabs.forEach(function (t, k) {
        t.classList.toggle("is-done", k < now);
        t.classList.toggle("is-active", k === now);
        t.setAttribute("aria-current", k === now ? "step" : "false");
      });
    }
    function stop() { window.clearTimeout(timer); timer = null; }
    function run() {
      stop();
      if (reduced || !onScreen || document.hidden || root.classList.contains("is-hover")) return;
      timer = window.setTimeout(function () { show(now + 1); run(); }, STEP_MS);
    }
    tabs.forEach(function (t, k) { t.addEventListener("click", function () { show(k); run(); }); });
    root.addEventListener("mouseenter", function () { root.classList.add("is-hover"); stop(); });
    root.addEventListener("mouseleave", function () { root.classList.remove("is-hover"); show(now); run(); });
    document.addEventListener("visibilitychange", function () { if (document.hidden) stop(); else { show(now); run(); } });
    if (!observe) { onScreen = true; root.classList.add("is-playing"); run(); return; }
    new IntersectionObserver(function (entries) {
      onScreen = entries[0].isIntersecting;
      root.classList.toggle("is-playing", onScreen);
      if (onScreen) show(now);
      run();
    }, { threshold: 0.3 }).observe(root);
  }

  // A two-way switch between two lists. Without this script both lists simply show.
  function tabs(root) {
    var buttons = root.querySelectorAll("[data-tab]");
    var panels = root.querySelectorAll("[data-panel]");
    function pick(name, focus) {
      buttons.forEach(function (b) {
        var on = b.getAttribute("data-tab") === name;
        b.setAttribute("aria-selected", on ? "true" : "false");
        b.tabIndex = on ? 0 : -1;
        if (on && focus) b.focus();
      });
      panels.forEach(function (p) { p.classList.toggle("is-on", p.getAttribute("data-panel") === name); });
    }
    buttons.forEach(function (b, i) {
      b.addEventListener("click", function () { pick(b.getAttribute("data-tab")); });
      b.addEventListener("keydown", function (e) {
        var step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
        if (!step) return;
        e.preventDefault();
        pick(buttons[(i + step + buttons.length) % buttons.length].getAttribute("data-tab"), true);
      });
    });
    root.classList.add("is-tabbed");
    pick(buttons[0].getAttribute("data-tab"));
  }

  // Numbers that count up once when they scroll into view. The final number is already in the markup.
  function count(el) {
    var to = parseInt(el.getAttribute("data-count"), 10);
    if (reduced || !to) return;
    var t0 = null;
    function step(t) {
      if (t0 === null) t0 = t;
      var p = Math.min((t - t0) / 1200, 1);
      el.textContent = Math.round(to * (1 - Math.pow(1 - p, 3)));
      if (p < 1) window.requestAnimationFrame(step);
    }
    el.textContent = "0";
    window.requestAnimationFrame(step);
  }

  function init(root) {
    whenVisible(fresh(root, "[data-reveal]"), function (el, i) {
      el.style.setProperty("--d", Math.min(i, 5) * 90 + "ms");
      el.classList.add("is-in");
    }, 0.2);
    whenVisible(fresh(root, ".hl"), function (el, i) {
      window.setTimeout(function () { el.classList.add("is-in"); }, reduced ? 0 : 250 + i * 350);
    }, 0.6);
    whenVisible(fresh(root, "[data-countdown]"), function (el, i) {
      window.setTimeout(function () { roll(el); }, reduced ? 0 : 500 + i * 120);
    }, 0.6);
    whenVisible(fresh(root, ".envelope"), function (el) {
      window.setTimeout(function () { el.classList.add("is-open"); }, reduced ? 0 : 600);
    }, 0.6);
    whenVisible(fresh(root, "[data-count]"), function (el) { count(el); }, 0.6);
    fresh(root, "[data-loop]").forEach(loop);
    fresh(root, "[data-tabs]").forEach(tabs);
    fresh(root, "[data-pick]").forEach(pick);
    fresh(root, "progress[data-grow]").forEach(grow);
  }

  // Lawyer choice: tick up to data-max lawyers; the rest switch off at the limit, the send button needs at least one.
  function pick(form) {
    var max = parseInt(form.getAttribute("data-max"), 10) || 1;
    var boxes = Array.prototype.slice.call(form.querySelectorAll("[data-pick-box]"));
    var counter = form.querySelector("[data-pick-count]");
    var send = form.querySelector("[data-pick-send]");
    function update() {
      var n = boxes.filter(function (b) { return b.checked; }).length;
      if (counter) counter.textContent = String(n);
      if (send) send.disabled = n === 0;
      boxes.forEach(function (b) { b.disabled = !b.checked && n >= max; });
    }
    boxes.forEach(function (b) { b.addEventListener("change", update); });
    update();
  }

  if (document.readyState !== "loading") init(); else document.addEventListener("DOMContentLoaded", function () { init(); });
  document.addEventListener("htmx:afterSwap", function (e) { init(e.target); });
})();

// Help bot: clear the box after asking, keep the newest answer in view, focus the box when the panel opens.
(function () {
  function log() { return document.getElementById("helpbot-log"); }
  document.addEventListener("htmx:afterSwap", function (e) {
    var l = log();
    if (l && e.target === l) l.scrollTop = l.scrollHeight;
  });
  document.addEventListener("htmx:afterRequest", function (e) {
    var f = e.target.closest && e.target.closest("[data-helpbot-form]");
    if (f && e.detail.successful) f.reset();
  });
  document.addEventListener("toggle", function (e) {
    if (e.target.matches && e.target.matches("[data-helpbot]") && e.target.open) {
      var q = document.getElementById("helpbot-q");
      if (q) q.focus();
    }
  }, true);
})();
