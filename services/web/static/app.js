/* worldfin client logic — theme, search/resolve guards, watchlist, auto-refresh, ticker hydration */
(function () {
  "use strict";
  var root = document.documentElement;

  /* ---- G1: theme toggle (dark default), persisted ------------------------ */
  function applyTheme(t) { if (t === "light") root.setAttribute("data-theme", "light"); else root.removeAttribute("data-theme"); try { localStorage.setItem("wf-theme", t); } catch (e) {} }
  var saved = null; try { saved = localStorage.getItem("wf-theme"); } catch (e) {}
  applyTheme(saved || "dark");
  document.querySelectorAll(".themebtn").forEach(function (b) {
    b.addEventListener("click", function () {
      var next = root.getAttribute("data-theme") === "light" ? "dark" : "light";
      applyTheme(next); b.textContent = next === "light" ? "◐ dark" : "◑ light";
    });
  });

  /* ---- B#D6: anti-avalanche guards (max 2 concurrent, no dup in flight) --- */
  var inflight = {}, active = 0, queue = [];
  function resolveSym(sym, cat, done) {
    if (inflight[sym]) return;           // duplicate already downloading
    inflight[sym] = true;
    fetch("/resolve/" + encodeURIComponent(sym) + (cat ? "?cat=" + encodeURIComponent(cat) : ""), { headers: { accept: "application/json" } })
      .then(function (r) { return r.json().catch(function () { return {}; }); })
      .then(done)
      .catch(function () { done({ ok: false, reason: "network" }); })
      .finally(function () { delete inflight[sym]; active--; pump(); });
  }
  function pump() { while (queue.length && active < 2) { active++; queue.shift()(); } }
  function enqueue(fn) { if (active < 2) { active++; fn(); } else queue.push(fn); }

  /* ---- B#D4: search flow -------------------------------------------------- */
  var box = document.querySelector(".srch input");
  var spin = document.querySelector(".spinmsg");
  if (box) {
    box.addEventListener("submit", null);
    box.closest("form") && box.closest("form").addEventListener("submit", function (ev) {
      ev.preventDefault();
      var sym = box.value.trim().toUpperCase();
      if (!sym) return;
      var known = Array.prototype.indexOf.call(document.querySelectorAll("#syms option"), 0) !== -1 ||
        Array.from(document.querySelectorAll("#syms option")).some(function (o) { return o.value === sym; });
      if (known) { location.href = "/t/" + encodeURIComponent(sym); return; }
      spin.innerHTML = '<span class="spin"></span> scarico dati per ' + sym + "…";
      enqueue(function () {
        resolveSym(sym, null, function (d) {
          spin.textContent = "";
          if (d && (d.exists || d.just_downloaded)) location.href = "/t/" + encodeURIComponent(sym);
          else spin.textContent = sym + ": non trovato";
        });
      });
    });
  }

  /* ---- B#D5/G6: watchlist (in-place, no reload) --------------------------- */
  function wlRender(list) {
    var el = document.querySelector(".wl-body"); if (!el) return;
    if (!list.length) { el.innerHTML = '<div class="empty">vuoto — aggiungi simboli dalla ricerca</div>'; return; }
    el.innerHTML = "<ul>" + list.map(function (s) {
      return '<li><a href="/t/' + encodeURIComponent(s) + '">' + s + '</a>' +
        '<button data-wl="' + s.replace(/"/g, "") + '">rimuovi</button></li>';
    }).join("") + "</ul>";
  }
  function wlRefresh() { fetch("/watchlist", { headers: { accept: "application/json" } })
    .then(function (r) { return r.json(); }).then(function (d) { wlRender(d.symbols || []); })
    .catch(function () {});
  }
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest && ev.target.closest("button[data-wl]"); if (!b) return;
    fetch("/watchlist?sym=" + encodeURIComponent(b.getAttribute("data-wl")), { method: "DELETE" })
      .then(function () { wlRefresh(); }).catch(function () {});
  });
  var addBtn = document.querySelector(".wl-add");
  if (addBtn) addBtn.addEventListener("click", function () {
    var sym = box ? box.value.trim().toUpperCase() : "";
    if (!sym) return;
    fetch("/add", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ symbol: sym }) })
      .then(function (r) { return r.json(); }).then(function () { wlRefresh(); })
      .catch(function () {});
  });
  if (document.querySelector(".wl-body")) wlRefresh();

  /* ---- G5: auto-refresh /series every 120s + stale marking ---------------- */
  var lastOk = Date.now();
  function markStale() {
    var stale = Date.now() - lastOk > 180000;
    document.querySelectorAll(".badge[data-live], .pnl[data-live]").forEach(function (el) { el.setAttribute("data-stale", stale ? "1" : "0"); });
  }
  function refreshSeries() {
    fetch("/series", { headers: { accept: "application/json" } })
      .then(function (r) { return r.json(); })
      .then(function (rows) {
        lastOk = Date.now(); markStale();
        var ts = document.querySelector(".ts[data-live]");
        if (ts) ts.textContent = new Date().toISOString().slice(0, 16).replace("T", " ") + " UTC";
      })
      .catch(function () { markStale(); });
  }
  setInterval(refreshSeries, 120000);

  /* ---- G9: ticker section hydration --------------------------------------- */
  var SYM = window.__SYM__ || "";
  function slot(name) { return document.querySelector('[data-sec="' + name + '"]'); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>\"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function fmtR(r) { return r == null ? "—" : (r >= 0 ? "+" : "") + r.toFixed(3); }

  function loadDrivers() {
    var el = slot("drivers"); if (!el) return;
    fetch("/tick/" + encodeURIComponent(SYM) + "/drivers", { headers: { accept: "application/json" } })
      .then(function (r) { return r.json(); }).then(function (d) {
        var ps = d.pairs || [];
        if (!ps.length) { el.innerHTML = '<div class="skel">nessun driver significativo nel lake</div>'; return; }
        el.innerHTML = '<div class="hm">' + ps.map(function (p) {
          var cls = Math.abs(p.r || 0) >= 0.5 ? "hm-consistent" : (Math.abs(p.r || 0) >= 0.3 ? "hm-weak" : "");
          return '<div class="hm-tile ' + cls + '"><b>' + esc(p.counterparty) + '</b>' +
            '<small>' + esc(p.category || "") + ' · r=' + fmtR(p.r) + ' · n=' + (p.n || 0) + '</small></div>';
        }).join("") + "</div>";
      }).catch(function () { el.innerHTML = '<div class="skel">driver non disponibili</div>'; });
  }

  function loadFundamentals() {
    var el = slot("fundamentals"); if (!el) return;
    fetch("/tick/" + encodeURIComponent(SYM) + "/fundamentals", { headers: { accept: "application/json" } })
      .then(function (r) { return r.json(); }).then(function (d) {
        var q = d.quote || {}, m = d.metrics || {};
        var bits = [];
        if (q.last_close != null) bits.push(["Ultima", String(q.last_close)]);
        if (q.high_52w != null) bits.push(["High 52s", String(q.high_52w)]);
        if (m.available) { ["market_cap", "pe_ratio", "eps"].forEach(function (k) {
          if (m[k] != null) bits.push([k, k === "market_cap" ? Math.round(m[k] / 1e9) + "B" : String(m[k])]);
        }); }
        var prof = d.profile || {};
        el.innerHTML = '<div class="tstat">' + bits.map(function (b) { return "<div>" + b[0] + "<b>" + esc(b[1]) + "</b></div>"; }).join("") +
          '</div>' + (prof.description ? '<p style="font-size:12px;color:var(--muted);line-height:1.5">' + esc(prof.description) + "</p>" : "") +
          (!m.available && !q.last_close ? '<div class="skel">fondamentali non disponibili per questa classe di asset</div>' : "");
      }).catch(function () { el.innerHTML = '<div class="skel">fondamentali non disponibili</div>'; });
  }

  function loadNews() {
    var el = slot("news"); if (!el) return;
    fetch("/tick/" + encodeURIComponent(SYM) + "/news", { headers: { accept: "application/json" } })
      .then(function (r) { return r.json(); }).then(function (d) {
        var items = d.items || [];
        if (!items.length) { el.innerHTML = '<div class="skel">nessuna notizia in questo momento (fonte throttled o assente)</div>'; return; }
        el.innerHTML = "<ul style='list-style:none;padding:0;margin:0'>" + items.map(function (i) {
          var s = i.sentiment || "neutral";
          return '<li class="mv"><span class="sent-' + esc(s) + '" style="min-width:52px">' + esc(s) + '</span>' +
            '<a href="/' + encodeURIComponent(SYM) + '/news-item" onclick="return false" style="flex:1;text-decoration:none;color:var(--text)">' + esc(i.title || "") + '</a></li>';
        }).join("") + "</ul>";
      }).catch(function () { el.innerHTML = '<div class="skel">news non disponibili</div>'; });
  }

  /* chart: TradingView widget preferred when its symbol loads; else self-hosted
     lightweight-charts fallback (offline / unmapped symbols). One chart at a time. */
  var tvReady = (typeof window.__TV__ !== "undefined") && window.__TV__ && window.__TV__.symbol;
  var chartEl = document.querySelector("[data-chart]");
  var tvFailed = !tvReady;   // no TV symbol -> fallback immediately
  var chart = null;

  function tvConfirms() {
    var tvHost = tvReady ? document.getElementById(window.__TV__.container) : null;
    return !!(tvHost && tvHost.querySelector("iframe") && tvHost.querySelector("iframe").getAttribute("src", 2) && tvHost.innerHTML.trim().length > 60);
  }
  // Single-winner chart race. The TradingView widget and the self-hosted
  // lightweight-charts fallback must never render simultaneously (that left a
  // stacked "caricamento chart…" placeholder above a live widget). TV gets a
  // grace window to paint its iframe; at the deadline exactly one path wins and
  // the loser's DOM is destroyed so it can never appear later.
  var tvDecided = false, tvDeadline = Date.now() + 9000;
  function destroyTV() {
    if (!tvReady) return;
    var h = document.getElementById(window.__TV__.container);
    if (h && h.parentNode) h.parentNode.removeChild(h);
  }
  function clearSkeleton() {
    if (!chartEl) return;
    var sk = chartEl.querySelector(".skel");
    if (sk && sk.parentNode) sk.parentNode.removeChild(sk);
  }
  function decideTV() {
    if (tvDecided || !tvReady) return;
    if (tvConfirms()) {                       // TV actually painted -> it wins
      tvDecided = true; tvFailed = false;
      chartEl.style.display = "none";         // keep the fallback region collapsed
      return;
    }
    if (Date.now() >= tvDeadline) {           // window expired with no paint -> fallback wins
      tvDecided = true; tvFailed = true;
      destroyTV();                            // tear down so a late paint can't stack
      drawFallback();
      return;
    }
    setTimeout(decideTV, 500);
  }
  function tryTV() {
    if (tvDecided || !tvReady) return;
    var TV = window.TradingView && window.TradingView.widget;
    if (!TV) { if (Date.now() < tvDeadline) { setTimeout(tryTV, 350); } else { decideTV(); } return; }
    try {
      new TV({
        container: window.__TV__.container,
        symbol: window.__TV__.symbol,
        interval: "D", timezone: "Etc/UTC",
        theme: root.getAttribute("data-theme") === "light" ? "light" : "dark",
        style: 1, locale: "en", withdateranges: true, allow_symbol_change: false
      });
    } catch (e) { tvDecided = true; tvFailed = true; destroyTV(); drawFallback(); }
  }
  if (tvReady) { tryTV(); decideTV(); }
  function drawFallback() {
    if (!chartEl || typeof LightweightCharts === "undefined") return;
    clearSkeleton();                          // never leave the placeholder behind
    chartEl.style.display = "block";
    var init = window.__INIT__ && window.__INIT__.ohlcv;
    if (init && init.length) renderChart(init, SYM);
  }
  function renderChart(rows, sym) {
    if (!chartEl || !rows.length || typeof LightweightCharts === "undefined" || !tvFailed) return;
    if (chart) { try { chart.remove(); } catch (e) {} }
    chart = LightweightCharts.createChart(chartEl, { height: 380, layout: { background: { color: "transparent" }, textColor: getComputedStyle(root).getPropertyValue("--muted").trim() || "#7f8ea0" }, grid: { vertLines: { color: "rgba(127,142,160,.12)" }, horzLines: { color: "rgba(127,142,160,.12)" } }, timeScale: { borderColor: "#1b2735" }, rightPriceScale: { borderColor: "#1b2735" } });
    var cs = chart.addCandlestickSeries({ upColor: "#39d98a", downColor: "#ff6b6b", borderVisible: false, wickUpColor: "#39d98a", wickDownColor: "#ff6b6b" });
    cs.setData(rows.map(function (r) { return { time: String(r.date).slice(0, 10), open: r.open, high: r.high, low: r.low, close: r.close }; }));
    if (rows.some(function (r) { return r.volume; })) {
      var vs = chart.addHistogramSeries({ priceScaleId: "vol", color: "rgba(79,209,197,.35)" });
      chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
      vs.setData(rows.map(function (r) { return { time: String(r.date).slice(0, 10), value: r.volume || 0 }; }));
    }
    chart.timeScale().fitContent();
  }
  function setWindow(n) {
    var init = window.__INIT__ && window.__INIT__.ohlcv;
    if (init && n === 0) { renderChart(init, SYM); return; }
    fetch("/tick/" + encodeURIComponent(SYM) + "/ohlcv?limit=" + (n || 500), { headers: { accept: "application/json" } })
      .then(function (r) { return r.json(); }).then(function (d) { renderChart(d.rows || [], SYM); })
      .catch(function () {});
  }
  document.querySelectorAll("[data-win]").forEach(function (b) {
    b.addEventListener("click", function (ev) {
      ev.preventDefault();
      document.querySelectorAll("[data-win]").forEach(function (x) { x.classList.remove("on"); });
      b.classList.add("on");
      setWindow(parseInt(b.getAttribute("data-win"), 10));
    });
  });

  if (SYM) {
    loadDrivers(); loadFundamentals(); loadNews();
    // Default hide: if TV widget exists let it own the chart area; reveal the
    // self-hosted fallback only if TV fails (see the 5s watchdog above) or if
    // the symbol isn't mapped (tvReady false -> tvFailed already true).
    if (tvReady && chartEl) { chartEl.style.display = "none"; }
    var init = window.__INIT__ && window.__INIT__.ohlcv;
    if (init && init.length) renderChart(init, SYM);
    if (tvFailed && chartEl) { chartEl.style.display = "block"; }
  }
})();
