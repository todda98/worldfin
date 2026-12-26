/* WorldFin Mobile Back Navigation & Edge Swipe-Back Gesture
 * Copyright (c) 2026 todda98 — SPDX: AGPL-3.0-only OR Commercial
 * WorldFin-Origin: github.com/todda98/worldfin | worldfin.space
 * - Closes open sidebar, command palette, or modal on Back before changing pages
 * - Navigates back through SPA routes without accidentally exiting the APK/WebView
 * - Adds native-feeling left-edge swipe-right gesture (ignores tables & horizontal tabs)
 * - Double-back-to-exit toast on the root dashboard
 */
(function () {
  "use strict";

  if (window.__wfMobileBackInit) return;
  window.__wfMobileBackInit = true;

  var EXIT_GUARD_KEY = "__wfExitGuard";
  var lastExitAttempt = 0;
  var toastEl = null;

  function showToast(msg) {
    if (!toastEl) {
      toastEl = document.createElement("div");
      toastEl.id = "wf-back-toast";
      toastEl.style.cssText =
        "position:fixed;left:50%;bottom:24px;transform:translateX(-50%) translateY(16px);" +
        "z-index:100050;padding:10px 18px;border-radius:999px;" +
        "background:rgba(15,23,42,0.94);color:#f8fafc;border:1px solid rgba(148,163,184,0.3);" +
        "font-size:12.5px;font-weight:600;box-shadow:0 12px 30px rgba(0,0,0,0.5);" +
        "opacity:0;pointer-events:none;transition:opacity .18s ease,transform .18s ease;";
      document.body.appendChild(toastEl);
    }
    toastEl.textContent = msg;
    toastEl.style.opacity = "1";
    toastEl.style.transform = "translateX(-50%) translateY(0)";
    clearTimeout(showToast._t);
    showToast._t = setTimeout(function () {
      if (!toastEl) return;
      toastEl.style.opacity = "0";
      toastEl.style.transform = "translateX(-50%) translateY(16px)";
    }, 2000);
  }

  function closeTopOverlay() {
    // 1. Mobile sidebar drawer
    var sb = document.querySelector(".sidebar.open");
    if (sb) {
      sb.classList.remove("open");
      var bd = document.querySelector(".sidebar-backdrop");
      if (bd) bd.classList.remove("open");
      return true;
    }
    // 2. Command palette
    var cmdk = document.getElementById("wf-cmdk");
    if (cmdk && (cmdk.classList.contains("open") || getComputedStyle(cmdk).display !== "none")) {
      var cb = document.getElementById("wf-cmdk-backdrop");
      if (cb) cb.click();
      else cmdk.style.display = "none";
      return true;
    }
    // 3. FIRE dossier modal
    var fm = document.querySelector(".fire-modal-backdrop.open");
    if (fm) {
      fm.classList.remove("open");
      return true;
    }
    // 4. Generic modals
    var modals = document.querySelectorAll(".modal-backdrop.open, .modal-backdrop[style*='flex']");
    for (var i = modals.length - 1; i >= 0; i--) {
      var m = modals[i];
      if (getComputedStyle(m).display !== "none") {
        m.classList.remove("open");
        m.style.display = "none";
        return true;
      }
    }
    return false;
  }

  function isOnDashboard() {
    var h = (location.hash || "").replace(/^#\/?/, "").trim().toLowerCase();
    return !h || h === "dashboard";
  }

  function isItalian() {
    return (localStorage.getItem("wf_lang") || "en").toLowerCase().indexOf("it") === 0;
  }

  function primeGuard() {
    try {
      if (!history.state || !history.state[EXIT_GUARD_KEY]) {
        history.pushState({ __wfExitGuard: true, ts: Date.now() }, "", location.href);
      }
    } catch (e) {}
  }

  window.wfGoBack = function () {
    if (closeTopOverlay()) return true;
    if (!isOnDashboard()) {
      if (window.history.length > 1) {
        window.history.back();
      } else if (typeof window.goTo === "function") {
        window.goTo("dashboard");
      }
      return true;
    }
    return false;
  };

  // Intercept hardware/browser back button safely
  window.addEventListener("popstate", function () {
    if (closeTopOverlay()) {
      primeGuard();
      return;
    }
    if (isOnDashboard()) {
      var now = Date.now();
      if (now - lastExitAttempt < 2200) {
        return; // Allow normal exit on double-back
      }
      lastExitAttempt = now;
      primeGuard();
      showToast(isItalian() ? "Premi ancora indietro per uscire" : "Press back again to exit");
    }
  });

  // Left-edge swipe-right gesture (native-style back gesture)
  var edgeIndicator = null;
  var startX = 0;
  var startY = 0;
  var tracking = false;
  var lastDx = 0;

  function ensureIndicator() {
    if (edgeIndicator) return edgeIndicator;
    edgeIndicator = document.createElement("div");
    edgeIndicator.id = "wf-edge-back-pill";
    edgeIndicator.innerHTML =
      '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M15 18l-6-6 6-6"/></svg>';
    edgeIndicator.style.cssText =
      "position:fixed;left:0;top:50%;transform:translate(-52px,-50%);" +
      "width:40px;height:40px;border-radius:999px;display:grid;place-items:center;" +
      "background:rgba(56,189,248,0.22);border:1px solid rgba(56,189,248,0.55);" +
      "color:#f8fafc;backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);" +
      "z-index:100040;pointer-events:none;opacity:0;transition:opacity .12s ease,transform .12s ease;";
    document.body.appendChild(edgeIndicator);
    return edgeIndicator;
  }

  function inHorizontalScroller(target) {
    var el = target;
    while (el && el !== document.body) {
      if (
        el.classList &&
        (el.classList.contains("inst-tabs") ||
          el.classList.contains("dash-strat-bar") ||
          el.classList.contains("dash-algo-tabs-scroll"))
      ) {
        return true;
      }
      if (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT") {
        return true;
      }
      if (el.scrollWidth > el.clientWidth + 8 && el.scrollLeft > 0) {
        return true;
      }
      el = el.parentElement;
    }
    return false;
  }

  document.addEventListener(
    "touchstart",
    function (e) {
      if (window.innerWidth > 900 || e.touches.length !== 1) return;
      var t = e.touches[0];
      if (t.clientX <= 30 && !inHorizontalScroller(e.target)) {
        startX = t.clientX;
        startY = t.clientY;
        lastDx = 0;
        tracking = true;
      } else {
        tracking = false;
      }
    },
    { passive: true }
  );

  document.addEventListener(
    "touchmove",
    function (e) {
      if (!tracking || e.touches.length !== 1) return;
      var t = e.touches[0];
      var dx = t.clientX - startX;
      var dy = Math.abs(t.clientY - startY);
      if (dy > 55 && dx < 40) {
        tracking = false;
        if (edgeIndicator) {
          edgeIndicator.style.opacity = "0";
          edgeIndicator.style.transform = "translate(-52px,-50%)";
        }
        return;
      }
      if (dx > 12) {
        lastDx = dx;
        var ind = ensureIndicator();
        var shift = Math.min(28, dx * 0.45 - 24);
        ind.style.opacity = String(Math.min(1, dx / 75));
        ind.style.transform = "translate(" + shift.toFixed(1) + "px,-50%)";
      }
    },
    { passive: true }
  );

  document.addEventListener(
    "touchend",
    function () {
      if (edgeIndicator) {
        edgeIndicator.style.opacity = "0";
        edgeIndicator.style.transform = "translate(-52px,-50%)";
      }
      if (tracking && lastDx >= 70) {
        window.wfGoBack();
      }
      tracking = false;
      lastDx = 0;
    },
    { passive: true }
  );

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", primeGuard);
  } else {
    primeGuard();
  }
})();
