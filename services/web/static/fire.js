/* WorldFin FIRE & ETF Studio (JustETF Explorer + Multi-Scenario Simulator) */
(function () {
  "use strict";

  var state = {
    initialized: false,
    portfolios: [],
    currentPortfolioId: "fire_vwce_chill",
    allocations: [], // [{symbol, name, isin, weight_pct, ter_pct, expected_cagr_pct, expected_vol_pct, distribution, price}]
    searchQuery: "",
    searchCategory: "",
    categories: [],
    searchResults: [],
    lastSim: null,
    terMode: "auto", // auto (from ETFs) | custom (manual override)
    activeChartTab: "projection", // projection | montecarlo | backtest | decumulation | costs
    activeLookTab: "holdings", // holdings | sectors | geo
    mainChart: null,
    mcHistChart: null,
    modalGrowthChart: null,
    modalYearsChart: null,
    modalCurrentEtf: null,
  };

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtEur(v, dec) {
    if (v == null || isNaN(v)) return "--";
    var d = dec != null ? dec : 0;
    return "€" + Number(v).toLocaleString("it-IT", { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  function fmtPct(v, dec, plus) {
    if (v == null || isNaN(v)) return "--";
    var n = Number(v);
    var d = dec != null ? dec : 2;
    var prefix = plus && n > 0 ? "+" : "";
    return prefix + n.toFixed(d) + "%";
  }

  function isLightTheme() {
    return document.documentElement.getAttribute("data-theme") === "light";
  }

  function chartColors() {
    var light = isLightTheme();
    return {
      text: light ? "#334155" : "#a3aab4",
      grid: light ? "#e2e8f0" : "#1f242a",
      bg: "transparent",
      tooltipTheme: light ? "light" : "dark",
    };
  }

  function destroyChart(key) {
    if (state[key]) {
      try { state[key].destroy(); } catch (e) {}
      state[key] = null;
    }
  }

  /* ==================== INIT & PORTFOLIO MANAGEMENT ==================== */
  window.initFirePage = function () {
    if (!state.initialized) {
      state.initialized = true;
      bindEvents();
      loadSearchEtfs("", "");
      loadPortfolios(true);
    }
  };

  function bindEvents() {
    var searchInp = document.getElementById("fire-etf-search-input");
    if (searchInp) {
      var timer = null;
      searchInp.addEventListener("input", function () {
        clearTimeout(timer);
        var val = searchInp.value;
        timer = setTimeout(function () {
          loadSearchEtfs(val, state.searchCategory);
        }, 250);
      });
    }

    var simDebounce = null;
    function scheduleAutoSim() {
      clearTimeout(simDebounce);
      simDebounce = setTimeout(function () {
        if (state.allocations && state.allocations.length) {
          window.runFireSimulationUI();
        }
      }, 280);
    }

    var modeSel = document.getElementById("fire-in-return-mode");
    if (modeSel) {
      modeSel.addEventListener("change", function () {
        toggleCustomReturnInputs();
        scheduleAutoSim();
      });
    }

    ["fire-in-custom-ret", "fire-in-custom-vol"].forEach(function (id) {
      var el = document.getElementById(id);
      if (el) {
        el.addEventListener("input", function () {
          var m = document.getElementById("fire-in-return-mode");
          if (m && m.value !== "custom") m.value = "custom";
          scheduleAutoSim();
        });
      }
    });

    var terInp = document.getElementById("fire-in-ter");
    if (terInp) {
      terInp.addEventListener("input", function () {
        state.terMode = "custom";
        scheduleAutoSim();
      });
    }

    var inflModeSel = document.getElementById("fire-in-inflation-mode");
    if (inflModeSel) {
      inflModeSel.addEventListener("change", scheduleAutoSim);
    }

    var inflInp = document.getElementById("fire-in-inflation");
    if (inflInp) {
      inflInp.addEventListener("input", function () {
        var im = document.getElementById("fire-in-inflation-mode");
        if (im && im.value !== "custom") im.value = "custom";
        scheduleAutoSim();
      });
    }

    [
      "fire-in-initial", "fire-in-monthly", "fire-in-monthly-growth",
      "fire-in-horizon", "fire-in-age",
      "fire-in-broker", "fire-in-bollo", "fire-in-tax",
      "fire-in-dec-years", "fire-in-expenses", "fire-in-swr"
    ].forEach(function (id) {
      var el = document.getElementById(id);
      if (el) {
        el.addEventListener("input", function () {
          if (id === "fire-in-expenses" || id === "fire-in-swr") updateLiveFireTargetPreview();
          scheduleAutoSim();
        });
        el.addEventListener("change", function () {
          if (id === "fire-in-expenses" || id === "fire-in-swr") updateLiveFireTargetPreview();
          scheduleAutoSim();
        });
      }
    });
  }

  function toggleCustomReturnInputs() {
    var box = document.getElementById("fire-custom-return-fields");
    if (box) box.style.display = "flex";
  }

  function updateLiveFireTargetPreview() {
    var exp = parseFloat((document.getElementById("fire-in-expenses") || {}).value || "2000");
    var swr = parseFloat((document.getElementById("fire-in-swr") || {}).value || "4.0");
    var el = document.getElementById("fire-target-preview");
    if (el && exp > 0 && swr > 0) {
      var target = (exp * 12) / (swr / 100);
      el.textContent = fmtEur(target, 0);
    }
  }

  async function loadPortfolios(autoSim) {
    try {
      var res = await fetch("/api/fire/portfolios");
      var data = await res.json();
      if (!data.ok) return;
      state.portfolios = data.portfolios || [];
      renderPortfolioSelect();
      if (autoSim && state.portfolios.length) {
        selectPortfolio(state.currentPortfolioId || state.portfolios[0].id, true);
      }
    } catch (e) {
      console.error("Error loading FIRE portfolios:", e);
    }
  }

  function renderPortfolioSelect() {
    var sel = document.getElementById("fire-portfolio-select");
    if (!sel) return;
    sel.innerHTML = state.portfolios
      .map(function (p) {
        var tag = p.is_preset ? "Preset" : "Personale";
        return '<option value="' + esc(p.id) + '">' + (p.is_preset ? "📌 " : "⭐ ") + esc(p.name) + " (" + tag + ")</option>";
      })
      .join("");
    if (state.currentPortfolioId) sel.value = state.currentPortfolioId;
    var cur = state.portfolios.find(function (x) { return x.id === sel.value; });
    var delBtn = document.getElementById("fire-btn-del-port");
    if (delBtn) delBtn.style.display = cur && !cur.is_preset ? "inline-flex" : "none";
    var saveBtn = document.getElementById("fire-btn-save-port");
    if (saveBtn) saveBtn.style.display = cur && !cur.is_preset ? "inline-flex" : "none";
  }

  window.onFirePortfolioChange = function (pid) {
    selectPortfolio(pid, true);
  };

  function selectPortfolio(pid, runSimAfter) {
    var p = state.portfolios.find(function (x) { return x.id === pid; }) || state.portfolios[0];
    if (!p) return;
    state.currentPortfolioId = p.id;
    renderPortfolioSelect();

    var descEl = document.getElementById("fire-portfolio-desc");
    if (descEl) descEl.textContent = p.description || "";

    state.allocations = (p.allocations || []).map(function (a) {
      return {
        symbol: String(a.symbol || "").toUpperCase(),
        weight_pct: Number(a.weight_pct || 0),
        name: a.name || a.symbol,
        ter_pct: a.ter_pct,
      };
    });

    var cfg = p.sim_config || {};
    setVal("fire-in-initial", cfg.initial_capital != null ? cfg.initial_capital : 10000);
    setVal("fire-in-monthly", cfg.monthly_contribution != null ? cfg.monthly_contribution : 600);
    setVal("fire-in-monthly-growth", cfg.contribution_growth_pct != null ? cfg.contribution_growth_pct : 2.0);
    setVal("fire-in-horizon", cfg.horizon_years != null ? cfg.horizon_years : 25);
    setVal("fire-in-age", cfg.current_age != null ? cfg.current_age : 30);
    setVal("fire-in-inflation-mode", cfg.inflation_mode || "cpi_20y");
    setVal("fire-in-inflation", cfg.inflation_pct != null ? cfg.inflation_pct : 2.5);
    state.terMode = "auto";
    setVal("fire-in-broker", cfg.broker_fee_monthly != null ? cfg.broker_fee_monthly : 2.0);
    setVal("fire-in-bollo", cfg.annual_bollo_pct != null ? String(cfg.annual_bollo_pct) : "0.2");
    setVal("fire-in-tax", cfg.tax_rate_pct != null ? String(cfg.tax_rate_pct) : "26");
    setVal("fire-in-expenses", cfg.monthly_expenses_today != null ? cfg.monthly_expenses_today : 2000);
    setVal("fire-in-swr", cfg.swr_pct != null ? cfg.swr_pct : 4.0);
    var rm = cfg.return_mode || "historical_10y";
    if (rm === "historical") rm = "historical_10y";
    setVal("fire-in-return-mode", rm);
    if (cfg.custom_return_pct != null) setVal("fire-in-custom-ret", cfg.custom_return_pct);
    if (cfg.custom_vol_pct != null) setVal("fire-in-custom-vol", cfg.custom_vol_pct);
    toggleCustomReturnInputs();
    updateLiveFireTargetPreview();

    renderAllocationsTable();
    if (runSimAfter) {
      window.runFireSimulationUI();
    }
  }

  function setVal(id, val) {
    var el = document.getElementById(id);
    if (el) el.value = val;
  }

  function getNum(id, fallback) {
    var el = document.getElementById(id);
    if (!el || el.value === "") return fallback;
    var n = parseFloat(el.value);
    return isNaN(n) ? fallback : n;
  }

  window.saveFirePortfolioUI = async function (asNew) {
    if (!state.allocations.length) {
      alert("Aggiungi almeno un ETF al portafoglio prima di salvare.");
      return;
    }
    var cur = state.portfolios.find(function (x) { return x.id === state.currentPortfolioId; });
    var name = cur && !asNew && !cur.is_preset ? cur.name : "";
    if (!name) {
      name = prompt("Nome del portafoglio FIRE:", cur ? (cur.name + " (Custom)") : "Mio Portafoglio FIRE");
      if (!name || !name.trim()) return;
    }
    var desc = cur && !asNew && !cur.is_preset ? cur.description : "Portafoglio personalizzato FIRE & ETF";
    var payload = {
      id: (!asNew && cur && !cur.is_preset) ? cur.id : null,
      name: name.trim(),
      description: desc,
      allocations: state.allocations.map(function (a) {
        return { symbol: a.symbol, weight_pct: Number(a.weight_pct) };
      }),
      sim_config: collectSimPayload(true),
    };
    try {
      var tok = localStorage.getItem("wf_session_token");
      var hdrs = { "Content-Type": "application/json" };
      if (tok) hdrs["Authorization"] = "Bearer " + tok;
      var res = await fetch("/api/fire/portfolios", {
        method: "POST",
        headers: hdrs,
        body: JSON.stringify(payload),
      });
      var data = await res.json();
      if (!res.ok || !data.ok) {
        alert(data.detail || "Errore durante il salvataggio");
        return;
      }
      state.currentPortfolioId = data.portfolio.id;
      await loadPortfolios(false);
      selectPortfolio(data.portfolio.id, false);
    } catch (e) {
      alert("Errore rete salvataggio portafoglio: " + e.message);
    }
  };

  window.deleteFirePortfolioUI = async function () {
    var cur = state.portfolios.find(function (x) { return x.id === state.currentPortfolioId; });
    if (!cur || cur.is_preset) return;
    if (!confirm("Eliminare il portafoglio '" + cur.name + "'?")) return;
    try {
      var tok = localStorage.getItem("wf_session_token");
      var hdrs = tok ? { "Authorization": "Bearer " + tok } : {};
      var res = await fetch("/api/fire/portfolios/" + encodeURIComponent(cur.id), { method: "DELETE", headers: hdrs });
      if (res.ok) {
        state.currentPortfolioId = "fire_vwce_chill";
        await loadPortfolios(true);
      } else {
        var data = await res.json().catch(function () { return {}; });
        alert(data.detail || "Accesso con chiave richiesto per eliminare il portafoglio.");
      }
    } catch (e) {
      console.error(e);
    }
  };

  /* ==================== ETF SEARCH & JUSTETF MODAL ==================== */
  async function loadSearchEtfs(query, category) {
    state.searchQuery = query || "";
    state.searchCategory = category || "";
    var listEl = document.getElementById("fire-etf-search-list");
    if (listEl) {
      listEl.innerHTML = '<div style="padding:18px; text-align:center; color:var(--text-3); font-size:12px;">Ricerca ETF in corso...</div>';
    }
    try {
      var url = "/api/fire/etf/search?q=" + encodeURIComponent(state.searchQuery) + "&category=" + encodeURIComponent(state.searchCategory) + "&limit=30";
      var res = await fetch(url);
      var data = await res.json().catch(function () { return {}; });
      if (!res.ok || !data.ok) {
        if (listEl) {
          listEl.innerHTML = '<div style="padding:14px; color:var(--neg); font-size:12px;">Errore ricerca ETF (HTTP ' + res.status + '): ' + esc(data.detail || "ricarica o riavvia il server web.") + "</div>";
        }
        return;
      }
      state.categories = data.categories || [];
      state.searchResults = data.rows || [];
      renderCategoryChips();
      renderSearchResults();
    } catch (e) {
      if (listEl) listEl.innerHTML = '<div style="padding:14px; color:var(--neg); font-size:12px;">Errore ricerca ETF: ' + esc(e.message) + "</div>";
    }
  }

  function renderCategoryChips() {
    var box = document.getElementById("fire-cat-chips");
    if (!box) return;
    var cats = ["Tutte"].concat(state.categories);
    box.innerHTML = cats
      .map(function (c) {
        var active = (!state.searchCategory && c === "Tutte") || state.searchCategory === c;
        return '<button type="button" class="fire-chip ' + (active ? "active" : "") + '" onclick="filterFireEtfCat(\'' + esc(c === "Tutte" ? "" : c) + '\')">' + esc(c) + "</button>";
      })
      .join("");
  }

  window.filterFireEtfCat = function (cat) {
    var inp = document.getElementById("fire-etf-search-input");
    var q = inp ? inp.value : "";
    loadSearchEtfs(q, cat);
  };

  function renderSearchResults() {
    var listEl = document.getElementById("fire-etf-search-list");
    if (!listEl) return;
    if (!state.searchResults.length) {
      listEl.innerHTML = '<div style="padding:20px; text-align:center; color:var(--text-3); font-size:12px;">Nessun ETF trovato. Prova con un altro ticker, nome (es. MSCI World) o ISIN (es. IE00BK5BQT80).</div>';
      return;
    }
    listEl.innerHTML = state.searchResults
      .map(function (r) {
        var terBadge = r.ter_pct != null ? '<span class="badge accent">TER ' + Number(r.ter_pct).toFixed(2) + "%</span>" : "";
        var distBadge = r.distribution && r.distribution !== "N/D"
          ? '<span class="badge ' + (r.distribution === "Accumulazione" ? "pos" : "warn") + '">' + (r.distribution === "Accumulazione" ? "Acc" : "Dist") + "</span>"
          : "";
        var isinTxt = r.isin ? "<span>ISIN " + esc(r.isin) + "</span>" : "";
        return (
          '<div class="fire-etf-item">' +
            '<div class="fire-etf-meta">' +
              '<div class="fire-etf-top">' +
                '<span class="fire-etf-sym">' + esc(r.symbol) + "</span>" +
                terBadge +
                distBadge +
                (r.currency ? '<span class="badge neutral">' + esc(r.currency) + "</span>" : "") +
              "</div>" +
              '<div class="fire-etf-name" title="' + esc(r.name) + '">' + esc(r.name) + "</div>" +
              '<div class="fire-etf-sub">' +
                isinTxt +
                (r.category ? "<span>" + esc(r.category) + "</span>" : "") +
                (r.replication && r.replication !== "N/D" ? "<span>" + esc(r.replication) + "</span>" : "") +
              "</div>" +
            "</div>" +
            '<div class="fire-etf-actions">' +
              '<button type="button" class="btn sm secondary" onclick="openEtfDossier(\'' + esc(r.symbol) + '\')" title="Apri scheda JustETF">📊 Scheda</button>' +
              '<button type="button" class="btn sm ghost" style="border:1px solid var(--border-strong);" onclick="useOnlyEtfInPortfolio(\'' + esc(r.symbol) + '\')" title="Imposta portafoglio al 100% su questo ETF con i suoi dati storici">100%</button>' +
              '<button type="button" class="btn sm primary" onclick="addEtfToPortfolio(\'' + esc(r.symbol) + '\')" title="Aggiungi al portafoglio">+ Aggiungi</button>' +
            "</div>" +
          "</div>"
        );
      })
      .join("");
  }

  window.openEtfDossier = async function (symbol) {
    var modal = document.getElementById("fire-etf-modal");
    var body = document.getElementById("fire-modal-body");
    var titleEl = document.getElementById("fire-modal-title");
    var subEl = document.getElementById("fire-modal-sub");
    if (!modal || !body) return;
    modal.classList.add("open");
    titleEl.textContent = symbol + " — Caricamento scheda JustETF...";
    subEl.textContent = "Recupero dati live, composizione, TER e serie storica...";
    body.innerHTML = '<div style="padding:40px; text-align:center; color:var(--text-3);">Caricamento dossier ETF in corso...</div>';

    try {
      var res = await fetch("/api/fire/etf/" + encodeURIComponent(symbol));
      var d = await res.json();
      if (!res.ok || !d.ok) {
        body.innerHTML = '<div class="alert neg">Impossibile caricare la scheda di ' + esc(symbol) + "</div>";
        return;
      }
      state.modalCurrentEtf = d;
      renderEtfModalContent(d);
    } catch (e) {
      body.innerHTML = '<div class="alert neg">Errore di rete: ' + esc(e.message) + "</div>";
    }
  };

  window.closeEtfDossier = function () {
    var modal = document.getElementById("fire-etf-modal");
    if (modal) modal.classList.remove("open");
    destroyChart("modalGrowthChart");
    destroyChart("modalYearsChart");
  };

  window.addCurrentModalEtf = function () {
    if (state.modalCurrentEtf && state.modalCurrentEtf.symbol) {
      window.addEtfToPortfolio(state.modalCurrentEtf.symbol);
      window.closeEtfDossier();
    }
  };

  function renderEtfModalContent(d) {
    var id = d.identity || {};
    var cs = d.costs_structure || {};
    var q = d.quote || {};
    var pf = d.performance || {};
    var comp = d.composition || {};

    document.getElementById("fire-modal-title").textContent = id.symbol + " · " + id.name;
    document.getElementById("fire-modal-sub").textContent =
      "ISIN: " + (id.isin || "N/D") + "  |  Benchmark: " + (id.benchmark || "N/D") + "  |  Provider: " + (id.provider || "N/D");

    var body = document.getElementById("fire-modal-body");

    var holdingsHtml = (comp.top_holdings || []).length
      ? comp.top_holdings.map(function (h) {
          return (
            '<div class="fire-bar-row">' +
              '<span class="fire-bar-label" title="' + esc(h.name) + '"><b>' + esc(h.symbol) + "</b> " + esc(h.name) + "</span>" +
              '<div class="fire-bar-track"><div class="fire-bar-fill" style="width:' + Math.min(100, h.weight_pct * 4) + '%"></div></div>' +
              '<span class="fire-bar-pct">' + Number(h.weight_pct).toFixed(2) + "%</span>" +
            "</div>"
          );
        }).join("")
      : '<div style="font-size:12px; color:var(--text-3);">Dati titoli non applicabili (ETF obbligazionario, monetario o ETC materie prime).</div>';

    var sectorsHtml = (comp.sector_weights || []).length
      ? comp.sector_weights.map(function (s) {
          return (
            '<div class="fire-bar-row">' +
              '<span class="fire-bar-label">' + esc(s.sector) + "</span>" +
              '<div class="fire-bar-track"><div class="fire-bar-fill" style="background:var(--violet); width:' + Math.min(100, s.weight_pct * 2.2) + '%"></div></div>' +
              '<span class="fire-bar-pct">' + Number(s.weight_pct).toFixed(1) + "%</span>" +
            "</div>"
          );
        }).join("")
      : '<div style="font-size:12px; color:var(--text-3);">Riparto settoriale non disponibile per questa asset class.</div>';

    var geoHtml = (comp.geography_weights || []).length
      ? comp.geography_weights.map(function (g) {
          return (
            '<div class="fire-bar-row">' +
              '<span class="fire-bar-label">' + esc(g.region) + "</span>" +
              '<div class="fire-bar-track"><div class="fire-bar-fill" style="background:var(--pos); width:' + Math.min(100, g.weight_pct) + '%"></div></div>' +
              '<span class="fire-bar-pct">' + Number(g.weight_pct).toFixed(1) + "%</span>" +
            "</div>"
          );
        }).join("")
      : '<div style="font-size:12px; color:var(--text-3);">Esposizione geografica globale / indice ' + esc(id.benchmark) + ".</div>";

    var aa = comp.asset_allocation || {};

    body.innerHTML =
      (id.notes_it ? '<div class="alert info" style="padding:10px 12px;"><span>ℹ️ ' + esc(id.notes_it) + "</span></div>" : "") +
      '<div class="grid" style="gap:10px;">' +
        '<div class="c3 card pad-sm"><div class="kpi-label">Prezzo Live</div><div class="kpi-v small">' + (q.price != null ? esc(q.currency) + " " + Number(q.price).toFixed(2) : "N/D") + '</div><div class="kpi-sub">' + (q.change_1d_pct != null ? '<span class="' + (q.change_1d_pct >= 0 ? "up" : "down") + '">' + fmtPct(q.change_1d_pct, 2, true) + " 1G</span>" : esc(id.exchange)) + "</div></div>" +
        '<div class="c3 card pad-sm"><div class="kpi-label">TER (Costo Annuo)</div><div class="kpi-v small" style="color:var(--accent);">' + Number(cs.ter_pct).toFixed(2) + "%" + (cs.ter_estimated ? "*" : "") + '</div><div class="kpi-sub">' + esc(cs.distribution) + " · " + esc(cs.replication) + "</div></div>" +
        '<div class="c3 card pad-sm"><div class="kpi-label">CAGR Storico / Atteso</div><div class="kpi-v small" style="color:var(--pos);">' + fmtPct(pf.expected_cagr_pct, 2, true) + '</div><div class="kpi-sub">Volatilità: ' + fmtPct(pf.expected_vol_pct, 2) + " · Sharpe: " + (pf.sharpe_ratio != null ? pf.sharpe_ratio : "--") + "</div></div>" +
        '<div class="c3 card pad-sm"><div class="kpi-label">Max Drawdown</div><div class="kpi-v small" style="color:var(--neg);">' + fmtPct(pf.max_drawdown_pct, 2) + '</div><div class="kpi-sub">AUM: ' + (cs.aum_millions != null ? "€" + Number(cs.aum_millions).toLocaleString("it-IT") + "M" : "N/D") + " · Div: " + (cs.dividend_yield_pct != null ? cs.dividend_yield_pct + "%" : "N/D") + "</div></div>" +
      "</div>" +
      '<div class="card pad-sm" style="background:var(--surface-2);">' +
        '<div style="display:flex; justify-content:space-between; flex-wrap:wrap; gap:10px; font-size:12px;">' +
          "<span><b>1 Mese:</b> " + fmtPct(pf.ret_1m_pct, 2, true) + "</span>" +
          "<span><b>YTD:</b> " + fmtPct(pf.ret_ytd_pct, 2, true) + "</span>" +
          "<span><b>1 Anno:</b> " + fmtPct(pf.ret_1y_pct, 2, true) + "</span>" +
          "<span><b>3 Anni (CAGR):</b> " + fmtPct(pf.ret_3y_cagr_pct, 2, true) + "</span>" +
          "<span><b>5 Anni (CAGR):</b> " + fmtPct(pf.ret_5y_cagr_pct, 2, true) + "</span>" +
          "<span><b>10 Anni (CAGR):</b> " + fmtPct(pf.ret_10y_cagr_pct, 2, true) + "</span>" +
          "<span><b>Domicilio:</b> " + esc(id.domicile) + "</span>" +
        "</div>" +
      "</div>" +
      '<div class="grid" style="gap:12px;">' +
        '<div class="c7 card pad-sm"><div class="card-title" style="margin-bottom:6px;"><h3>Crescita di €10.000 (Total Return)</h3><span class="hint">' + (pf.years_history || 0) + ' anni di dati</span></div><div id="fire-modal-chart-growth" style="min-height:220px;"></div></div>' +
        '<div class="c5 card pad-sm"><div class="card-title" style="margin-bottom:6px;"><h3>Rendimenti Anno Solare</h3></div><div id="fire-modal-chart-years" style="min-height:220px;"></div></div>' +
      "</div>" +
      '<div class="fire-lt-grid">' +
        '<div class="card pad-sm"><div class="card-title" style="margin-bottom:10px;"><h3>Top 10 Posizioni</h3></div>' + holdingsHtml + "</div>" +
        '<div class="card pad-sm"><div class="card-title" style="margin-bottom:10px;"><h3>Esposizione Settoriale</h3></div>' + sectorsHtml + "</div>" +
        '<div class="card pad-sm"><div class="card-title" style="margin-bottom:10px;"><h3>Asset Class &amp; Geografia</h3></div>' +
          '<div style="display:flex; gap:8px; flex-wrap:wrap; margin-bottom:12px;">' +
            '<span class="badge accent">Azioni ' + Number(aa.equity || 0).toFixed(0) + "%</span>" +
            '<span class="badge pos">Bond ' + Number(aa.bond || 0).toFixed(0) + "%</span>" +
            '<span class="badge neutral">Cash ' + Number(aa.cash || 0).toFixed(0) + "%</span>" +
            '<span class="badge warn">Altro ' + Number(aa.other || 0).toFixed(0) + "%</span>" +
          "</div>" + geoHtml +
        "</div>" +
      "</div>";

    renderModalCharts(pf);
  }

  function renderModalCharts(pf) {
    destroyChart("modalGrowthChart");
    destroyChart("modalYearsChart");
    if (typeof ApexCharts === "undefined") return;
    var cc = chartColors();

    var gEl = document.getElementById("fire-modal-chart-growth");
    var gData = pf.growth_10k || [];
    if (gEl && gData.length >= 2) {
      state.modalGrowthChart = new ApexCharts(gEl, {
        chart: { type: "area", height: 220, toolbar: { show: false }, background: cc.bg, fontFamily: "Inter, sans-serif" },
        series: [{ name: "Valore (€10k)", data: gData.map(function (x) { return { x: x.date, y: Math.round(x.value) }; }) }],
        colors: ["#4f8cff"],
        stroke: { curve: "smooth", width: 2 },
        fill: { type: "gradient", gradient: { opacityFrom: 0.35, opacityTo: 0.04 } },
        dataLabels: { enabled: false },
        xaxis: { type: "category", tickAmount: 6, labels: { style: { colors: cc.text, fontSize: "10px" } } },
        yaxis: { labels: { style: { colors: cc.text, fontSize: "10px" }, formatter: function (v) { return "€" + Math.round(v / 1000) + "k"; } } },
        grid: { borderColor: cc.grid, strokeDashArray: 3 },
        tooltip: { theme: cc.tooltipTheme, y: { formatter: function (v) { return fmtEur(v, 0); } } },
      });
      state.modalGrowthChart.render();
    } else if (gEl) {
      gEl.innerHTML = '<div style="padding:40px; text-align:center; color:var(--text-3); font-size:12px;">Storico prezzi non disponibile</div>';
    }

    var yEl = document.getElementById("fire-modal-chart-years");
    var yData = pf.calendar_returns || [];
    if (yEl && yData.length >= 1) {
      state.modalYearsChart = new ApexCharts(yEl, {
        chart: { type: "bar", height: 220, toolbar: { show: false }, background: cc.bg, fontFamily: "Inter, sans-serif" },
        series: [{ name: "Rendimento", data: yData.map(function (x) { return x.return_pct; }) }],
        plotOptions: {
          bar: {
            borderRadius: 4,
            colors: { ranges: [{ from: -100, to: -0.001, color: "#f43f5e" }, { from: 0, to: 200, color: "#10b981" }] },
          },
        },
        dataLabels: { enabled: false },
        xaxis: { categories: yData.map(function (x) { return String(x.year); }), labels: { style: { colors: cc.text, fontSize: "10px" } } },
        yaxis: { labels: { style: { colors: cc.text, fontSize: "10px" }, formatter: function (v) { return v.toFixed(0) + "%"; } } },
        grid: { borderColor: cc.grid, strokeDashArray: 3 },
        tooltip: { theme: cc.tooltipTheme, y: { formatter: function (v) { return fmtPct(v, 2, true); } } },
      });
      state.modalYearsChart.render();
    } else if (yEl) {
      yEl.innerHTML = '<div style="padding:40px; text-align:center; color:var(--text-3); font-size:12px;">Rendimenti annuali non disponibili</div>';
    }
  }

  /* ==================== PORTFOLIO ALLOCATIONS BUILDER ==================== */
  function ensureHistoricalModeOnEtfChange() {
    state.terMode = "auto";
    var m = document.getElementById("fire-in-return-mode");
    if (m && m.value === "custom") {
      m.value = "historical_10y";
    }
  }

  window.useOnlyEtfInPortfolio = function (symbol) {
    var sym = String(symbol || "").toUpperCase();
    var info = state.searchResults.find(function (r) { return r.symbol === sym; });
    state.allocations = [{
      symbol: sym,
      name: info ? info.name : sym,
      ter_pct: info ? info.ter_pct : null,
      weight_pct: 100,
    }];
    ensureHistoricalModeOnEtfChange();
    renderAllocationsTable();
    window.runFireSimulationUI();
  };

  window.addEtfToPortfolio = function (symbol) {
    var sym = String(symbol || "").toUpperCase();
    var existing = state.allocations.find(function (a) { return a.symbol === sym; });
    if (existing) {
      existing.weight_pct = Number(existing.weight_pct) + 10;
    } else {
      var info = state.searchResults.find(function (r) { return r.symbol === sym; });
      var defaultW = state.allocations.length === 0 ? 100 : 20;
      state.allocations.push({
        symbol: sym,
        name: info ? info.name : sym,
        ter_pct: info ? info.ter_pct : null,
        weight_pct: defaultW,
      });
    }
    ensureHistoricalModeOnEtfChange();
    normalizeWeights(false);
    renderAllocationsTable();
    window.runFireSimulationUI();
  };

  window.removeEtfFromPortfolio = function (idx) {
    if (state.allocations.length <= 1) {
      alert("Il portafoglio deve contenere almeno un ETF.");
      return;
    }
    state.allocations.splice(idx, 1);
    ensureHistoricalModeOnEtfChange();
    normalizeWeights(true);
    renderAllocationsTable();
    window.runFireSimulationUI();
  };

  window.updateEtfWeight = function (idx, val) {
    var w = Math.max(0, Math.min(100, parseFloat(val) || 0));
    if (state.allocations[idx]) {
      state.allocations[idx].weight_pct = w;
    }
    updateWeightSumIndicator();
  };

  window.normalizeFireWeights = function () {
    normalizeWeights(true);
    renderAllocationsTable();
    window.runFireSimulationUI();
  };

  function normalizeWeights(force) {
    var tot = state.allocations.reduce(function (acc, x) { return acc + Number(x.weight_pct || 0); }, 0);
    if (tot <= 0) return;
    if (force || Math.abs(tot - 100) > 0.2) {
      var running = 0;
      state.allocations.forEach(function (x, i) {
        if (i === state.allocations.length - 1) {
          x.weight_pct = Math.max(0, Math.round((100 - running) * 10) / 10);
        } else {
          var nw = Math.round((Number(x.weight_pct) / tot) * 1000) / 10;
          x.weight_pct = nw;
          running += nw;
        }
      });
    }
  }

  function updateWeightSumIndicator() {
    var tot = state.allocations.reduce(function (acc, x) { return acc + Number(x.weight_pct || 0); }, 0);
    var el = document.getElementById("fire-weight-sum-badge");
    if (!el) return;
    el.textContent = "Totale: " + tot.toFixed(1) + "%";
    el.className = "badge " + (Math.abs(tot - 100) < 0.2 ? "pos" : "warn");
  }

  function renderAllocationsTable() {
    var tbody = document.getElementById("fire-alloc-tbody");
    if (!tbody) return;
    var simConstMap = {};
    if (state.lastSim && state.lastSim.portfolio && state.lastSim.portfolio.constituents) {
      state.lastSim.portfolio.constituents.forEach(function (c) {
        simConstMap[c.symbol] = c;
      });
    }

    tbody.innerHTML = state.allocations
      .map(function (a, i) {
        var c = simConstMap[a.symbol] || {};
        var name = c.name || a.name || a.symbol;
        var ter = c.ter_pct != null ? c.ter_pct : a.ter_pct;
        var cagr = c.expected_cagr_pct != null ? fmtPct(c.expected_cagr_pct, 2, true) : "--";
        return (
          "<tr>" +
            '<td><div style="display:flex; align-items:center; gap:6px;">' +
              '<button type="button" onclick="openEtfDossier(\'' + esc(a.symbol) + '\')" style="font-family:var(--mono); font-weight:700; color:var(--accent); text-align:left;" title="Apri scheda JustETF">' + esc(a.symbol) + "</button>" +
              (c.isin && c.isin !== "N/D" ? '<span style="font-size:10px; color:var(--text-4);">' + esc(c.isin) + "</span>" : "") +
            '</div><div style="font-size:11px; color:var(--text-3); max-width:230px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">' + esc(name) + "</div></td>" +
            '<td style="text-align:right;">' +
              '<div style="display:inline-flex; align-items:center; gap:6px;">' +
                '<input class="fire-alloc-slider" type="range" min="0" max="100" step="1" value="' + Number(a.weight_pct) + '" oninput="updateEtfWeight(' + i + ', this.value); this.nextElementSibling.value=this.value;" onchange="runFireSimulationUI()" />' +
                '<input class="fire-alloc-input" type="number" min="0" max="100" step="0.5" value="' + Number(a.weight_pct) + '" oninput="updateEtfWeight(' + i + ', this.value); this.previousElementSibling.value=this.value;" onchange="runFireSimulationUI()" />' +
              "</div>" +
            "</td>" +
            '<td class="num">' + (ter != null ? Number(ter).toFixed(2) + "%" : "--") + "</td>" +
            '<td class="num" style="color:var(--pos);">' + cagr + "</td>" +
            '<td style="text-align:center;"><button type="button" class="btn sm ghost" style="color:var(--neg); padding:2px 6px;" onclick="removeEtfFromPortfolio(' + i + ')" title="Rimuovi">✕</button></td>' +
          "</tr>"
        );
      })
      .join("");
    updateWeightSumIndicator();
  }

  /* ==================== SIMULATION EXECUTION & RENDERING ==================== */
  function collectSimPayload(forSave) {
    var mode = (document.getElementById("fire-in-return-mode") || {}).value || "historical_10y";
    var inflMode = (document.getElementById("fire-in-inflation-mode") || {}).value || "cpi_20y";
    var ageRaw = (document.getElementById("fire-in-age") || {}).value;
    var p = {
      initial_capital: getNum("fire-in-initial", 10000),
      monthly_contribution: getNum("fire-in-monthly", 600),
      contribution_growth_pct: getNum("fire-in-monthly-growth", 2.0),
      horizon_years: Math.round(getNum("fire-in-horizon", 25)),
      current_age: ageRaw ? parseInt(ageRaw, 10) : null,
      inflation_mode: inflMode,
      inflation_pct: getNum("fire-in-inflation", 2.5),
      ter_mode: state.terMode || "auto",
      ter_override_pct: state.terMode === "custom" ? getNum("fire-in-ter", 0.22) : null,
      broker_fee_monthly: getNum("fire-in-broker", 2.0),
      annual_bollo_pct: getNum("fire-in-bollo", 0.20),
      tax_rate_pct: getNum("fire-in-tax", 26.0),
      monthly_expenses_today: getNum("fire-in-expenses", 2000),
      swr_pct: getNum("fire-in-swr", 4.0),
      decumulation_years: Math.round(getNum("fire-in-dec-years", 30)),
      return_mode: mode,
      custom_return_pct: mode === "custom" ? getNum("fire-in-custom-ret", 7.5) : null,
      custom_vol_pct: mode === "custom" ? getNum("fire-in-custom-vol", 15.0) : null,
      n_sims: 1000,
    };
    if (!forSave) {
      p.allocations = state.allocations
        .filter(function (a) { return Number(a.weight_pct) > 0; })
        .map(function (a) { return { symbol: a.symbol, weight_pct: Number(a.weight_pct) }; });
    }
    return p;
  }

  window.runFireSimulationUI = async function () {
    var payload = collectSimPayload(false);
    if (!payload.allocations || !payload.allocations.length) return;

    var btn = document.getElementById("fire-btn-simulate");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "⏳ Simulazione...";
    }
    try {
      var res = await fetch("/api/fire/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      var data = await res.json();
      if (!res.ok || !data.ok) {
        console.error("Simulation error:", data);
        return;
      }
      state.lastSim = data;
      // Sync active applied rate back into fields when not in custom mode
      if (payload.return_mode !== "custom") {
        setVal("fire-in-custom-ret", data.inputs.gross_return_pct);
        setVal("fire-in-custom-vol", data.inputs.vol_ann_pct);
      }
      if (state.terMode !== "custom") {
        setVal("fire-in-ter", Number(data.inputs.ter_pct).toFixed(2));
      }
      if (payload.inflation_mode !== "custom") {
        setVal("fire-in-inflation", Number(data.inputs.inflation_pct).toFixed(2));
      }
      setText(
        "fire-in-div-drag",
        Number(data.inputs.div_tax_drag_pct || 0).toFixed(2) + "%/a" +
        (Number(data.inputs.div_tax_drag_pct || 0) > 0 ? " (Dist.)" : " (Acc)")
      );
      var cpi = data.inputs.cpi_rates || {};
      var inflSel = document.getElementById("fire-in-inflation-mode");
      if (inflSel && inflSel.options.length >= 2) {
        if (cpi.cpi_20y != null) inflSel.options[0].textContent = "Storica Reale CPI 20A (" + Number(cpi.cpi_20y).toFixed(2) + "%)";
        if (cpi.cpi_10y != null) inflSel.options[1].textContent = "Storica Reale CPI 10A (" + Number(cpi.cpi_10y).toFixed(2) + "%)";
      }
      var wc = (data.portfolio || {}).window_cagrs || {};
      var retSel = document.getElementById("fire-in-return-mode");
      if (retSel && retSel.options.length >= 5) {
        if (wc["5y"] != null) retSel.options[0].textContent = "Media Ultimi 5 Anni (" + fmtPct(wc["5y"], 2, true) + ")";
        if (wc["10y"] != null) retSel.options[1].textContent = "Media Ultimi 10 Anni (" + fmtPct(wc["10y"], 2, true) + ")";
        if (wc["15y"] != null) retSel.options[2].textContent = "Media Ultimi 15 Anni (" + fmtPct(wc["15y"], 2, true) + ")";
        if (wc["20y"] != null) retSel.options[3].textContent = "Media Ultimi 20 Anni (" + fmtPct(wc["20y"], 2, true) + ")";
        if (wc["max"] != null) retSel.options[4].textContent = "Storico Completo Max (" + fmtPct(wc["max"], 2, true) + ")";
      }
      var srcBadge = document.getElementById("fire-return-source-badge");
      if (srcBadge) {
        var yrsH = (data.portfolio || {}).weighted_years_history || 0;
        if (payload.return_mode === "custom") {
          srcBadge.style.color = "var(--warn)";
          srcBadge.style.background = "var(--warn-soft)";
          srcBadge.style.borderColor = "rgba(245,158,11,.3)";
          srcBadge.textContent = "✏️ Modalità manuale attiva (cambia finestra o ETF per ripristinare)";
        } else if (payload.return_mode === "prudent") {
          srcBadge.style.color = "var(--accent)";
          srcBadge.style.background = "var(--accent-soft)";
          srcBadge.style.borderColor = "rgba(79,140,255,.3)";
          srcBadge.textContent = "🛡️ Stima prudente L/T applicata automaticamente su asset class portafoglio";
        } else {
          srcBadge.style.color = "var(--pos)";
          srcBadge.style.background = "var(--pos-soft)";
          srcBadge.style.borderColor = "rgba(16,185,129,.25)";
          srcBadge.textContent = "📊 Media storica reale ETF da Yahoo Finance (" + yrsH + " anni disp.)";
        }
      }
      renderAllocationsTable();
      renderPortfolioLookthrough(data.portfolio);
      renderSimulationKPIs(data);
      renderActiveSimulationChart();
      renderScenariosTable(data);
      renderYearlyTable(data);
    } catch (e) {
      console.error("FIRE simulation network error:", e);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "🚀 Simula Portafoglio FIRE";
      }
    }
  };

  function renderPortfolioLookthrough(port) {
    var terEl = document.getElementById("fire-port-ter");
    var dyEl = document.getElementById("fire-port-dy");
    var cagrEl = document.getElementById("fire-port-cagr");
    var volEl = document.getElementById("fire-port-vol");
    if (terEl) terEl.textContent = Number(port.weighted_ter_pct).toFixed(2) + "%";
    if (dyEl) dyEl.textContent = Number(port.weighted_dividend_yield_pct).toFixed(2) + "%";
    if (cagrEl) cagrEl.textContent = fmtPct(port.weighted_cagr_pct, 2, true);
    if (volEl) volEl.textContent = fmtPct(port.portfolio_vol_pct, 2);

    var lt = port.lookthrough || {};
    var aa = lt.asset_allocation || {};
    var aaEl = document.getElementById("fire-lt-asset-bars");
    if (aaEl) {
      aaEl.innerHTML =
        '<span class="badge accent">Azioni ' + Number(aa.equity || 0).toFixed(1) + "%</span>" +
        '<span class="badge pos">Obbligazioni ' + Number(aa.bond || 0).toFixed(1) + "%</span>" +
        '<span class="badge neutral">Monetario/Cash ' + Number(aa.cash || 0).toFixed(1) + "%</span>" +
        '<span class="badge warn">Oro/Altro ' + Number(aa.other || 0).toFixed(1) + "%</span>";
    }
    renderLookthroughTabContent();
  }

  window.setFireLookTab = function (tab) {
    state.activeLookTab = tab;
    ["holdings", "sectors", "geo"].forEach(function (t) {
      var b = document.getElementById("fire-lt-btn-" + t);
      if (b) b.classList.toggle("active", t === tab);
    });
    renderLookthroughTabContent();
  };

  function renderLookthroughTabContent() {
    var box = document.getElementById("fire-lt-content");
    if (!box || !state.lastSim) return;
    var lt = (state.lastSim.portfolio || {}).lookthrough || {};
    if (state.activeLookTab === "holdings") {
      var hs = lt.top_holdings || [];
      box.innerHTML = hs.length
        ? hs.slice(0, 8).map(function (h) {
            return (
              '<div class="fire-bar-row">' +
                '<span class="fire-bar-label" title="' + esc(h.name) + '"><b>' + esc(h.symbol) + "</b> " + esc(h.name) + "</span>" +
                '<div class="fire-bar-track"><div class="fire-bar-fill" style="width:' + Math.min(100, h.weight_pct * 5) + '%"></div></div>' +
                '<span class="fire-bar-pct">' + Number(h.weight_pct).toFixed(2) + "%</span>" +
              "</div>"
            );
          }).join("")
        : '<div style="font-size:12px; color:var(--text-3);">Nessun titolo azionario sottostante (portafoglio obbligazionario/monetario/oro).</div>';
    } else if (state.activeLookTab === "sectors") {
      var ss = lt.sectors || [];
      box.innerHTML = ss.length
        ? ss.slice(0, 8).map(function (s) {
            return (
              '<div class="fire-bar-row">' +
                '<span class="fire-bar-label">' + esc(s.sector) + "</span>" +
                '<div class="fire-bar-track"><div class="fire-bar-fill" style="background:var(--violet); width:' + Math.min(100, s.weight_pct * 2.5) + '%"></div></div>' +
                '<span class="fire-bar-pct">' + Number(s.weight_pct).toFixed(1) + "%</span>" +
              "</div>"
            );
          }).join("")
        : '<div style="font-size:12px; color:var(--text-3);">Dati settoriali non disponibili per i titoli selezionati.</div>';
    } else {
      var gs = lt.geography || [];
      box.innerHTML = gs.length
        ? gs.slice(0, 8).map(function (g) {
            return (
              '<div class="fire-bar-row">' +
                '<span class="fire-bar-label">' + esc(g.region) + "</span>" +
                '<div class="fire-bar-track"><div class="fire-bar-fill" style="background:var(--pos); width:' + Math.min(100, g.weight_pct) + '%"></div></div>' +
                '<span class="fire-bar-pct">' + Number(g.weight_pct).toFixed(1) + "%</span>" +
              "</div>"
            );
          }).join("")
        : '<div style="font-size:12px; color:var(--text-3);">Dati geografici aggregati non disponibili.</div>';
    }
  }

  function renderSimulationKPIs(data) {
    var sum = (data.deterministic || {}).summary || {};
    var mc = data.monte_carlo || {};
    var inp = data.inputs || {};
    var bank = data.bank_comparison || {};

    setText("fire-kpi-real", fmtEur(sum.final_real_net, 0));
    setText(
      "fire-kpi-real-sub",
      "Lordo " + fmtPct(inp.gross_return_pct, 2, true) + " → Reale netto " + fmtPct(sum.net_real_rate_pct, 2, true) + "/a · Exit tasse: " + fmtEur(sum.final_after_tax_real, 0)
    );

    setText("fire-kpi-nom", fmtEur(sum.final_nominal_net, 0));
    setText("fire-kpi-nom-sub", "Versato totale: " + fmtEur(sum.final_contributed_nom, 0) + " (Lordo: " + fmtEur(sum.final_nominal_gross, 0) + ")");

    var covPct = inp.monthly_expenses_today > 0 ? Math.round((sum.monthly_income_real / inp.monthly_expenses_today) * 100) : 100;
    setText("fire-kpi-income", fmtEur(sum.monthly_income_real, 0) + "/m");
    setText("fire-kpi-income-sub", "Copre il " + covPct + "% delle spese (" + fmtEur(inp.monthly_expenses_today, 0) + "/m)");

    var fireTxt = sum.years_to_fire != null
      ? (sum.years_to_fire + " anni" + (sum.fire_age != null ? " (età " + sum.fire_age + ")" : ""))
      : "> " + inp.horizon_years + " anni";
    setText("fire-kpi-fire-yr", fireTxt);
    var subFire = [];
    if (sum.years_to_coast_fire != null) subFire.push("Coast: " + sum.years_to_coast_fire + "a");
    if (sum.years_to_lean_fire != null) subFire.push("Lean: " + sum.years_to_lean_fire + "a");
    setText("fire-kpi-fire-sub", subFire.length ? subFire.join(" · ") : "Target: " + fmtEur(sum.fire_target_real, 0));

    setText("fire-kpi-mc-prob", Number(mc.fire_probability_pct || 0).toFixed(1) + "%");
    setText("fire-kpi-mc-sub", "Sopravv. decumulo " + (mc.decumulation ? mc.decumulation.years : 30) + "a: " + (mc.decumulation ? mc.decumulation.survival_rate_pct : "--") + "%");

    setText("fire-kpi-drag", "-" + fmtEur(sum.total_fee_drag_nom, 0));
    setText("fire-kpi-drag-sub", "Risparmi " + fmtEur(bank.savings_real, 0) + " reali vs Fondo Bancario");
  }

  function setText(id, txt) {
    var el = document.getElementById(id);
    if (el) el.textContent = txt;
  }

  window.setFireChartTab = function (tab) {
    state.activeChartTab = tab;
    ["projection", "montecarlo", "backtest", "decumulation", "costs"].forEach(function (t) {
      var b = document.getElementById("fire-tab-" + t);
      if (b) b.classList.toggle("active", t === tab);
    });
    renderActiveSimulationChart();
  };

  function renderActiveSimulationChart() {
    if (!state.lastSim || typeof ApexCharts === "undefined") return;
    destroyChart("mainChart");
    destroyChart("mcHistChart");

    var el = document.getElementById("fire-main-chart");
    var histEl = document.getElementById("fire-mc-hist-wrap");
    var infoEl = document.getElementById("fire-chart-caption");
    if (!el) return;
    if (histEl) histEl.style.display = "none";

    var cc = chartColors();
    var data = state.lastSim;
    var tab = state.activeChartTab;

    if (tab === "projection") {
      var rows = (data.deterministic || {}).yearly || [];
      var cats = rows.map(function (r) { return "Anno " + r.year + (r.age != null ? " (" + r.age + "a)" : ""); });
      var targetReal = rows.length ? rows[0].fire_target_real : 0;
      if (infoEl) infoEl.textContent = "Proiezione deterministica: Valore Reale in potere d'acquisto di oggi (al netto di TER, bollo, commissioni e inflazione) rispetto al Valore Nominale e al Capitale Versato.";
      state.mainChart = new ApexCharts(el, {
        chart: { type: "area", height: 350, toolbar: { show: true }, background: cc.bg, fontFamily: "Inter, sans-serif" },
        series: [
          { name: "Valore Nominale Netto", data: rows.map(function (r) { return Math.round(r.nominal_net); }) },
          { name: "Valore Reale (Potere d'Acquisto Oggi)", data: rows.map(function (r) { return Math.round(r.real_net); }) },
          { name: "Capitale Versato", data: rows.map(function (r) { return Math.round(r.contributed_nom); }) },
        ],
        colors: ["#8b5cf6", "#10b981", "#6b7280"],
        stroke: { curve: "smooth", width: [2, 3, 2], dashArray: [0, 0, 5] },
        fill: { type: "gradient", gradient: { opacityFrom: 0.25, opacityTo: 0.02 } },
        annotations: targetReal > 0 ? {
          yaxis: [{
            y: targetReal,
            borderColor: "#f59e0b",
            strokeDashArray: 4,
            label: { borderColor: "#f59e0b", style: { color: "#000", background: "#f59e0b", fontWeight: 700 }, text: "Target FIRE Reale: " + fmtEur(targetReal, 0) },
          }],
        } : {},
        dataLabels: { enabled: false },
        xaxis: { categories: cats, tickAmount: 10, labels: { style: { colors: cc.text, fontSize: "11px" } } },
        yaxis: { labels: { style: { colors: cc.text, fontSize: "11px" }, formatter: function (v) { return "€" + Math.round(v / 1000) + "k"; } } },
        grid: { borderColor: cc.grid, strokeDashArray: 3 },
        legend: { labels: { colors: cc.text } },
        tooltip: { theme: cc.tooltipTheme, y: { formatter: function (v) { return fmtEur(v, 0); } } },
      });
      state.mainChart.render();
    } else if (tab === "montecarlo") {
      var mc = data.monte_carlo || {};
      var mrows = mc.yearly || [];
      var targetR = ((data.deterministic || {}).summary || {}).fire_target_real || 0;
      if (infoEl) infoEl.textContent = "Simulazione stocastica su " + mc.n_sims + " percorsi mensili (volatilità portafoglio " + data.inputs.vol_ann_pct + "%). Tutti i valori sono espressi in Euro REALI di oggi.";
      state.mainChart = new ApexCharts(el, {
        chart: { type: "line", height: 340, toolbar: { show: true }, background: cc.bg, fontFamily: "Inter, sans-serif" },
        series: [
          { name: "P90 (Ottimistico)", data: mrows.map(function (r) { return Math.round(r.p90_real); }) },
          { name: "P75", data: mrows.map(function (r) { return Math.round(r.p75_real); }) },
          { name: "P50 (Mediana Reale)", data: mrows.map(function (r) { return Math.round(r.p50_real); }) },
          { name: "P25 (Prudente)", data: mrows.map(function (r) { return Math.round(r.p25_real); }) },
          { name: "P10 (Sfavorevole)", data: mrows.map(function (r) { return Math.round(r.p10_real); }) },
        ],
        colors: ["#22d3ee", "#4f8cff", "#10b981", "#f59e0b", "#f43f5e"],
        stroke: { curve: "smooth", width: [1.8, 1.8, 3.2, 1.8, 2], dashArray: [4, 2, 0, 2, 4] },
        annotations: targetR > 0 ? {
          yaxis: [{
            y: targetR,
            borderColor: "#f59e0b",
            label: { style: { color: "#000", background: "#f59e0b", fontWeight: 700 }, text: "Target FIRE Reale (" + mc.fire_probability_pct + "% prob.)" },
          }],
        } : {},
        dataLabels: { enabled: false },
        xaxis: { categories: mrows.map(function (r) { return "Anno " + r.year; }), tickAmount: 10, labels: { style: { colors: cc.text, fontSize: "11px" } } },
        yaxis: { labels: { style: { colors: cc.text, fontSize: "11px" }, formatter: function (v) { return "€" + Math.round(v / 1000) + "k"; } } },
        grid: { borderColor: cc.grid, strokeDashArray: 3 },
        legend: { labels: { colors: cc.text } },
        tooltip: { theme: cc.tooltipTheme, y: { formatter: function (v) { return fmtEur(v, 0); } } },
      });
      state.mainChart.render();

      // Render final wealth distribution histogram
      if (histEl && (mc.histogram || []).length) {
        histEl.style.display = "block";
        var hDiv = document.getElementById("fire-mc-hist-chart");
        if (hDiv) {
          state.mcHistChart = new ApexCharts(hDiv, {
            chart: { type: "bar", height: 210, toolbar: { show: false }, background: cc.bg, fontFamily: "Inter, sans-serif" },
            series: [{ name: "% Scenari", data: mc.histogram.map(function (b) { return b.pct; }) }],
            colors: ["#4f8cff"],
            plotOptions: { bar: { borderRadius: 4 } },
            dataLabels: { enabled: false },
            xaxis: { categories: mc.histogram.map(function (b) { return b.range_label; }), labels: { style: { colors: cc.text, fontSize: "10px" } } },
            yaxis: { labels: { style: { colors: cc.text, fontSize: "10px" }, formatter: function (v) { return v.toFixed(0) + "%"; } } },
            grid: { borderColor: cc.grid, strokeDashArray: 3 },
            tooltip: { theme: cc.tooltipTheme, y: { formatter: function (v) { return v + "% delle simulazioni"; } } },
          });
          state.mcHistChart.render();
        }
      }
    } else if (tab === "backtest") {
      var bt = data.historical_backtest || {};
      if (!bt.available) {
        el.innerHTML = '<div style="padding:50px; text-align:center; color:var(--text-3);">' + esc(bt.reason || "Backtest storico non disponibile per questa combinazione di ETF.") + "</div>";
        if (infoEl) infoEl.textContent = "Backtest storico PAC non disponibile.";
        return;
      }
      var ser = bt.series || [];
      if (infoEl) {
        infoEl.textContent =
          "Backtest PAC reale dal " + bt.start_date + " al " + bt.end_date + " (" + bt.years + " anni): Versato " +
          fmtEur(bt.total_contributed, 0) + " → Valore Nominale " + fmtEur(bt.final_nominal, 0) + " (Reale " + fmtEur(bt.final_real, 0) +
          ") · CAGR: " + fmtPct(bt.realized_cagr_pct, 2, true) + " · Max DD: " + fmtPct(bt.max_drawdown_pct, 2);
      }
      state.mainChart = new ApexCharts(el, {
        chart: { type: "area", height: 350, toolbar: { show: true }, background: cc.bg, fontFamily: "Inter, sans-serif" },
        series: [
          { name: "Portafoglio Storico (Nominale)", data: ser.map(function (r) { return Math.round(r.nominal_value); }) },
          { name: "Portafoglio Storico (Reale)", data: ser.map(function (r) { return Math.round(r.real_value); }) },
          { name: "Capitale Versato PAC", data: ser.map(function (r) { return Math.round(r.contributed); }) },
        ],
        colors: ["#4f8cff", "#10b981", "#6b7280"],
        stroke: { curve: "smooth", width: [2, 2.5, 2], dashArray: [0, 0, 5] },
        fill: { type: "gradient", gradient: { opacityFrom: 0.25, opacityTo: 0.02 } },
        dataLabels: { enabled: false },
        xaxis: { categories: ser.map(function (r) { return r.date; }), tickAmount: 10, labels: { style: { colors: cc.text, fontSize: "10.5px" } } },
        yaxis: { labels: { style: { colors: cc.text, fontSize: "11px" }, formatter: function (v) { return "€" + Math.round(v / 1000) + "k"; } } },
        grid: { borderColor: cc.grid, strokeDashArray: 3 },
        legend: { labels: { colors: cc.text } },
        tooltip: { theme: cc.tooltipTheme, y: { formatter: function (v) { return fmtEur(v, 0); } } },
      });
      state.mainChart.render();
    } else if (tab === "decumulation") {
      var dec = (data.monte_carlo || {}).decumulation || {};
      var drows = dec.yearly || [];
      if (infoEl) {
        infoEl.textContent =
          "Stress test post-FIRE su " + dec.years + " anni partendo dalla mediana reale (" + fmtEur(dec.starting_real_capital, 0) +
          ") con prelievo mensile reale indicizzato all'inflazione di " + fmtEur(dec.monthly_withdrawal_real, 0) + "/mese. Tasso sopravvivenza capitale: " + dec.survival_rate_pct + "%.";
      }
      state.mainChart = new ApexCharts(el, {
        chart: { type: "line", height: 350, toolbar: { show: true }, background: cc.bg, fontFamily: "Inter, sans-serif" },
        series: [
          { name: "P90 Residuo Reale", data: drows.map(function (r) { return Math.round(r.p90_real); }) },
          { name: "P50 Mediana Residua Reale", data: drows.map(function (r) { return Math.round(r.p50_real); }) },
          { name: "P10 Caso Sfavorevole", data: drows.map(function (r) { return Math.round(r.p10_real); }) },
        ],
        colors: ["#22d3ee", "#10b981", "#f43f5e"],
        stroke: { curve: "smooth", width: [2, 3, 2], dashArray: [4, 0, 4] },
        dataLabels: { enabled: false },
        xaxis: { categories: drows.map(function (r) { return "Anno +" + r.year; }), tickAmount: 10, labels: { style: { colors: cc.text, fontSize: "11px" } } },
        yaxis: { labels: { style: { colors: cc.text, fontSize: "11px" }, formatter: function (v) { return "€" + Math.round(v / 1000) + "k"; } } },
        grid: { borderColor: cc.grid, strokeDashArray: 3 },
        legend: { labels: { colors: cc.text } },
        tooltip: { theme: cc.tooltipTheme, y: { formatter: function (v) { return fmtEur(v, 0); } } },
      });
      state.mainChart.render();
    } else if (tab === "costs") {
      var bank = data.bank_comparison || {};
      if (infoEl) {
        infoEl.textContent =
          "Confronto reale a parità di mercato: il tuo portafoglio ETF (TER " + Number(data.inputs.ter_pct).toFixed(2) +
          "%) genera " + fmtEur(bank.savings_real, 0) + " di potere d'acquisto in più rispetto a un fondo bancario attivo tipico (TER 1.80% + 2% ingresso).";
      }
      state.mainChart = new ApexCharts(el, {
        chart: { type: "area", height: 350, toolbar: { show: true }, background: cc.bg, fontFamily: "Inter, sans-serif" },
        series: [
          { name: "Portafoglio ETF Low-Cost (Reale)", data: (bank.etf_yearly_real || []).map(Math.round) },
          { name: "Fondo Bancario Attivo 1.8% TER (Reale)", data: (bank.bank_yearly_real || []).map(Math.round) },
        ],
        colors: ["#10b981", "#f43f5e"],
        stroke: { curve: "smooth", width: [3, 2.5] },
        fill: { type: "gradient", gradient: { opacityFrom: 0.25, opacityTo: 0.03 } },
        dataLabels: { enabled: false },
        xaxis: { categories: (bank.years || []).map(function (y) { return "Anno " + y; }), tickAmount: 10, labels: { style: { colors: cc.text, fontSize: "11px" } } },
        yaxis: { labels: { style: { colors: cc.text, fontSize: "11px" }, formatter: function (v) { return "€" + Math.round(v / 1000) + "k"; } } },
        grid: { borderColor: cc.grid, strokeDashArray: 3 },
        legend: { labels: { colors: cc.text } },
        tooltip: { theme: cc.tooltipTheme, y: { formatter: function (v) { return fmtEur(v, 0); } } },
      });
      state.mainChart.render();
    }
  }

  function renderScenariosTable(data) {
    var tbody = document.getElementById("fire-scenarios-tbody");
    if (!tbody) return;
    tbody.innerHTML = (data.scenarios || [])
      .map(function (s) {
        var isBase = s.key === "base";
        return (
          '<tr style="' + (isBase ? "background:var(--accent-soft);" : "") + '">' +
            '<td><div style="font-weight:600;">' + esc(s.label) + '</div><div style="font-size:11px; color:var(--text-3);">' + esc(s.assumption) + "</div></td>" +
            '<td class="num" style="font-weight:700; color:' + (s.key === "bank_fund" || s.key === "stagflation" ? "var(--warn)" : "var(--pos)") + ';">' + fmtEur(s.final_real_net, 0) + "</td>" +
            '<td class="num">' + (s.final_nominal_net != null ? fmtEur(s.final_nominal_net, 0) : "--") + "</td>" +
            '<td class="num" style="font-weight:600;">' + fmtEur(s.monthly_income_real, 0) + "/mese</td>" +
            '<td class="num">' + (s.years_to_fire != null ? s.years_to_fire + " anni" : "--") + "</td>" +
          "</tr>"
        );
      })
      .join("");
  }

  function renderYearlyTable(data) {
    var tbody = document.getElementById("fire-yearly-tbody");
    if (!tbody) return;
    var rows = (data.deterministic || {}).yearly || [];
    tbody.innerHTML = rows
      .map(function (r) {
        return (
          "<tr>" +
            '<td class="num">Anno ' + r.year + (r.age != null ? " (" + r.age + "a)" : "") + "</td>" +
            '<td class="num">' + fmtEur(r.contributed_nom, 0) + "</td>" +
            '<td class="num">' + fmtEur(r.nominal_net, 0) + "</td>" +
            '<td class="num" style="font-weight:700; color:var(--pos);">' + fmtEur(r.real_net, 0) + "</td>" +
            '<td class="num">' + fmtEur(r.after_tax_real, 0) + "</td>" +
            '<td class="num" style="color:var(--neg);">-' + fmtEur(r.fee_drag_cum, 0) + "</td>" +
            '<td class="num" style="color:var(--accent);">' + fmtEur(r.monthly_income_real, 0) + "/m</td>" +
          "</tr>"
        );
      })
      .join("");
  }
})();
