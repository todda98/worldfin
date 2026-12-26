/* WorldFin Open-Core Pro Gate UI
 * Copyright (c) 2026 todda98 — SPDX: AGPL-3.0-only OR Commercial
 * WorldFin-Origin: github.com/todda98/worldfin | worldfin.space
 *
 * When `GET /api/capabilities` reports `pro_available === true`:
 *   Does nothing at all (zero locks, zero banners).
 * When `pro_available === false` (Open-Source Core / WORLDFIN_DISABLE_PRO=1):
 *   Dims Pro navigation items, attaches a clean 🔒 PRO badge, and intercepts
 *   clicks to show a WorldFin Pro overview card without firing 404/501 API calls.
 */
(function () {
  "use strict";

  if (window.__wfProGateInit) return;
  window.__wfProGateInit = true;

  var LICENSE_URL = "https://github.com/todda98/worldfin/blob/main/LICENSE-COMMERCIAL.md";

  var PRO_INFO = {
    "ai-portfolio": {
      title: "AI Portfolio & 360° Outlook",
      titleIt: "Portafoglio AI & 360° Outlook",
      desc: "Autonomous multi-agent committee (Value, Macro, Momentum, Quant), paper-portfolio execution engine, live signals, and contextual news scoring.",
      descIt: "Comitato multi-agente autonomo (Value, Macro, Momentum, Quant), esecuzione paper portfolio, segnali live e scoring contestuale delle notizie.",
      items: [
        "WorldFin 360° Outlook (Macro + Geopolitics + Seasonality + News)",
        "Autonomous strategy execution & deliberation audit trail",
        "Strict grounding verification for every AI claim",
      ],
    },
    political: {
      title: "US Congress STOCK Act Live Sync",
      titleIt: "Tracker Congresso USA (STOCK Act)",
      desc: "Automated 12-hour synchronization of US House Clerk Periodic Transaction Reports with party/chamber breakdowns and net USD flows.",
      descIt: "Sincronizzazione automatica ogni 12 ore delle dichiarazioni STOCK Act del Congresso USA con flussi netti in USD e suddivisione per partito/camera.",
      items: [
        "Scheduled background House Clerk feed sync",
        "Party, chamber & ticker flow aggregation",
        "Historical filing-delay & disclosure analytics",
      ],
    },
  };

  function isIt() {
    return (localStorage.getItem("wf_lang") || "en").toLowerCase().indexOf("it") === 0;
  }

  function ensureModal() {
    var existing = document.getElementById("wf-pro-gate-backdrop");
    if (existing) return existing;
    var bd = document.createElement("div");
    bd.id = "wf-pro-gate-backdrop";
    bd.className = "modal-backdrop";
    bd.style.cssText =
      "display:none;position:fixed;inset:0;z-index:100060;align-items:center;justify-content:center;padding:18px;background:rgba(4,7,15,0.78);backdrop-filter:blur(8px);";
    bd.innerHTML =
      '<div class="wf-pro-card" role="dialog" aria-modal="true" style="max-width:520px;width:100%;background:var(--surface-2,#141c30);border:1px solid rgba(56,189,248,0.42);border-radius:18px;padding:26px 26px 22px;box-shadow:0 32px 80px rgba(0,0,0,0.75);">' +
      '  <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:10px;">' +
      '    <span class="wf-pro-pill">🔒 WORLDFIN PRO</span>' +
      '    <button type="button" id="wf-pro-close-x" class="btn sm ghost" style="padding:4px 9px;">✕</button>' +
      "  </div>" +
      '  <h2 id="wf-pro-title" style="margin:0 0 8px;font-size:21px;font-weight:800;letter-spacing:-0.02em;color:var(--text,#f8fafc);"></h2>' +
      '  <p id="wf-pro-desc" style="margin:0 0 14px;font-size:13.5px;line-height:1.55;color:var(--text-3,#94a3b8);"></p>' +
      '  <ul id="wf-pro-list" style="margin:0 0 18px;padding-left:18px;display:flex;flex-direction:column;gap:7px;font-size:13px;color:var(--text-2,#cbd5e1);"></ul>' +
      '  <div style="display:flex;gap:10px;flex-wrap:wrap;justify-content:flex-end;">' +
      '    <button type="button" id="wf-pro-back-btn" class="btn secondary" style="font-size:12.5px;"></button>' +
      '    <a id="wf-pro-license-link" href="' + LICENSE_URL + '" target="_blank" rel="noopener" class="btn primary" style="font-size:12.5px;text-decoration:none;"></a>' +
      "  </div>" +
      "</div>";
    document.body.appendChild(bd);

    function close() {
      bd.style.display = "none";
      bd.classList.remove("open");
    }
    bd.addEventListener("click", function (e) {
      if (e.target === bd) close();
    });
    bd.querySelector("#wf-pro-close-x").addEventListener("click", close);
    bd.querySelector("#wf-pro-back-btn").addEventListener("click", function () {
      close();
      if (typeof window.goTo === "function") window.goTo("dashboard");
    });
    return bd;
  }

  function showProCard(moduleKey) {
    var info = PRO_INFO[moduleKey] || PRO_INFO["ai-portfolio"];
    var it = isIt();
    var bd = ensureModal();
    bd.querySelector("#wf-pro-title").textContent = it ? info.titleIt : info.title;
    bd.querySelector("#wf-pro-desc").textContent = it ? info.descIt : info.desc;
    var ul = bd.querySelector("#wf-pro-list");
    ul.innerHTML = "";
    info.items.forEach(function (txt) {
      var li = document.createElement("li");
      li.textContent = txt;
      ul.appendChild(li);
    });
    bd.querySelector("#wf-pro-back-btn").textContent = it ? "← Torna al Terminale Base" : "← Back to Core Terminal";
    bd.querySelector("#wf-pro-license-link").textContent = it ? "Vedi Licenza Commerciale" : "View Commercial License";
    bd.style.display = "flex";
    bd.classList.add("open");
  }

  function applyCoreOnlyLocks() {
    Object.keys(PRO_INFO).forEach(function (viewKey) {
      document.querySelectorAll('[data-page="' + viewKey + '"], [data-view="' + viewKey + '"]').forEach(function (el) {
        if (el.dataset.wfProLocked === "1") return;
        el.dataset.wfProLocked = "1";
        el.classList.add("wf-pro-locked-nav");
        el.querySelectorAll(".count, .badge:not(.wf-pro-badge)").forEach(function (oldB) {
          oldB.style.display = "none";
        });
        var badge = document.createElement("span");
        badge.className = "badge wf-pro-badge";
        badge.textContent = "🔒 PRO";
        el.appendChild(badge);
        el.addEventListener(
          "click",
          function (ev) {
            ev.preventDefault();
            ev.stopImmediatePropagation();
            showProCard(viewKey);
          },
          true
        );
      });
    });

    // Also guard programmatic goTo() calls in Core-only mode
    if (typeof window.goTo === "function" && !window.goTo.__wfProWrapped) {
      var origGoTo = window.goTo;
      var wrapped = function (name, sym, dispName) {
        if (PRO_INFO[name]) {
          showProCard(name);
          return;
        }
        return origGoTo.call(this, name, sym, dispName);
      };
      wrapped.__wfProWrapped = true;
      window.goTo = wrapped;
    }
  }

  function init() {
    fetch("/api/capabilities", { cache: "no-store" })
      .then(function (r) {
        return r.ok ? r.json() : null;
      })
      .then(function (caps) {
        window.__wfCapabilities = caps || { pro_available: false, modules: {} };
        if (caps && caps.pro_available === true) {
          return; // Full Pro active: zero locks, zero banners.
        }
        applyCoreOnlyLocks();
      })
      .catch(function () {
        // Silent fail: do not disrupt UI on transient network error
      });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
