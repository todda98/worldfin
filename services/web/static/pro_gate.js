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
    seasonality: {
      title: "Intra-Year Seasonality & Analogs",
      titleIt: "Stagionalità Intra-Annuale & Analoghi",
      desc: "Compare current YTD path against 5Y / 10Y / 20Y / 25Y historical averages, monthly return matrices, and best-correlated analog years.",
      descIt: "Confronta il percorso YTD con le medie storiche a 5/10/20/25 anni, la matrice dei rendimenti mensili e gli anni analoghi più correlati.",
      items: [
        "5Y / 10Y / 20Y / Since 2000 seasonal curves",
        "Best-correlation historical analog projection",
        "Monthly win-rate heatmap & insight summary",
      ],
    },
    pattern: {
      title: "Historical Pattern & Fractal Analogs",
      titleIt: "Analisi Pattern & Analoghi Storici",
      desc: "Shape-matching engine that scans historical price windows for top-correlated analogs and projects forward return distributions.",
      descIt: "Motore di shape-matching che cerca nella storia i pattern più correlati e proietta la distribuzione dei rendimenti attesi.",
      items: [
        "Cosine-similarity historical window matching",
        "Forward 21d / 30d bull/bear outcome statistics",
        "Expected return & upside probability bands",
      ],
    },
    fundamentals: {
      title: "Fair Value & Quality Forensics",
      titleIt: "Fair Value & Solidità di Bilancio",
      desc: "Dynamic SEC EDGAR valuation (DCF, Peter Lynch, EVA, EV/Sales) with Altman Z, Piotroski F (0-9), and Beneish M forensic scores.",
      descIt: "Valutazione dinamica SEC EDGAR (DCF, Peter Lynch, EVA, EV/Sales) con punteggi di solidità Altman Z, Piotroski F (0-9) e Beneish M.",
      items: [
        "4-model composite Fair Value (zero hardcoded benchmarks)",
        "Altman Z-Score, Piotroski F-Score & Beneish M-Score",
        "Transparent skipped-method diagnostics when filings lack CapEx",
      ],
    },
    financials: {
      title: "Fundamentals & Financial Statements",
      titleIt: "Fondamentali & Bilanci SEC EDGAR",
      desc: "Full SEC EDGAR income statements, balance sheets, cash flows, ratios, and dynamic Fair Value / solidity forensics.",
      descIt: "Conto economico, stato patrimoniale, flussi di cassa, ratios e valutazione Fair Value / solidità da bilanci ufficiali SEC EDGAR.",
      items: [
        "Multi-year TTM & annual SEC EDGAR statements",
        "Dynamic DCF, Peter Lynch, EVA & EV/Sales valuation",
        "Altman Z, Piotroski F & Beneish M forensic scores",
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
      '    <a id="wf-pro-signin-link" href="/auth?tab=login" class="btn secondary" style="display:none;font-size:12.5px;text-decoration:none;"></a>' +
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
    var freeBeta = !!(window.__wfCapabilities && window.__wfCapabilities.unlock_required);
    var bd = ensureModal();
    var pill = bd.querySelector(".wf-pro-pill");
    if (pill) pill.textContent = freeBeta ? (it ? "✨ PRO GRATIS IN BETA" : "✨ FREE PRO BETA") : "🔒 WORLDFIN PRO";
    bd.querySelector("#wf-pro-title").textContent = it ? info.titleIt : info.title;
    var extra = freeBeta
      ? (it ? " Tutte le funzioni Pro sono gratuite in beta: crea un account gratuito per sbloccarle subito." : " All Pro features are currently FREE during Beta — create a free account to unlock instantly.")
      : "";
    bd.querySelector("#wf-pro-desc").textContent = (it ? info.descIt : info.desc) + extra;
    var ul = bd.querySelector("#wf-pro-list");
    ul.innerHTML = "";
    info.items.forEach(function (txt) {
      var li = document.createElement("li");
      li.textContent = txt;
      ul.appendChild(li);
    });
    bd.querySelector("#wf-pro-back-btn").textContent = it ? "← Torna al Terminale Base" : "← Back to Core Terminal";
    var signInLink = bd.querySelector("#wf-pro-signin-link");
    var cta = bd.querySelector("#wf-pro-license-link");
    if (freeBeta) {
      if (signInLink) {
        signInLink.style.display = "inline-flex";
        signInLink.textContent = it ? "Accedi" : "Sign In";
      }
      cta.href = "/auth?tab=register";
      cta.removeAttribute("target");
      cta.removeAttribute("rel");
      cta.textContent = it ? "Registrati Gratis e Sblocca Pro →" : "Create Free Account to Unlock →";
    } else {
      if (signInLink) signInLink.style.display = "none";
      cta.href = LICENSE_URL;
      cta.setAttribute("target", "_blank");
      cta.setAttribute("rel", "noopener");
      cta.textContent = it ? "Vedi Licenza Commerciale" : "View Commercial License";
    }
    bd.style.display = "flex";
    bd.classList.add("open");
  }

  function applyCoreOnlyLocks() {
    Object.keys(PRO_INFO).forEach(function (viewKey) {
      var sel = '[data-page="' + viewKey + '"], [data-view="' + viewKey + '"], .inst-tab[data-tab="' + viewKey + '"]';
      document.querySelectorAll(sel).forEach(function (el) {
        if (el.dataset.wfProLocked === "1") return;
        el.dataset.wfProLocked = "1";
        el.classList.add("wf-pro-locked-nav");
        el.querySelectorAll(".count, .badge:not(.wf-pro-badge)").forEach(function (oldB) {
          oldB.style.display = "none";
        });
        var badge = document.createElement("span");
        badge.className = "badge wf-pro-badge";
        var freeBeta = !!(window.__wfCapabilities && window.__wfCapabilities.unlock_required);
        badge.textContent = freeBeta ? "PRO · Free" : "🔒 PRO";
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

  function showBetaBanner() {
    if (document.getElementById("wf-beta-banner")) return;
    try {
      if (sessionStorage.getItem("wf_beta_banner_closed") === "1") return;
    } catch (e) {}
    var it = isIt();
    var bar = document.createElement("div");
    bar.id = "wf-beta-banner";
    bar.style.cssText =
      "display:flex;align-items:center;justify-content:center;gap:10px;flex-wrap:wrap;" +
      "padding:8px 14px;margin:0 0 12px 0;border-radius:12px;" +
      "background:linear-gradient(135deg,rgba(56,189,248,0.14),rgba(129,140,248,0.12));" +
      "border:1px solid rgba(56,189,248,0.34);font-size:12.5px;color:var(--text,#f8fafc);";
    bar.innerHTML =
      '<span>✨ <b>' + (it ? "Pro gratis in Beta:" : "Free Pro Beta:") + "</b> " +
      (it
        ? "crea un account gratuito per sbloccare Fair Value, Stagionalità, Pattern, Congresso USA e AI Council."
        : "create a free account to unlock Fair Value, Seasonality, Pattern, US Congress &amp; AI Council.") +
      "</span>" +
      '<a href="/auth?tab=register" class="btn sm primary" style="text-decoration:none;font-size:11.5px;padding:4px 11px;">' +
      (it ? "Registrati gratis →" : "Sign up free →") + "</a>" +
      '<button type="button" id="wf-beta-banner-x" aria-label="Close" style="background:none;border:none;color:var(--text-3,#94a3b8);cursor:pointer;font-size:14px;padding:2px 6px;">✕</button>';
    var host = document.querySelector(".content") || document.body;
    host.insertBefore(bar, host.firstChild);
    bar.querySelector("#wf-beta-banner-x").addEventListener("click", function () {
      bar.remove();
      try {
        sessionStorage.setItem("wf_beta_banner_closed", "1");
      } catch (e) {}
    });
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
        if (caps && caps.unlock_required === true) {
          showBetaBanner();
        }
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
