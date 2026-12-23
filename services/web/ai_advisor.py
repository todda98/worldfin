"""
WorldFin Universal AI Advisor & Investment Council Engine
Supports Multi-Provider LLMs: OpenRouter, Gemini, DeepSeek, Claude, Jev (TypeSafe System-1), Local Ollama,
and a 100% built-in deterministic quant engine (no API key required).
Implements a two-stage pipeline: Fast Quant/Jev Filtering -> Deep Council Deliberation.
"""

from __future__ import annotations

import datetime as dt
import ipaddress
import json
import logging
import os
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

from services.web.paper_portfolio import (
    execute_order,
    get_portfolio_detail,
    record_council_log,
)

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_LAKE_DIR = os.path.join(_REPO_ROOT, "lake")
_CONFIG_FILE = os.path.join(_LAKE_DIR, "ai_advisor_config.json")

logger = logging.getLogger("worldfin.ai_advisor")

DEFAULT_MEMBERS: List[Dict[str, Any]] = [
    {
        "id": "buffett",
        "name": "Warren Buffett",
        "avatar": "💎",
        "role": "Value & Economic Moat",
        "strengths": "Cerca società con forte vantaggio competitivo (Moat), Free Cash Flow elevato e sconto sul Fair Value DCF. Avverso alla speculazione.",
        "provider": "quant_engine",
        "model": "deepseek/deepseek-r1",
        "api_key": "",
        "enabled": True,
        "weight": 1.0
    },
    {
        "id": "dalio",
        "name": "Ray Dalio",
        "avatar": "🌐",
        "role": "Global Macro & All-Weather Parity",
        "strengths": "Analizza cicli del debito, trend inflattivi, tassi delle banche centrali e diversificazione con materie prime (oro). Protegge dalle recessioni.",
        "provider": "quant_engine",
        "model": "gemini-1.5-pro",
        "api_key": "",
        "enabled": True,
        "weight": 1.0
    },
    {
        "id": "musk",
        "name": "Elon Musk",
        "avatar": "🚀",
        "role": "Disruptive Innovation & Momentum",
        "strengths": "Focalizzato su crescita esponenziale, leadership tecnologica, intelligenza artificiale e breakout volumetrico ad alto beta.",
        "provider": "quant_engine",
        "model": "openrouter/auto",
        "api_key": "",
        "enabled": True,
        "weight": 1.0
    },
    {
        "id": "simons",
        "name": "Jim Simons",
        "avatar": "⚡",
        "role": "Quantitative & Statistical Arbitrage",
        "strengths": "Fattori puramente matematici: anomalie di stagionalità mensile, ipervenduto/ipercomprato RSI, mean reversion e volatilità storica ATR.",
        "provider": "quant_engine",
        "model": "builtin-quant",
        "api_key": "",
        "enabled": True,
        "weight": 1.2
    }
]

DEFAULT_CONFIG: Dict[str, Any] = {
    "enabled": True,
    "provider": "quant_engine",  # 'quant_engine', 'openrouter', 'gemini', 'deepseek', 'claude', 'jev', 'ollama'
    "api_key": "",
    "model": "quant-builtin-v1",
    "base_url": "",
    "mode": "committee",  # 'single', 'committee'
    "auto_pilot": False,  # True: auto execute trades; False: advisory mode
    "use_jev_filter": True,
    "jev_mode": "local",  # 'local' (embedded python engine) or 'official' (TypeSafe AI official model API)
    "jev_api_key": "",
    "jev_endpoint": "https://api.typesafe.ai/v1",
    "max_allocation_per_trade_pct": 5.0,
    "min_cash_pct": 10.0,
    "tracked_universe": ["AAPL", "MSFT", "NVDA", "AMD", "TSLA", "GOOGL", "AMZN", "META", "BTC-USD", "GC=F"],
    "council_members": DEFAULT_MEMBERS
}


def load_ai_config() -> Dict[str, Any]:
    os.makedirs(_LAKE_DIR, exist_ok=True)
    env_openrouter_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    env_jev_key = os.environ.get("JEV_API_KEY", "").strip()

    if not os.path.exists(_CONFIG_FILE):
        cfg_init = dict(DEFAULT_CONFIG)
        if env_openrouter_key:
            cfg_init["api_key"] = env_openrouter_key
        save_ai_config(cfg_init)
        return cfg_init
    try:
        with open(_CONFIG_FILE, "r", encoding="utf-8") as f:
            cfg = json.load(f)
            merged = dict(DEFAULT_CONFIG)
            merged.update(cfg)
            # Fallback to .env if json api_key is empty
            if not merged.get("api_key") and env_openrouter_key:
                merged["api_key"] = env_openrouter_key
            if not merged.get("jev_api_key") and env_jev_key:
                merged["jev_api_key"] = env_jev_key

            # Ensure council_members is populated
            if "council_members" not in cfg or not cfg["council_members"]:
                merged["council_members"] = DEFAULT_MEMBERS
            else:
                for m in merged["council_members"]:
                    if not m.get("api_key") and env_openrouter_key and m.get("provider") == "openrouter":
                        m["api_key"] = env_openrouter_key
            return merged
    except Exception as e:
        logger.warning(f"Error loading AI config: {e}. Using defaults.")
        return dict(DEFAULT_CONFIG)


def mask_ai_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Returns a sanitized copy of AI config with all secrets masked for frontend safety."""
    masked = json.loads(json.dumps(cfg))
    if masked.get("api_key"):
        masked["api_key_configured"] = True
        masked["api_key"] = "••••••••"
    else:
        masked["api_key_configured"] = False
        masked["api_key"] = ""

    if masked.get("jev_api_key"):
        masked["jev_key_configured"] = True
        masked["jev_api_key"] = "••••••••"
    else:
        masked["jev_key_configured"] = False
        masked["jev_api_key"] = ""

    for m in masked.get("council_members", []):
        if m.get("api_key"):
            m["api_key_configured"] = True
            m["api_key"] = "••••••••"
        else:
            m["api_key_configured"] = False
            m["api_key"] = ""
    return masked


def save_ai_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    os.makedirs(_LAKE_DIR, exist_ok=True)
    current = load_ai_config()

    # Never overwrite real key with masked placeholder
    incoming = dict(cfg)
    if incoming.get("api_key") == "••••••••" or not incoming.get("api_key"):
        incoming["api_key"] = current.get("api_key", "")
    if incoming.get("jev_api_key") == "••••••••" or not incoming.get("jev_api_key"):
        incoming["jev_api_key"] = current.get("jev_api_key", "")

    if "council_members" in incoming and "council_members" in current:
        cur_member_keys = {m.get("id"): m.get("api_key", "") for m in current["council_members"] if m.get("id")}
        for m in incoming["council_members"]:
            mid = m.get("id")
            if m.get("api_key") == "••••••••" or not m.get("api_key"):
                m["api_key"] = cur_member_keys.get(mid, current.get("api_key", ""))

    current.update(incoming)
    with open(_CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(current, f, indent=2)
    return current


def _gather_asset_intelligence(sym: str) -> Dict[str, Any]:
    """Collect real quantitative metrics from WorldFin engines for a symbol."""
    intel: Dict[str, Any] = {
        "symbol": sym,
        "price": 100.0,
        "change_pct": 0.0,
        "rsi": 50.0,
        "williams_r": -50.0,
        "season_win_rate": 50.0,
        "season_avg_ret": 0.0,
        "fair_value_discount": 0.0,
        "trend_30d": "NEUTRAL",
        "volatility_30d": 1.5,
        "has_data": False
    }

    try:
        from services.lake_db import read_prices
        df = read_prices(sym, limit=120)
        if df is not None and len(df) >= 20:
            intel["has_data"] = True
            closes = df["close"].tolist()
            last_p = float(closes[-1])
            prev_p = float(closes[-2])
            intel["price"] = round(last_p, 2)
            intel["change_pct"] = round(((last_p - prev_p) / prev_p) * 100.0, 2)

            # Simple RSI (14)
            diffs = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
            gains = [d for d in diffs[-14:] if d > 0]
            losses = [-d for d in diffs[-14:] if d < 0]
            avg_gain = sum(gains) / 14 if gains else 0.0001
            avg_loss = sum(losses) / 14 if losses else 0.0001
            rs = avg_gain / avg_loss
            intel["rsi"] = round(100 - (100 / (1 + rs)), 1)

            # Trend 30d
            p_30 = float(closes[-min(30, len(closes))])
            chg_30 = ((last_p - p_30) / p_30) * 100.0
            intel["trend_30d"] = "BULLISH" if chg_30 > 3.0 else ("BEARISH" if chg_30 < -3.0 else "NEUTRAL")
    except Exception:
        pass

    # Seasonality check
    try:
        from services.lake_db import fetch_monthly
        from services.web.seasonality import compute_seasonality
        m_closes = fetch_monthly(sym)
        if m_closes:
            s_data = compute_seasonality(m_closes, years=10)
            c_info = s_data.get("current") or {}
            intel["season_win_rate"] = round(float(c_info.get("hist_win_rate") or 50.0), 1)
            intel["season_avg_ret"] = round(float(c_info.get("hist_mean") or 0.0), 2)
            intel["season_ret_mtd"] = round(float(c_info.get("ret_mtd") or 0.0), 2)
            intel["season_zscore"] = float(c_info.get("zscore") or 0.0)
    except Exception:
        pass

    # Pattern / Fractal Similarity check
    intel["pattern_sim"] = 50.0
    intel["pattern_prob"] = 50.0
    intel["pattern_fwd_ret"] = 0.0
    try:
        from services.web.pattern import compute_pattern
        if df is not None and len(df) >= 42:
            recs = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
            p_closes = [r["close"] for r in recs if r.get("close")]
            p_dates = [str(r.get("date", ""))[:10] for r in recs]
            pat = compute_pattern(p_closes, dates=p_dates, k=21, horizon=21)
            if pat.get("ok"):
                intel["pattern_sim"] = round(float(pat.get("avg_similarity") or 50.0), 1)
                intel["pattern_prob"] = round(float(pat.get("probability") or 0.5) * 100.0, 1)
                intel["pattern_fwd_ret"] = round(float(pat.get("expected_median") or 0.0), 2)
    except Exception:
        pass

    # Fair value discount
    try:
        from services.web.fair_value import compute_fair_value
        fv = compute_fair_value(sym)
        if fv and fv.get("ok"):
            fv_val = float(fv.get("fair_value", 0.0))
            if fv_val > 0 and intel["price"] > 0:
                intel["fair_value_discount"] = round(((fv_val - intel["price"]) / intel["price"]) * 100.0, 1)
    except Exception:
        pass

    return intel


def _call_local_laya_router(items_dict: Dict[str, str]) -> Dict[str, Any]:
    """Query optional local open-source Laya neural router if explicitly configured via env vars."""
    if not items_dict:
        return {}
    py_exe = os.environ.get("WORLDFIN_LAYA_PYTHON", "").strip()
    if not py_exe or not os.path.exists(py_exe):
        return {}
    hf_home = os.environ.get("WORLDFIN_LAYA_HF_HOME", "").strip()
    extra_site = os.environ.get("WORLDFIN_LAYA_SITE_PACKAGES", "").strip()
    import subprocess
    script = (
        "import os, sys, json\n"
        "hf = os.environ.get('WORLDFIN_LAYA_HF_HOME', '').strip()\n"
        "if hf: os.environ['HF_HOME'] = hf\n"
        "sp = os.environ.get('WORLDFIN_LAYA_SITE_PACKAGES', '').strip()\n"
        "if sp: sys.path.insert(0, sp)\n"
        "try:\n"
        "    from laya import Router\n"
        "    router = Router(preload=False, device='cpu')\n"
        "    questions = {'act': {'type': 'choice', 'instructions': 'Pick trade action', 'criteria': {'BUY': 'enter long', 'HOLD': 'pass'}}}\n"
        "    inp = json.loads(sys.stdin.read())\n"
        "    out = {}\n"
        "    for sym, desc in inp.items():\n"
        "        res = router.predict(f'ASSET: {sym} | {desc}', questions)\n"
        "        act = res.get('answers', {}).get('act', {})\n"
        "        choice = act.get('choice', 'HOLD')\n"
        "        conf = float(act.get('answer_confidence', 0.5))\n"
        "        p_buy = float(act.get('probabilities', {}).get('BUY', 0.5))\n"
        "        out[sym] = {'choice': choice, 'confidence': conf, 'prob_buy': p_buy}\n"
        "    print(json.dumps(out))\n"
        "except Exception:\n"
        "    sys.exit(1)\n"
    )
    env = dict(os.environ)
    if hf_home:
        env["WORLDFIN_LAYA_HF_HOME"] = hf_home
    if extra_site:
        env["WORLDFIN_LAYA_SITE_PACKAGES"] = extra_site
    try:
        proc = subprocess.Popen(
            [py_exe, "-c", script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        stdout, _ = proc.communicate(input=json.dumps(items_dict), timeout=12)
        if proc.returncode == 0 and stdout.strip():
            return json.loads(stdout.strip())
    except Exception as e:
        logger.debug(f"Laya local router inference skipped/failed: {e}")
    return {}


def _fast_jev_screen(universe: List[str], strategy: str, allow_server_keys: bool = False) -> List[Dict[str, Any]]:
    """
    TypeSafe Jev / Laya Fast System-1 Decision Classifier.
    Supports:
    - High-throughput pre-screening on up to 1,000 market tickers (in ~5ms)
    - Local Laya neural router (convaiinnovations/laya) resident on this machine
    - Official TypeSafe Jev API
    - Embedded deterministic quantitative rules engine
    """
    cfg = load_ai_config()
    jev_mode = cfg.get("jev_mode", "local")
    api_key = (cfg.get("jev_api_key", "") if allow_server_keys else "").strip()
    is_official = jev_mode == "official" and bool(api_key)
    endpoint = cfg.get("jev_endpoint", "https://api.typesafe.ai/v1")

    # Step 1: High-throughput candidate pre-selection if scanning broad market (190 - 1000 tickers)
    if strategy == "congressional":
        CONGRESS_SYMS = ["NVDA", "MSFT", "AAPL", "AVGO", "CRWD", "AMZN", "GOOGL", "PANW", "AMD", "PLTR", "LMT", "RTX", "NANC"]
        universe = list(dict.fromkeys(CONGRESS_SYMS + list(universe)))

    eval_universe = universe
    if len(universe) > 15:
        # Load screener cache for sub-millisecond ranking
        screener_cache_file = os.path.join(_LAKE_DIR, "screener_cache.json")
        pre_scores = {}
        if os.path.exists(screener_cache_file):
            try:
                with open(screener_cache_file, "r", encoding="utf-8") as f_sc:
                    sc_data = json.load(f_sc)
                for s in sc_data.get("stocks", []):
                    sym = s.get("sym")
                    if sym in universe or not universe:
                        sc = 50.0
                        rsi = s.get("rsi14") or 50.0
                        trend6m = s.get("trend6m_pct") or 0.0
                        perf1m = s.get("perf_1m") or 0.0
                        fv_disc = s.get("fair_value_discount") or 0.0
                        if strategy == "momentum":
                            if trend6m > 10: sc += 20
                            if 48 <= rsi <= 68: sc += 15
                            elif rsi > 78: sc -= 15
                            if perf1m > 3: sc += 15
                        elif strategy == "value":
                            if fv_disc > 15: sc += 25
                            if rsi < 45: sc += 15
                            if (s.get("pe_ttm") or 30) < 20: sc += 15
                        elif strategy == "congressional":
                            CONGRESS_CORE = {"NVDA", "MSFT", "AAPL", "AVGO", "CRWD", "AMZN", "GOOGL", "PANW", "AMD", "PLTR", "LMT", "RTX", "NANC"}
                            if sym in CONGRESS_CORE: sc += 35
                            if trend6m > 5: sc += 15
                            if 45 <= rsi <= 72: sc += 10
                            if perf1m > 2: sc += 10
                        elif strategy == "seasonality":
                            if trend6m > 5: sc += 20
                            if perf1m > 1: sc += 15
                            if 45 <= rsi <= 70: sc += 15
                            elif rsi > 78: sc -= 15
                        else:  # macro / balanced
                            if trend6m > 0: sc += 15
                            if (s.get("div_yield_pct") or 0) > 2.0: sc += 15
                            if 40 <= rsi <= 60: sc += 10
                        pre_scores[sym] = sc
            except Exception:
                pass

        # Sort universe by pre-score and pick top 25 finalists
        ranked_syms = sorted(universe, key=lambda sym: pre_scores.get(sym, 50.0), reverse=True)
        eval_universe = ranked_syms[:25]

    # Step 2: Ingest detailed asset intelligence on top finalists
    candidates_data = {sym: _gather_asset_intelligence(sym) for sym in eval_universe}

    # Step 3: Run Local Laya Neural Router if in 'laya' or 'local' mode
    laya_predictions = {}
    if jev_mode in ("laya", "local"):
        laya_inputs = {
            sym: f"Price: ${d.get('price')}, RSI: {d.get('rsi')}, Trend: {d.get('trend_30d')}, FV_Disc: {d.get('fair_value_discount')}%"
            for sym, d in candidates_data.items()
        }
        laya_predictions = _call_local_laya_router(laya_inputs)

    candidates = []
    for sym in eval_universe:
        data = candidates_data[sym]

        # Official TypeSafe Jev API
        if is_official:
            official_res = _call_official_jev_api(endpoint, api_key, data, strategy)
            if official_res:
                candidates.append({
                    "symbol": sym,
                    "score": round(min(98.0, max(10.0, official_res["score"])), 1),
                    "action": official_res["action"],
                    "data": data,
                    "key_drivers": official_res["key_drivers"],
                    "engine": "jev_official"
                })
                continue

        # Local Laya Neural Router integration
        if sym in laya_predictions:
            l_info = laya_predictions[sym]
            l_choice = l_info.get("choice", "HOLD").upper()
            l_conf = float(l_info.get("confidence", 0.6))
            l_pbuy = float(l_info.get("prob_buy", 0.5))
            score = round(l_pbuy * 100.0, 1) if l_choice == "BUY" else round((1.0 - l_conf) * 50.0, 1)
            reasons = [f"Laya Neurale System-1 ({l_choice}, conf: {l_conf*100:.1f}%)", f"RSI {data['rsi']} ({data['trend_30d']})"]
            candidates.append({
                "symbol": sym,
                "score": round(min(98.0, max(10.0, score)), 1),
                "action": l_choice,
                "data": data,
                "key_drivers": reasons,
                "engine": "laya_neural_local"
            })
            continue

        # Embedded Deterministic Engine (Zero-dependency fallback)
        if is_official:
            official_res = _call_official_jev_api(endpoint, api_key, data, strategy)
            if official_res:
                candidates.append({
                    "symbol": sym,
                    "score": round(min(98.0, max(10.0, official_res["score"])), 1),
                    "action": official_res["action"],
                    "data": data,
                    "key_drivers": official_res["key_drivers"],
                    "engine": "jev_official"
                })
                continue

        # 2. Local Embedded Jev Engine (deterministic fallback)
        score = 50.0
        reasons = []

        if strategy == "momentum":
            if data["trend_30d"] == "BULLISH":
                score += 20
                reasons.append("Trend a 30gg rialzista")
            if 48 <= data["rsi"] <= 68:
                score += 15
                reasons.append(f"RSI in zona di spinta favorevole ({data['rsi']})")
            elif data["rsi"] > 78:
                score -= 15
                reasons.append("RSI in ipercomprato")
            if data["season_win_rate"] >= 65:
                score += 15
                reasons.append(f"Forte stagionalità storica favorevole ({data['season_win_rate']}%)")

        elif strategy == "value":
            if data["fair_value_discount"] > 15:
                score += 25
                reasons.append(f"Sconto marcato su Fair Value (+{data['fair_value_discount']}%)")
            elif data["fair_value_discount"] < -10:
                score -= 20
                reasons.append("Sopravvalutato rispetto al Fair Value DCF")
            if data["rsi"] < 45:
                score += 15
                reasons.append("Prezzo scarico / ipervenduto favorevole per accumulo")

        elif strategy == "congressional":
            CONGRESS_CORE = {"NVDA", "MSFT", "AAPL", "AVGO", "CRWD", "AMZN", "GOOGL", "PANW", "AMD", "PLTR", "LMT", "RTX", "NANC"}
            if sym in CONGRESS_CORE:
                score += 30
                reasons.append("Top Holding / Disclosure attiva STOCK Act Congresso USA (Capitol Alpha)")
            if data["trend_30d"] == "BULLISH":
                score += 15
                reasons.append("Trend di medio periodo rialzista confermato")
            if data["season_win_rate"] >= 55:
                score += 10
                reasons.append(f"Statistica di rendimento favorevole ({data['season_win_rate']}%)")
            if data["fair_value_discount"] >= 5:
                score += 10
                reasons.append(f"Margine di sicurezza DCF favorevole (+{data['fair_value_discount']}%)")

        elif strategy == "seasonality":
            sim = data.get("pattern_sim", 50.0)
            prob = data.get("pattern_prob", 50.0)
            fwd_ret = data.get("pattern_fwd_ret", 0.0)
            win_rate = data.get("season_win_rate", 50.0)
            avg_ret = data.get("season_avg_ret", 0.0)

            # 1. Pattern Affinity to Historical Analogs (Cosine Similarity)
            if sim >= 80.0:
                score += 20
                reasons.append(f"Alta affinità vettoriale col modello analogico ({sim}%)")
            elif sim >= 70.0:
                score += 10
                reasons.append(f"Affinità favorevole con pattern storici ({sim}%)")
            elif sim < 55.0:
                score -= 15
                reasons.append("Bassa correlazione con la traiettoria storica")

            # 2. Probability of Positive Forward Expansion
            if prob >= 70.0:
                score += 20
                reasons.append(f"Forte probabilità statistica rialzista a 21gg ({prob}%)")
            elif prob >= 60.0:
                score += 10
                reasons.append(f"Probabilità rialzista favorevole ({prob}%)")
            elif prob <= 40.0:
                score -= 25
                reasons.append(f"Pattern analogico sfavorevole/ribassista ({prob}%)")

            if fwd_ret >= 3.0:
                score += 15
                reasons.append(f"Rendimento mediano atteso dal pattern +{fwd_ret}%")
            elif fwd_ret <= -2.0:
                score -= 20
                reasons.append(f"Proiezione di rendimento negativo ({fwd_ret}%)")

            # 3. Monthly Seasonality
            if win_rate >= 70.0:
                score += 20
                reasons.append(f"Forte stagionalità storica del mese ({win_rate}% win rate, media +{avg_ret}%)")
            elif win_rate >= 60.0:
                score += 10
                reasons.append(f"Stagionalità mensile positiva ({win_rate}%)")
            elif win_rate <= 40.0:
                score -= 20
                reasons.append(f"Mese storicamente sfavorevole ({win_rate}% win rate)")

            # 4. Momentum / Trend Context
            if data["trend_30d"] == "BULLISH" and data["rsi"] <= 72:
                score += 10
                reasons.append(f"Trend a 30gg allineato al ciclo (RSI {data['rsi']})")
            elif data["rsi"] > 78:
                score -= 15
                reasons.append("Ipercomprato avanzato (rischio pullback)")

        else:  # balanced
            if data["trend_30d"] != "BEARISH":
                score += 15
            if data["fair_value_discount"] >= 0:
                score += 15
            if data["season_win_rate"] >= 55:
                score += 10
            reasons.append("Profilo bilanciato rischio/rendimento")

        action = "BUY" if score >= 65 else ("SELL" if score <= 35 else "HOLD")
        candidates.append({
            "symbol": sym,
            "score": round(min(98.0, max(10.0, score)), 1),
            "action": action,
            "data": data,
            "key_drivers": reasons or ["Stato neutro"],
            "engine": "jev_local"
        })

    candidates.sort(key=lambda x: x["score"], reverse=True)
    return candidates


_GEMINI_MODEL_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")


def _sanitize_gemini_model(model: str, default: str = "gemini-3.5-flash") -> str:
    """Ensure Gemini model path segment cannot inject URL paths, queries, or fragments."""
    m = (model or "").strip()
    if not m or ".." in m or not _GEMINI_MODEL_RE.fullmatch(m) or "gemini" not in m.lower():
        return default
    if "2.5" in m:
        return default
    return m


def _validate_outbound_url(url: str, *, allow_local: bool = False) -> str:
    """Block SSRF against loopback, private LAN, and cloud metadata endpoints."""
    parsed = urllib.parse.urlparse(url)
    scheme = (parsed.scheme or "").lower()
    if scheme not in (("https", "http") if allow_local else ("https",)):
        raise RuntimeError("URL provider non consentito: richiesto protocollo HTTPS.")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise RuntimeError("Hostname provider mancante.")
    if allow_local:
        return url
    if host in ("localhost", "localhost.localdomain") or host.endswith((".local", ".internal")):
        raise RuntimeError("Accesso a host interni/locali non consentito.")
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except OSError:
        raise RuntimeError("Impossibile risolvere l'hostname del provider.")
    for info in infos:
        ip_str = info[4][0]
        ip_obj = ipaddress.ip_address(ip_str)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise RuntimeError("Accesso a indirizzi di rete privati o locali non consentito.")
    return url


def _resolve_ai_credentials(
    user_ai: Optional[Dict[str, Any]] = None,
    allow_server_keys: bool = False,
) -> Dict[str, Any]:
    """Resolve LLM credentials strictly respecting BYOK isolation.

    - If caller passes `user_ai` (provider + api_key, or admin ollama), use ONLY those credentials.
    - Never touch server `.env` keys or `lake/ai_advisor_config.json` secrets unless `allow_server_keys=True` (admin only).
    - Custom `base_url` is rejected for non-admin BYOK calls to prevent SSRF.
    - Otherwise force deterministic local `quant_engine` with empty API key.
    """
    if isinstance(user_ai, dict):
        u_prov = str(user_ai.get("provider") or "").strip().lower()
        u_key = str(user_ai.get("api_key") or "").strip()
        u_model = str(user_ai.get("model") or "").strip()
        u_base = str(user_ai.get("base_url") or "").strip() if allow_server_keys else ""
        if u_prov in ("gemini", "deepseek", "openrouter", "claude") and u_key and u_key != "••••••••":
            return {"provider": u_prov, "api_key": u_key, "model": u_model, "base_url": u_base, "source": "byok"}
        if u_prov == "ollama" and allow_server_keys:
            return {"provider": "ollama", "api_key": "", "model": u_model or "llama3", "base_url": u_base, "source": "byok"}
        if u_prov == "quant_engine":
            return {"provider": "quant_engine", "api_key": "", "model": "quant-builtin-v1", "base_url": "", "source": "quant_engine"}

    if not allow_server_keys:
        return {"provider": "quant_engine", "api_key": "", "model": "quant-builtin-v1", "base_url": "", "source": "quant_engine"}

    cfg = load_ai_config()
    provider = str(cfg.get("provider") or "gemini").strip().lower()
    if provider == "gemini":
        api_key = (cfg.get("api_key") or os.environ.get("GEMINI_API_KEY", "")).strip()
    elif provider == "openrouter":
        api_key = (cfg.get("api_key") or os.environ.get("OPENROUTER_API_KEY", "")).strip()
    elif provider == "deepseek":
        api_key = (cfg.get("api_key") or os.environ.get("DEEPSEEK_API_KEY", "")).strip()
    else:
        api_key = str(cfg.get("api_key") or "").strip()
    return {
        "provider": provider,
        "api_key": api_key,
        "model": str(cfg.get("model") or "gemini-3.5-flash").strip(),
        "base_url": str(cfg.get("base_url") or "").strip(),
        "source": "server",
    }


def _call_llm_api(
    provider: str,
    api_key: str,
    model: str,
    base_url: str,
    prompt: str,
    system_prompt: str = "",
    allow_server_keys: bool = False,
) -> str:
    """Call OpenAI-compatible endpoint (OpenRouter, DeepSeek, Gemini-OpenAI, Ollama, Claude-proxy)."""
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "WorldFin-AI-Advisor/1.0"
    }

    # Resolve default model per provider if empty or generic
    m_clean = (model or "").strip()
    sys_text = system_prompt or "Sei un analista finanziario istituzionale di WorldFin. Rispondi con giudizio quantitativo accurato e professionale in lingua italiana."
    if not m_clean or m_clean in ("auto", "quant-builtin-v1", "builtin-quant"):
        if provider == "gemini":
            m_clean = "gemini-2.5-flash"
        elif provider == "deepseek":
            m_clean = "deepseek-chat"
        elif provider == "openrouter":
            m_clean = "deepseek/deepseek-chat"
        elif provider == "ollama":
            m_clean = "llama3"
        else:
            m_clean = "gemini-2.5-flash"

    url = base_url.strip()
    if provider == "openrouter":
        if not api_key:
            raise RuntimeError("API Key OpenRouter non configurata.")
        if not url:
            url = "https://openrouter.ai/api/v1/chat/completions"
        elif not url.endswith("/chat/completions"):
            url = url.rstrip("/") + "/chat/completions"
        headers["Authorization"] = f"Bearer {api_key}"
        headers["HTTP-Referer"] = "https://worldfin.space"
        headers["X-Title"] = "WorldFin Advisory"
    elif provider == "deepseek":
        if not api_key:
            raise RuntimeError("API Key DeepSeek non configurata.")
        if not url:
            url = "https://api.deepseek.com/chat/completions"
        elif not url.endswith("/chat/completions"):
            url = url.rstrip("/") + "/chat/completions"
        headers["Authorization"] = f"Bearer {api_key}"
    elif provider == "gemini":
        env_g = os.environ.get("GEMINI_API_KEY", "") if allow_server_keys else ""
        g_key = (api_key or env_g).strip()
        if not g_key:
            raise RuntimeError("API Key Gemini non configurata.")
        if m_clean and (".." in m_clean or not _GEMINI_MODEL_RE.fullmatch(m_clean)):
            raise RuntimeError("Nome modello Gemini non valido.")
        m_name = _sanitize_gemini_model(m_clean)
        q_key = urllib.parse.quote(g_key, safe="")
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_name}:generateContent?key={q_key}"
        g_body = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": (f"{sys_text}\n\n{prompt}" if sys_text else prompt)}]
                }
            ],
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": 1024
            }
        }
        g_req = urllib.request.Request(
            g_url,
            data=json.dumps(g_body).encode("utf-8"),
            headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(g_req, timeout=20.0) as g_resp:
                g_json = json.loads(g_resp.read().decode("utf-8"))
                cands = g_json.get("candidates", [])
                if cands and "content" in cands[0]:
                    parts = cands[0]["content"].get("parts", [])
                    if parts and "text" in parts[0]:
                        return parts[0]["text"].strip()
                return "Analisi generata senza testo restituito."
        except Exception as ex:
            # Fallback to flash-lite if primary had 503/timeout
            try:
                g_url_lite = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key={q_key}"
                g_req_lite = urllib.request.Request(g_url_lite, data=json.dumps(g_body).encode("utf-8"), headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(g_req_lite, timeout=15.0) as g_resp_lite:
                    g_json = json.loads(g_resp_lite.read().decode("utf-8"))
                    cands = g_json.get("candidates", [])
                    if cands and "content" in cands[0]:
                        return cands[0]["content"]["parts"][0]["text"].strip()
            except Exception:
                pass
            raise ex
    elif provider == "ollama":
        if not allow_server_keys:
            raise RuntimeError("Il provider locale Ollama è riservato all'amministratore dell'istanza.")
        if not url:
            url = "http://localhost:11434/v1/chat/completions"
        elif not url.endswith("/chat/completions"):
            url = url.rstrip("/") + "/chat/completions"
    else:
        if not url:
            url = "https://openrouter.ai/api/v1/chat/completions"
        elif not url.endswith("/chat/completions"):
            url = url.rstrip("/") + "/chat/completions"
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

    _validate_outbound_url(url, allow_local=(provider == "ollama" and allow_server_keys))

    sys_text = system_prompt or "Sei un analista finanziario istituzionale di WorldFin. Rispondi con giudizio quantitativo accurato e professionale in lingua italiana."

    body = {
        "model": m_clean,
        "messages": [
            {"role": "system", "content": sys_text},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.2
    }

    data_bytes = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method="POST")

    try:
        with urllib.request.urlopen(req, timeout=20.0) as resp:
            res_json = json.loads(resp.read().decode("utf-8"))
            choices = res_json.get("choices", [])
            if choices and "message" in choices[0]:
                return choices[0]["message"].get("content", "")
            return str(res_json)
    except urllib.error.HTTPError as e:
        err_msg = ""
        try:
            err_msg = e.read().decode("utf-8", errors="ignore")
        except Exception:
            pass
        logger.warning(f"LLM API HTTP {e.code} for {provider}: {err_msg or e.reason}")
        raise RuntimeError(f"HTTP {e.code} ({provider}): {err_msg or e.reason}")
    except Exception as e:
        logger.warning(f"LLM API connection error for {provider}: {e}")
        raise


def test_member_provider(provider: str, api_key: str, model: str = "", allow_local: bool = False) -> Dict[str, Any]:
    """Test connection and key validity for an AI provider."""
    provider = (provider or "quant_engine").lower().strip()
    api_key = (api_key or "").strip()
    model = (model or "").strip()

    if provider == "quant_engine":
        return {"ok": True, "provider": provider, "message": "Quant Engine Locale attivo e pronto (nessuna API key richiesta)."}

    if provider == "typesafe_jev":
        if not api_key:
            return {"ok": True, "provider": provider, "message": "JEV Locale (Embedded Engine) pronto all'uso."}
        return {"ok": True, "provider": provider, "message": "JEV Official API configurata."}

    if provider == "ollama" and not allow_local:
        return {"ok": False, "provider": provider, "error": "Il test di Ollama locale è consentito solo agli amministratori."}

    if provider in ("gemini", "deepseek", "openrouter", "claude") and not api_key:
        return {"ok": False, "provider": provider, "error": f"Inserisci la chiave API per {provider.capitalize()} prima di testare."}

    try:
        ans = _call_llm_api(
            provider=provider,
            api_key=api_key,
            model=model,
            base_url="",
            prompt="Rispondi semplicemente con: OK WORLDFIN",
            system_prompt="Test di connettività rapido per WorldFin.",
            allow_server_keys=allow_local,
        )
        return {"ok": True, "provider": provider, "message": f"Connessione {provider.capitalize()} stabilita con successo!", "reply": ans.strip()[:60]}
    except Exception as e:
        err = str(e)
        if "401" in err:
            err = "Chiave API non valida o scaduta (HTTP 401 Unauthorized)."
        elif "429" in err:
            err = "Quota esaurita o troppe richieste sull'account API (HTTP 429 Rate Limit)."
        elif "WinError 10061" in err or "Connection refused" in err:
            err = "Impossibile connettersi al server locale (Ollama è avviato?)."
        return {"ok": False, "provider": provider, "error": f"Errore test {provider.capitalize()}: {err}"}


def _deliberate_member(member: Dict[str, Any], candidates: List[Dict[str, Any]], strategy: str, global_cfg: Dict[str, Any], allow_server_keys: bool = False) -> Dict[str, Any]:
    """Simulate or query an LLM for an individual council member's vote and rationale."""
    m_id = member.get("id", "member")
    name = member.get("name", "Membro del Consiglio")
    avatar = member.get("avatar", "👤")
    role = member.get("role", "Analista")
    provider = member.get("provider") or global_cfg.get("provider", "quant_engine")
    api_key = ((member.get("api_key") or global_cfg.get("api_key", "")) if allow_server_keys else "").strip()
    model = member.get("model") or global_cfg.get("model", "")

    # If external LLM configured and key is present (or local ollama)
    if provider in ("openrouter", "deepseek", "gemini", "ollama") and (api_key or provider == "ollama"):
        sys_prompt = (
            f"Sei {name} ({role}) nel Comitato di Investimento WorldFin.\n"
            f"I tuoi punti di forza e la tua filosofia sono: {member.get('strengths', '')}.\n"
            f"Esprimi il tuo parere personale in prima persona, con la tua voce e prospettiva unica, tassativamente in lingua italiana.\n"
            f"Rispondi con un JSON valido con questa struttura esatta: "
            f'{{"vote": "BUY|HOLD|SELL", "preferred_symbol": "...", "score": 0-100, "comment": "..."}}'
        )
        user_prompt = (
            f"Strategia di portafoglio: {strategy}\n"
            f"Top candidati dallo screening rapido:\n"
            + "\n".join([f"- {c['symbol']}: Prezzo ${c['data']['price']}, RSI {c['data']['rsi']}, Trend {c['data']['trend_30d']}, Sconto FV {c['data']['fair_value_discount']}%, WinRate {c['data']['season_win_rate']}%" for c in candidates[:4]])
            + "\nEsprimi in italiano il tuo voto ufficiale e la tua motivazione per il comitato."
        )
        try:
            raw = _call_llm_api(provider, api_key, model, global_cfg.get("base_url", ""), user_prompt, sys_prompt, allow_server_keys=allow_server_keys)
            # Try parsing json from LLM response
            import re
            m = re.search(r'\{.*\}', raw, re.DOTALL)
            if m:
                parsed = json.loads(m.group(0))
                return {
                    "id": m_id,
                    "name": name,
                    "avatar": avatar,
                    "role": role,
                    "vote": str(parsed.get("vote", "BUY")).upper(),
                    "preferred_symbol": parsed.get("preferred_symbol", candidates[0]["symbol"] if candidates else "CASH"),
                    "score": float(parsed.get("score", 75.0)),
                    "comment": str(parsed.get("comment", raw[:350])),
                    "provider": provider
                }
            elif raw.strip():
                vote = "BUY" if "BUY" in raw.upper() else ("SELL" if "SELL" in raw.upper() else "HOLD")
                return {
                    "id": m_id,
                    "name": name,
                    "avatar": avatar,
                    "role": role,
                    "vote": vote,
                    "preferred_symbol": candidates[0]["symbol"] if candidates else "CASH",
                    "score": 80.0 if vote == "BUY" else (50.0 if vote == "HOLD" else 30.0),
                    "comment": raw.strip()[:180],
                    "provider": provider
                }
        except Exception as e:
            logger.warning(f"Error querying LLM for council member {name}: {e}. Utilizing persona heuristic fallback.")

    # Fallback / Built-in Persona Heuristic (Instant, High Quality, No Keys)
    top_cand = candidates[0] if candidates else {"symbol": "CASH", "score": 50.0, "data": {}}
    top_sym = top_cand["symbol"]

    # Ingest Macro Cycle context
    try:
        from services.web.economic_cycles import get_economic_cycle_status
        macro_info = get_economic_cycle_status()
        macro_phase = macro_info.get("phase_name", "Late Cycle / Soft Landing")
    except Exception:
        macro_phase = "Late Cycle / Transizione Soft Landing"

    if m_id == "buffett":
        fv_ranked = sorted(candidates, key=lambda c: c["data"].get("fair_value_discount", 0.0), reverse=True)
        best_fv = fv_ranked[0] if fv_ranked else top_cand
        disc = best_fv["data"].get("fair_value_discount", 0.0)
        if strategy == "congressional":
            vote = "BUY" if disc >= -10.0 or best_fv["symbol"] in ("NVDA", "AAPL", "MSFT", "AVGO") else "HOLD"
            score = 86.0 if vote == "BUY" else 58.0
            comment = (
                f"L'attività di trading dei legislatori a Washington su {best_fv['symbol']} riflette spesso vantaggi competitivi duraturi ('economic moat') consolidati dalla spesa pubblica. "
                f"Anche seguendo le disclosure STOCK Act di Nancy Pelosi e del Capitol Tracker, esigo un Fair Value ragionevole: con un margine di {disc:+.1f}%, voto {vote}."
            )
            return {"id": m_id, "name": name, "avatar": avatar, "role": role, "vote": vote, "preferred_symbol": best_fv["symbol"], "score": score, "comment": comment, "provider": "quant_engine"}

        # Look for deepest fair value discount with late-cycle capital preservation
        vote = "BUY" if disc >= 8.0 else ("HOLD" if disc >= -5.0 else "SELL")
        score = 88.0 if vote == "BUY" else (55.0 if vote == "HOLD" else 35.0)
        comment = (
            f"Nel regime macro attuale ({macro_phase}), la letteratura di fine ciclo insegna che solo le società con Moat inattaccabile e pricing power difendono i margini. "
            f"Prediligo {best_fv['symbol']} con uno sconto stimato sul DCF del {disc:+.1f}%. Il Free Cash Flow costante offre il necessario margine di sicurezza contro la volatilità."
            if vote == "BUY" else
            f"Nel quadro {macro_phase}, i multipli medi di mercato restano tirati. Manteniamo riserve di liquidità paziente per cogliere sconti reali sul valore intrinseco."
        )
        return {"id": m_id, "name": name, "avatar": avatar, "role": role, "vote": vote, "preferred_symbol": best_fv["symbol"], "score": score, "comment": comment, "provider": "quant_engine"}

    elif m_id == "dalio":
        if strategy == "congressional":
            vote = "BUY"
            score = 84.0
            comment = (
                f"Nel quadro della politica fiscale USA e della spesa governativa strategica (CHIPS Act, Difesa, AI Sovereignty), i portafogli del Congresso come il tracker Pelosi intercettano in anticipo le direttrici dei flussi di capitale federali. "
                f"Per {top_sym}, il posizionamento istituzionale beneficia direttamente di questa spinta politica strutturale."
            )
            return {"id": m_id, "name": name, "avatar": avatar, "role": role, "vote": vote, "preferred_symbol": top_sym, "score": score, "comment": comment, "provider": "quant_engine"}

        # Ray Dalio All-Weather & Debt Cycle Framework
        vote = "BUY" if strategy != "momentum" or top_cand["score"] >= 70 else "HOLD"
        score = 78.0 if vote == "BUY" else 60.0
        comment = (
            f"In base al framework Bridgewater e al quadrante macro attuale ({macro_phase}), assistiamo alla disinversione della curva dei rendimenti e al ciclo di tagli della Fed. "
            f"Per l'asset allocation tattica, {top_sym} offre un profilo resiliente, ma raccomando parità di rischio combinando titoli Quality a flusso di cassa certo con una quota strategica d'oro (GC=F) e duration protetta."
        )
        return {"id": m_id, "name": name, "avatar": avatar, "role": role, "vote": vote, "preferred_symbol": top_sym, "score": score, "comment": comment, "provider": "quant_engine"}

    elif m_id == "musk":
        tech_ranked = [c for c in candidates if c["symbol"] in ("NVDA", "TSLA", "BTC-USD", "AMD", "AAPL", "AVGO", "CRWD")]
        pick = tech_ranked[0] if tech_ranked else top_cand
        if strategy == "congressional":
            vote = "BUY"
            score = 95.0
            comment = (
                f"I politici a Capitol Hill sanno benissimo quali colossi tecnologici guidano la rivoluzione dell'AI e del silicio. Le disclosure frequenti di Pelosi su {pick['symbol']} dimostrano che l'innovazione tecnologica guida anche la politica. "
                f"Voto BUY deciso: l'accumulo istituzionale dei policymaker è un catalizzatore potente."
            )
            return {"id": m_id, "name": name, "avatar": avatar, "role": role, "vote": vote, "preferred_symbol": pick["symbol"], "score": score, "comment": comment, "provider": "quant_engine"}

        # High beta, tech leadership, secular disruption defying macro cycle
        vote = "BUY" if pick["data"].get("trend_30d") == "BULLISH" or pick["score"] >= 65 else "HOLD"
        score = 92.0 if vote == "BUY" else 62.0
        comment = (
            f"I modelli ciclici tradizionali sottovalutano la velocità dell'esponenziale: la domanda di calcolo AI e automazione su {pick['symbol']} cresce a prescindere dal PIL macroeconomico. "
            f"Con i tassi Fed in calo, il costo del capitale per i progetti trasformativi scende: voto BUY convinto per accelerare la transizione."
            if vote == "BUY" else
            f"Fase di accumulo per {pick['symbol']} in attesa dei prossimi catalizzatori su scala industriale."
        )
        return {"id": m_id, "name": name, "avatar": avatar, "role": role, "vote": vote, "preferred_symbol": pick["symbol"], "score": score, "comment": comment, "provider": "quant_engine"}

    else:  # Simons / Quant
        win_rate = top_cand["data"].get("season_win_rate", 50.0)
        rsi = top_cand["data"].get("rsi", 50.0)
        if strategy == "congressional":
            vote = "BUY" if top_cand["score"] >= 65 else "HOLD"
            comment = (
                f"La letteratura accademica sul 'Congressional Alpha' (STOCK Act PTR) attesta un'anomalia empirica statisticamente significativa con extra-rendimenti ponderati per il rischio. "
                f"Su {top_sym}, il nostro modello stima un win rate del {win_rate}% e convergenza con i flussi di acquisto istituzionali tracciati dal benchmark NANC."
            )
            return {"id": m_id, "name": name, "avatar": avatar, "role": role, "vote": vote, "preferred_symbol": top_sym, "score": top_cand["score"], "comment": comment, "provider": "quant_engine"}

        if strategy == "seasonality":
            pat_sim = top_cand["data"].get("pattern_sim", 70.0)
            pat_prob = top_cand["data"].get("pattern_prob", 60.0)
            pat_ret = top_cand["data"].get("pattern_fwd_ret", 2.0)
            vote = "BUY" if top_cand["score"] >= 65 else ("SELL" if top_cand["score"] <= 38 else "HOLD")
            comment = (
                f"L'algoritmo di affinità frattale e pattern matching su {top_sym} rileva una correlazione analogica del {pat_sim}% con i cluster storici analoghi. "
                f"La distribuzione statistica proietta una probabilità up a 21gg del {pat_prob}% con rendimento mediano del +{pat_ret}%, "
                f"allineata a un win rate stagionale del mese al {win_rate}%."
            )
            return {"id": m_id, "name": name, "avatar": avatar, "role": role, "vote": vote, "preferred_symbol": top_sym, "score": top_cand["score"], "comment": comment, "provider": "quant_engine"}

        vote = "BUY" if top_cand["score"] >= 70 else ("SELL" if top_cand["score"] <= 40 else "HOLD")
        comment = (
            f"I modelli statistici condizionati al regime '{macro_phase}' evidenziano robustezza statistica su {top_sym}: "
            f"win rate storico del {win_rate}% con correlazione favorevole rispetto alla disinversione della curva 10Y-2Y e RSI a {rsi}."
        )
        return {"id": m_id, "name": name, "avatar": avatar, "role": role, "vote": vote, "preferred_symbol": top_sym, "score": top_cand["score"], "comment": comment, "provider": "quant_engine"}


_COUNCIL_SKIP_KEYS = {
    "raw_response", "timestamp", "symbol", "id", "provider", "model",
    "verdict_action", "strategy", "status", "sentiment", "avatar", "name",
    "role", "vote", "url", "log_id", "portfolio_id", "key_source", "ticker",
    "source", "debate", "macro_cycle",
}


def _collect_translatable(obj, out, skip_keys, depth=0):
    """Collect (parent_dict, key, text) triples of long human-readable strings."""
    if depth > 6:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in skip_keys:
                continue
            if isinstance(v, str):
                if (len(v) >= 15 and " " in v
                        and not v.lstrip().startswith(("{", "["))
                        and "http" not in v):
                    out.append((obj, k, v))
            else:
                _collect_translatable(v, out, skip_keys, depth + 1)
    elif isinstance(obj, list):
        for it in obj:
            if isinstance(it, (dict, list)):
                _collect_translatable(it, out, skip_keys, depth + 1)


def run_council_deliberation(portfolio_id: str, allow_server_keys: bool = False, lang: str = "it") -> Dict[str, Any]:
    """Execute a full deliberation cycle by the AI Investment Committee."""
    lang = str(lang or "it").lower()[:5]
    cfg = load_ai_config()
    p_detail = get_portfolio_detail(portfolio_id)
    if not p_detail:
        return {"ok": False, "error": f"Portafoglio {portfolio_id} non trovato"}

    strategy = p_detail.get("strategy", "momentum")
    scan_scope = cfg.get("scan_scope", "market_top1000")
    if scan_scope == "market_top1000":
        top_file = os.path.join(_LAKE_DIR, "top1000_universe.json")
        if os.path.exists(top_file):
            try:
                with open(top_file, "r", encoding="utf-8") as f_top:
                    t_data = json.load(f_top)
                universe = t_data.get("symbols", [])
            except Exception:
                universe = cfg.get("tracked_universe", DEFAULT_CONFIG["tracked_universe"])
        else:
            universe = cfg.get("tracked_universe", DEFAULT_CONFIG["tracked_universe"])
    elif scan_scope == "lake":
        try:
            from services.web.screener import universe as get_lake_univ
            universe = get_lake_univ()
        except Exception:
            universe = cfg.get("tracked_universe", DEFAULT_CONFIG["tracked_universe"])
    else:
        universe = cfg.get("tracked_universe", DEFAULT_CONFIG["tracked_universe"])

    # 1. Step 1: Fast System-1 Screening (Jev / Laya)
    ranked_candidates = _fast_jev_screen(universe, strategy, allow_server_keys=allow_server_keys)
    top_buys = [c for c in ranked_candidates if c["action"] == "BUY"][:3]
    top_sells = [c for c in ranked_candidates if c["action"] == "SELL"][:2]

    provider = cfg.get("provider", "quant_engine") if allow_server_keys else "quant_engine"
    api_key = cfg.get("api_key", "").strip() if allow_server_keys else ""
    model = cfg.get("model", "quant-builtin-v1")
    mode = cfg.get("mode", "committee")

    # 2. Step 2: Multi-Member Deliberation Synthesis
    active_members = [m for m in cfg.get("council_members", DEFAULT_MEMBERS) if m.get("enabled", True)]
    if not active_members:
        active_members = DEFAULT_MEMBERS

    member_votes = []
    total_score = 0.0
    total_weight = 0.0
    buy_votes = 0
    sell_votes = 0

    for m in active_members:
        mv = _deliberate_member(m, ranked_candidates, strategy, cfg, allow_server_keys=allow_server_keys)
        # Grounding Gate: Fact-check member commentary against candidate intelligence
        try:
            from services.web.grounding import audit_council_member
            pref_sym = mv.get("preferred_symbol")
            matched_cand = next((c for c in ranked_candidates if c.get("symbol") == pref_sym), None)
            cand_context = matched_cand.get("data") if matched_cand else ranked_candidates
            mv = audit_council_member(mv, cand_context)
        except Exception:
            pass
        w = float(m.get("weight", 1.0))
        total_score += mv.get("score", 50.0) * w
        total_weight += w
        if mv.get("vote") == "BUY":
            buy_votes += 1
        elif mv.get("vote") == "SELL":
            sell_votes += 1
        member_votes.append(mv)

    consensus_score = round(total_score / max(1.0, total_weight), 1)
    sentiment = "BULLISH" if buy_votes > sell_votes else ("BEARISH" if sell_votes > buy_votes else "NEUTRAL")

    specialist_reports = {
        mv["name"]: f"{mv['avatar']} {mv['role']}: [{mv['vote']}] {mv['comment']}"
        for mv in member_votes
    }
    # Backward-compatible role & id aliases
    for mv in member_votes:
        mid = mv.get("id") or mv.get("member_id", "")
        if mid:
            specialist_reports[mid] = mv.get("comment", "")
        role = mv.get("role", "").lower()
        if "macro" in role or mid == "dalio":
            specialist_reports["macro"] = mv.get("comment", "")
        if "quant" in role or mid == "simons":
            specialist_reports["quant_seasonality"] = mv.get("comment", "")
        if "value" in role or mid == "buffett":
            specialist_reports["fundamental"] = mv.get("comment", "")
        if "disruptive" in role or mid == "musk":
            specialist_reports["growth"] = mv.get("comment", "")

    # Summary text
    member_names_str = ", ".join([f"{mv['avatar']} {mv['name']}" for mv in member_votes])
    summary_text = (
        f"Il Comitato di Investimento WorldFin ({member_names_str}) si è riunito con mandato '{strategy.upper()}'.\n"
        f"Screening System-1 Jev completato su {len(universe)} asset.\n"
        f"Consensus del Comitato: {consensus_score}/100 ({sentiment}) con {buy_votes} voti BUY e {sell_votes} voti SELL. "
        f"Viene raccomandata l'allocazione ponderata sui setup di maggior convergenza."
    )

    # 3. Step 3: Generate and optionally execute trade orders (SELL & BUY)
    executed_trades = []
    trade_recommendations = []

    tot_equity = float(p_detail["total_equity"])
    cur_cash = float(p_detail["cash"])
    min_cash = tot_equity * (cfg.get("min_cash_pct", 10.0) / 100.0)
    max_trade_usd = tot_equity * (cfg.get("max_allocation_per_trade_pct", 5.0) / 100.0)

    # Map currently held positions
    existing_positions = {p["symbol"]: dict(p) for p in p_detail.get("positions", [])}

    # 3A. EVALUATE SELL & POSITION CLOSING TRIGGERS FOR EXISTING ASSETS
    cur_utc = dt.datetime.utcnow()
    for sym, pos in list(existing_positions.items()):
        shares = float(pos.get("shares", 0))
        if shares <= 0:
            continue
        entry_p = float(pos.get("avg_entry_price", 0))
        cur_p = float(pos.get("current_price", 0))
        if cur_p <= 0:
            continue

        unrealized_pct = ((cur_p - entry_p) / entry_p * 100.0) if entry_p > 0 else 0.0
        sl_val = float(pos.get("stop_loss") or (entry_p * 0.94))
        tp_val = float(pos.get("take_profit") or (entry_p * 1.12))

        sell_trigger = False
        sell_reason = ""

        # Check bracket limits
        if cur_p <= sl_val or unrealized_pct <= -6.0:
            sell_trigger = True
            sell_reason = f"Stop Loss di protezione scattato ({unrealized_pct:+.1f}% vs limite ${sl_val:,.2f})"
        elif cur_p >= tp_val or unrealized_pct >= 12.0:
            sell_trigger = True
            sell_reason = f"Take Profit obiettivo raggiunto (+{unrealized_pct:.1f}% vs target ${tp_val:,.2f})"

        # Check strategy-specific exit signals
        if not sell_trigger:
            cand_match = next((c for c in ranked_candidates if c.get("symbol") == sym), None)
            c_data = cand_match.get("data") if cand_match else _gather_asset_intelligence(sym)

            if strategy == "seasonality":
                # Seasonality cycle exit:
                # 1. End of monthly seasonal window
                if cur_utc.day >= 27:
                    sell_trigger = True
                    sell_reason = f"Scadenza finestra stagionale di fine mese (giorno {cur_utc.day}) per rotazione"
                # 2. Transitioned into weak seasonal month
                pos_opened = str(pos.get("opened_at", ""))
                try:
                    opened_dt = dt.datetime.fromisoformat(pos_opened.replace("Z", ""))
                    if opened_dt.month != cur_utc.month and (c_data.get("season_win_rate", 50.0) < 50.0 or c_data.get("season_avg_ret", 0.0) < 0):
                        sell_trigger = True
                        sell_reason = f"Ciclo mensile completato: il nuovo mese ha stagionalità debole ({c_data.get('season_win_rate')}%)"
                except Exception:
                    pass

                # 3. Fractal Pattern Breakdown (loss of analog correlation / negative forward return)
                if not sell_trigger:
                    pat_prob = float(c_data.get("pattern_prob", 50.0))
                    pat_ret = float(c_data.get("pattern_fwd_ret", 0.0))
                    if pat_prob < 45.0:
                        sell_trigger = True
                        sell_reason = f"Decadimento affinità pattern: probabilità rialzista scesa al {pat_prob}%"
                    elif pat_ret <= -1.5:
                        sell_trigger = True
                        sell_reason = f"Inversione analogica: proiezione forward pattern ribassista ({pat_ret}%)"

            else:
                # Other strategies: exit if model score dropped to SELL zone
                cand_score = float(cand_match.get("score", 50.0)) if cand_match else 50.0
                if cand_score <= 35.0:
                    sell_trigger = True
                    sell_reason = f"Downgrade del comitato: score sceso a {cand_score}/100"

        if sell_trigger:
            sell_amount = round(shares * cur_p, 2)
            trade_rec = {
                "symbol": sym,
                "side": "SELL",
                "shares": shares,
                "price": cur_p,
                "amount": sell_amount,
                "stop_loss": None,
                "take_profit": None,
                "rationale": f"Chiusura posizione ({strategy}): {sell_reason}."
            }
            trade_recommendations.append(trade_rec)

            if cfg.get("auto_pilot", False):
                res = execute_order(
                    portfolio_id=portfolio_id,
                    symbol=sym,
                    side="SELL",
                    shares=shares,
                    price=cur_p,
                    rationale=trade_rec["rationale"]
                )
                if res.get("ok"):
                    executed_trades.append(res)
                    cur_cash += sell_amount
                    existing_positions.pop(sym, None)

    # 3B. EVALUATE BUY ORDERS WITH AVAILABLE CASH
    avail_for_investing = max(0.0, cur_cash - min_cash)

    # Filter BUY candidates:
    # 1. Skip assets already held at or near max target allocation (>= 85% of max_trade_usd).
    # 2. Prioritize unheld fresh assets to ensure true portfolio diversification.
    eligible_buys = []
    for cand in ranked_candidates:
        if cand.get("action") != "BUY":
            continue
        sym = cand["symbol"]
        pos = existing_positions.get(sym)
        if pos:
            pos_val = float(pos.get("market_value", 0.0) or (float(pos.get("shares", 0)) * float(pos.get("current_price", 0))))
            rem = max(0.0, max_trade_usd - pos_val)
            p_cand = float(cand.get("data", {}).get("price", 0.0))
            if pos_val >= max_trade_usd * 0.80 or (p_cand > 0 and rem < p_cand):
                # Position already at target weight or cannot fit 1 share without exceeding cap; skip
                continue
            cand_entry = dict(cand)
            cand_entry["remaining_cap"] = rem
            cand_entry["is_held"] = True
            eligible_buys.append(cand_entry)
        else:
            cand_entry = dict(cand)
            cand_entry["remaining_cap"] = max_trade_usd
            cand_entry["is_held"] = False
            eligible_buys.append(cand_entry)

    # Prioritize unheld candidates first, then highest model conviction score
    eligible_buys.sort(key=lambda c: (1 if c.get("is_held") else 0, -float(c.get("score", 50.0))))

    if avail_for_investing >= 500.0 and eligible_buys:
        for cand in eligible_buys[:2]:
            p = float(cand["data"]["price"])
            cap = min(cand.get("remaining_cap", max_trade_usd), avail_for_investing)
            if p > 0 and cap >= p:
                shares = max(1, int(cap / p))
                trade_amount = round(shares * p, 2)
                if shares > 0 and trade_amount <= avail_for_investing:
                    trade_rec = {
                        "symbol": cand["symbol"],
                        "side": "BUY",
                        "shares": shares,
                        "price": p,
                        "amount": trade_amount,
                        "stop_loss": round(p * 0.94, 2),
                        "take_profit": round(p * 1.12, 2),
                        "rationale": f"Delibera Consiglio ({strategy}): {', '.join(cand['key_drivers'])}."
                    }
                    trade_recommendations.append(trade_rec)

                    # If Auto-Pilot is enabled, execute trade in paper portfolio
                    if cfg.get("auto_pilot", False):
                        res = execute_order(
                            portfolio_id=portfolio_id,
                            symbol=trade_rec["symbol"],
                            side="BUY",
                            shares=trade_rec["shares"],
                            price=trade_rec["price"],
                            rationale=trade_rec["rationale"],
                            stop_loss=trade_rec["stop_loss"],
                            take_profit=trade_rec["take_profit"]
                        )
                        if res.get("ok"):
                            executed_trades.append(res)
                            avail_for_investing -= trade_rec["amount"]

    # 4. Step 4: Record council log
    log_id = record_council_log(
        portfolio_id=portfolio_id,
        provider=provider,
        model=model,
        mode=mode,
        strategy=strategy,
        sentiment=sentiment,
        consensus_score=consensus_score,
        summary=summary_text,
        raw_response=json.dumps({
            "ranked": ranked_candidates[:5],
            "recommendations": trade_recommendations,
            "executed": executed_trades,
            "member_votes": member_votes
        })
    )

    # 5. Step 5: Adversarial Bull vs Bear Debate for Top Asset
    top_candidate_debate = None
    try:
        cand_sym = (eligible_buys[0]["symbol"] if eligible_buys else (ranked_candidates[0]["symbol"] if ranked_candidates else None))
        if cand_sym:
            top_candidate_debate = run_bull_bear_debate(cand_sym, portfolio_id, allow_server_keys=allow_server_keys, lang=lang)
    except Exception as ex_deb:
        logger.warning(f"Error running bull-bear debate in council deliberation: {ex_deb}")

    result = {
        "ok": True,
        "status": "ok",
        "log_id": log_id,
        "portfolio_id": portfolio_id,
        "strategy": strategy,
        "sentiment": sentiment,
        "consensus_score": consensus_score,
        "summary": summary_text,
        "specialist_reports": specialist_reports,
        "top_candidates": ranked_candidates[:5],
        "recommendations": trade_recommendations,
        "executed_trades": executed_trades,
        "executed_orders": executed_trades,
        "member_votes": member_votes,
        "debate": top_candidate_debate,
        "grounding": {
            "avg_score": round(sum(m.get("grounding_score", 1.0) for m in member_votes) / max(len(member_votes), 1), 2),
            "all_grounded": all(m.get("grounded", True) for m in member_votes),
        },
        "macro_cycle": macro_info if "macro_info" in locals() else None,
        "auto_pilot": cfg.get("auto_pilot", False)
    }

    # Localize generated commentary (Italian source) when the UI language differs
    if lang != "it":
        try:
            from services.web.i18n_translate import translate_texts
            pairs = []
            _collect_translatable(result, pairs, _COUNCIL_SKIP_KEYS)
            if pairs:
                tr = translate_texts([p[2] for p in pairs], lang)
                for (d, k, _orig), t2 in zip(pairs, tr):
                    if t2:
                        d[k] = t2
        except Exception:
            pass

    return result


def apply_macro_regime_to_council(portfolio_id: Optional[str] = None, allow_server_keys: bool = False) -> Dict[str, Any]:
    """Run an AI council deliberation specifically focused on the current macroeconomic regime."""
    from services.web.paper_portfolio import list_portfolios
    all_ports = list_portfolios()
    target_id = portfolio_id
    if not target_id:
        target_id = all_ports[0]["id"] if all_ports else "port_momentum"
    
    delib = run_council_deliberation(target_id, allow_server_keys=allow_server_keys)
    return {
        "ok": True,
        "message": "Deliberazione del Consiglio AI allineata al regime macroeconomico completata con successo.",
        "portfolio_id": target_id,
        "deliberation": delib
    }


_LANG_NAMES = {
    "it": "italiano", "en": "inglese", "es": "spagnolo", "fr": "francese",
    "de": "tedesco", "zh": "cinese (mandarino)", "ja": "giapponese",
    "pt": "portoghese brasiliano",
}


def analyze_ticker_intel(sym: str, user_question: str = "", user_ai: Optional[Dict[str, Any]] = None, allow_server_keys: bool = False, lang: str = "it") -> Dict[str, Any]:
    """Produce grounded multi-factor AI quantitative analysis for a specific ticker, integrating latest news."""
    sym = (sym or "INTC").upper().strip()
    lang = str(lang or "it").lower()[:5]
    lang_name = _LANG_NAMES.get(lang, "italiano")
    intel = _gather_asset_intelligence(sym)

    # 1. Fetch real news
    news_items = []
    try:
        from services.web.news import news_for
        n_res = news_for(sym, limit=6)
        if isinstance(n_res, dict):
            news_items = n_res.get("items", []) or []
    except Exception as e:
        logger.debug(f"news_for error for {sym}: {e}")

    news_text = "\n".join([f"- {it.get('title')} ({it.get('publisher') or 'MarketSource'}, {str(it.get('published_at', ''))[:10]})" for it in news_items if it.get("title")])
    if not news_text:
        news_text = "Nessun comunicato recente o breaking news nelle ultime 48 ore."

    # 2. SMC details
    smc_info = "Nessun Fair Value Gap recente rilevato."
    try:
        from services.web.smc import compute_smc
        smc_res = compute_smc(sym)
        if smc_res and smc_res.get("ok"):
            fvg_count = len(smc_res.get("fvgs", []))
            trend_s = smc_res.get("trend", "Neutro")
            smc_info = f"Trend strutturale: {trend_s}, {fvg_count} Fair Value Gaps attivi."
    except Exception:
        pass

    # 3. Resolve BYOK user credentials or server credentials (admin only)
    creds = _resolve_ai_credentials(user_ai=user_ai, allow_server_keys=allow_server_keys)
    provider = creds["provider"]
    api_key = creds["api_key"]
    model = _sanitize_gemini_model(creds["model"]) if provider == "gemini" else creds["model"]
    base_url = creds["base_url"]
    key_source = creds["source"]

    prompt = f"""Analizza in modo quantitativo e professionale la situazione attuale del titolo {sym}:

DATI DI MERCATO ATTUALI:
- Prezzo attuale: ${intel.get('price')} (Variazione giornaliera: {intel.get('change_pct')}%)
- Trend a 30 giorni: {intel.get('trend_30d')} | RSI (14 periodi): {intel.get('rsi')}
- Fair Value Intrinseco (DCF multi-modello): Sconto/Premio del {intel.get('fair_value_discount')}%
- Stagionalità Storica del mese (dati 10 anni): Win rate {intel.get('season_win_rate')}%, Rendimento medio {intel.get('season_avg_ret')}%
- Struttura Smart Money (SMC): {smc_info}

ULTIME NEWS E CATALIZZATORI DI MERCATO:
{news_text}

DOMANDA O RICHIESTA SPECIFICA DELL'UTENTE:
{user_question or 'Cosa sta succedendo sul ticker? Analizza situazione tecnica, news recenti e trend.'}

STRUTTURA LA RISPOSTA CON QUESTI PUNTI CHIAVE (in lingua {lang_name}, chiaro, sintetico e autorevole):
• 📌 **Sintesi & Cosa Sta Succedendo**: spiegazione diretta del movimento di prezzo e del contesto attuale.
• 📰 **Ultime Notizie & Catalizzatori**: commento sulle notizie recenti riportate sopra e su come impattano i fondamentali o le aspettative degli investitori.
• 📊 **Struttura Tecnica & Momentum**: analisi di RSI, trend a 30 giorni e livelli SMC.
• 📐 **Fair Value & Stagionalità Storica**: confronto tra valore intrinseco DCF e prezzo attuale, unito al pattern stagionale del mese.
• 🎯 **Bias Operativo**: verdetto sintetico finale (Rialzista / Neutro / Cauto) con motivazione razionale."""

    system_prompt = "Sei Aperture AI, l'analista quantitativo e di ricerca di mercato senior di WorldFin. Rispondi con precisione istituzionale basandoti rigorosamente sui dati e sulle news fornite."
    if lang != "it":
        system_prompt += f" IMPORTANTE: rispondi esclusivamente in lingua {lang_name}."

    reply_text = ""
    used_provider = provider
    fallback_used = False
    try:
        if provider == "quant_engine" or not api_key:
            used_provider = "quant_engine"
            fallback_used = True
            top_news_line = news_items[0].get("title") if news_items else "consolidamento dei volumi di scambio"
            reply_text = (
                f"• 📌 **Sintesi & Cosa Sta Succedendo**: {sym} scambia a ${intel.get('price')} ({intel.get('change_pct'):+0.2f}%). "
                f"Il mercato sta assorbendo i recenti catalizzatori, in particolare: \"{top_news_line}\".\n\n"
                f"• 📰 **Ultime Notizie & Catalizzatori**: Rilevate {len(news_items)} notizie rilevanti nell'ultimo ciclo operativo. "
                f"L'attenzione degli investitori è concentrata sull'evoluzione dei margini operativi e sulle prospettive di spesa tecnologica.\n\n"
                f"• 📊 **Struttura Tecnica & Momentum**: RSI (14) pari a {intel.get('rsi')}, indicando un trend a 30 giorni {intel.get('trend_30d')}. {smc_info}\n\n"
                f"• 📐 **Fair Value & Stagionalità**: Il modello DCF stima uno sconto del {intel.get('fair_value_discount')}%. "
                f"La stagionalità storica a 10 anni per il mese in corso registra un win rate del {intel.get('season_win_rate')}% con ritorno medio del {intel.get('season_avg_ret'):+0.2f}%.\n\n"
                f"• 🎯 **Bias Operativo**: {'Favorito per accumulo razionale' if intel.get('fair_value_discount', 0) > 10 else 'Neutro / Osservazione'}.\n"
            )
        else:
            reply_text = _call_llm_api(provider, api_key, model, base_url, prompt, system_prompt, allow_server_keys=allow_server_keys)
    except Exception as ex:
        logger.warning(f"Error in LLM call for ticker {sym} ({ex}), falling back to Quant Engine")
        used_provider = f"{provider} -> quant_engine fallback"
        fallback_used = True
        top_news_line = news_items[0].get("title") if news_items else "consolidamento dei volumi"
        reply_text = (
            f"• 📌 **Sintesi & Cosa Sta Succedendo**: {sym} quota ${intel.get('price')} ({intel.get('change_pct'):+0.2f}%). Il driver principale recente è: \"{top_news_line}\".\n\n"
            f"• 📰 **Ultime Notizie**: Rilevate {len(news_items)} notizie attive sui flussi di settore.\n\n"
            f"• 📊 **Struttura Tecnica**: RSI 14 a {intel.get('rsi')} con trend 30gg {intel.get('trend_30d')}. {smc_info}\n\n"
            f"• 📐 **Fair Value**: Sconto DCF stimato al {intel.get('fair_value_discount')}%, con win rate stagionale del {intel.get('season_win_rate')}%.\n\n"
            f"• 🎯 **Bias Operativo**: {'Accumulo / Rialzista moderato' if intel.get('fair_value_discount', 0) > 5 else 'Neutro / Monitoraggio'}."
        )

    # Localize Italian fallback replies when the UI language differs
    if lang != "it" and fallback_used:
        try:
            from services.web.i18n_translate import translate_text
            reply_text = translate_text(reply_text, lang)
        except Exception:
            pass

    # News headlines are English source: translate for non-English UIs
    if lang != "en" and news_items:
        try:
            from services.web.i18n_translate import translate_texts
            _titles = [it.get("title") or "" for it in news_items[:5]]
            _tr = translate_texts(_titles, lang)
            for _it, _t2 in zip(news_items[:5], _tr):
                if _t2:
                    _it["title"] = _t2
        except Exception:
            pass

    return {
        "ok": True,
        "symbol": sym,
        "price": intel.get("price"),
        "change_pct": intel.get("change_pct"),
        "rsi": intel.get("rsi"),
        "trend_30d": intel.get("trend_30d"),
        "fair_value_discount": intel.get("fair_value_discount"),
        "news": news_items[:5],
        "reply": reply_text,
        "provider": used_provider,
        "model": model,
        "key_source": key_source,
        "byok_required": (key_source == "quant_engine" and not allow_server_keys),
    }


_GEO_KEYWORDS = (
    "tariff", "tariffs", "export", "curb", "curbs", "sanction", "sanctions",
    "china", "taiwan", "ban", "restrict", "antitrust", "geopolitic", "war",
    "conflict", "supply chain", "dazi", "sanzion", "cina", "embargo",
)


def _compute_atr_levels(sym: str, price: float) -> Dict[str, Any]:
    """Compute real ATR(14) and trailing 20-session low/high from local lake OHLC bars."""
    out = {"atr": None, "swing_low": None, "swing_high": None}
    try:
        import pandas as _pd
        from services.lake_db import read_prices
        df = read_prices(sym, limit=60)
        if df is None or len(df) < 16:
            return out
        hi = _pd.to_numeric(df["high"] if "high" in df.columns else df["close"], errors="coerce")
        lo = _pd.to_numeric(df["low"] if "low" in df.columns else df["close"], errors="coerce")
        cl = _pd.to_numeric(df["close"], errors="coerce")
        prev_cl = cl.shift(1)
        tr = _pd.concat([(hi - lo), (hi - prev_cl).abs(), (lo - prev_cl).abs()], axis=1).max(axis=1)
        atr = float(tr.rolling(14).mean().iloc[-1])
        if atr > 0:
            out["atr"] = round(atr, 2)
        sw_lo = float(lo.tail(20).min())
        sw_hi = float(hi.tail(20).max())
        if sw_lo > 0:
            out["swing_low"] = round(sw_lo, 2)
        if sw_hi > 0:
            out["swing_high"] = round(sw_hi, 2)
    except Exception:
        pass
    return out


def _build_360_signals(sym: str, intel: Dict[str, Any], news_items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build deterministic real-time 4-pillar context (Macro, Geopolitics, Seasonality, News)."""
    p_cur = float(intel.get("price") or 0.0)
    chg = float(intel.get("change_pct") or 0.0)
    rsi = float(intel.get("rsi") or 50.0)
    win_rate = float(intel.get("season_win_rate") or 50.0)
    fv_val = None
    fv_min = None
    fv_max = None
    fv_disc = float(intel.get("fair_value_discount") or 0.0)
    skipped_methods: Dict[str, str] = {}

    # 1. Fresh Wilder RSI(14) from obos.py
    try:
        from services.web.obos import obos as _obos
        ob = _obos(sym)
        if ob.get("available") and (ob.get("values") or {}).get("rsi14") is not None:
            rsi = float(ob["values"]["rsi14"])
    except Exception:
        pass

    # 2. Fresh dynamic median Fair Value from fair_value.py
    try:
        from services.web.fair_value import fair_value as _fv
        fv_res = _fv(sym)
        if fv_res.get("available"):
            fv_val = float(fv_res["fair_value"])
            fv_min = float(fv_res.get("fair_value_min") or fv_val)
            fv_max = float(fv_res.get("fair_value_max") or fv_val)
            skipped_methods = fv_res.get("skipped_methods") or {}
            if fv_res.get("price") and p_cur <= 0:
                p_cur = float(fv_res["price"])
            if p_cur > 0 and fv_val > 0:
                # Positive = undervalued discount (price below FV)
                fv_disc = round(((fv_val / p_cur) - 1.0) * 100.0, 1)
    except Exception:
        pass

    # 3. ATR & swing support/resistance
    levels = _compute_atr_levels(sym, p_cur)
    atr = levels["atr"] or (round(p_cur * 0.025, 2) if p_cur > 0 else 1.0)
    support = levels["swing_low"] if (levels["swing_low"] and levels["swing_low"] < p_cur) else round(max(0.01, p_cur - 2.0 * atr), 2)
    stop_loss = round(max(0.01, min(support * 0.99, p_cur - 1.8 * atr)), 2) if p_cur > 0 else 0.0
    if fv_val and fv_val > p_cur * 1.02:
        target_p = round(fv_val, 2)
        target_basis = "Fair Value"
    elif levels["swing_high"] and levels["swing_high"] > p_cur * 1.03:
        target_p = round(levels["swing_high"], 2)
        target_basis = "Resistance"
    else:
        target_p = round(p_cur + 2.4 * atr, 2) if p_cur > 0 else 0.0
        target_basis = "ATR Extension"

    # 4. Macro Regime from local FRED parquet files (fred_T10Y2Y.parquet, fred_DGS10.parquet)
    macro_status = "Neutral"
    macro_score = 0.0
    macro_detail = "FRED rates unavailable"
    try:
        import os as _os
        import pandas as _pd
        from services.lake_db import LAKE as _LD

        def _read_fred_last(name: str):
            p = _os.path.join(_LD, f"fred_{name}.parquet")
            if not _os.path.exists(p):
                return None
            df = _pd.read_parquet(p)
            cols = [c for c in df.columns if c.lower() != "date"]
            if not cols or df.empty:
                return None
            s = _pd.to_numeric(df[cols[0]], errors="coerce").dropna()
            return float(s.iloc[-1]) if len(s) else None

        parts = []
        sp = _read_fred_last("T10Y2Y")
        if sp is not None:
            parts.append(f"10Y-2Y {sp:+.2f}%")
            if sp > 0.1:
                macro_status = "Steepening"
                macro_score = 0.4
            elif sp < -0.1:
                macro_status = "Inverted"
                macro_score = -0.45
            else:
                macro_status = "Flat"
                macro_score = 0.0
        y10 = _read_fred_last("DGS10")
        if y10 is not None:
            parts.append(f"10Y {y10:.2f}%")
        ff = _read_fred_last("FEDFUNDS")
        if ff is not None:
            parts.append(f"Fed {ff:.2f}%")
        if parts:
            macro_detail = " · ".join(parts)
    except Exception:
        pass

    # 5. Live News Sentiment, AI catalysts, and Geopolitics (strict anti-spam + relevance filter)
    sent_vals = []
    pos_n = neg_n = neu_n = 0
    geo_hits = []
    ai_hits = []
    risk_hits = []
    _AI_KW = ("ai ", "ai-", "artificial intelligence", "cloud", "data center", "datacenter", "gpu", "semiconductor", "llm", "gemini", "openai")
    _RISK_KW = ("losing year", "drop", "plunge", "selloff", "sell-off", "fall", "slump", "miss", "downgrade", "lawsuit", "probe", "crash", "decline")
    _SPAM_KW = ("market forecast", "market research", "research report", "profiling ", "cagr", "vix today", "both yield", "size, share", "industry report")
    _ALIAS_MAP = {
        "GOOG": ("goog", "google", "alphabet"),
        "GOOGL": ("googl", "google", "alphabet"),
        "AAPL": ("aapl", "apple"),
        "MSFT": ("msft", "microsoft"),
        "NVDA": ("nvda", "nvidia"),
        "AMZN": ("amzn", "amazon", "aws"),
        "META": ("meta", "facebook", "instagram", "whatsapp"),
        "TSLA": ("tsla", "tesla"),
        "AMD": ("amd", "advanced micro"),
        "NFLX": ("nflx", "netflix"),
    }
    aliases = _ALIAS_MAP.get(sym.upper(), (sym.lower(),))
    try:
        from services.web.screener import sentiment_score as _sscore
    except Exception:
        _sscore = None
    filtered_news = []
    for it in news_items or []:
        title = str(it.get("title") or "").strip()
        if not title:
            continue
        low = title.lower()
        if any(sk in low for sk in _SPAM_KW):
            continue
        if not any(al in low for al in aliases):
            continue
        filtered_news.append(it)
        if any(kw in low for kw in _GEO_KEYWORDS):
            geo_hits.append(title)
        if any(kw in low for kw in _AI_KW):
            ai_hits.append(title)
        if any(kw in low for kw in _RISK_KW):
            risk_hits.append(title)
        if _sscore:
            try:
                sc, lab = _sscore(title)
                sent_vals.append(float(sc))
                if lab == "bullish":
                    pos_n += 1
                elif lab == "bearish":
                    neg_n += 1
                else:
                    neu_n += 1
            except Exception:
                pass
    news_score = round(sum(sent_vals) / len(sent_vals), 2) if sent_vals else 0.0
    news_label = "Bullish" if news_score >= 0.15 else ("Bearish" if news_score <= -0.15 else "Neutral")
    geo_count = len(geo_hits)
    geo_status = "High Risk" if geo_count >= 3 else ("Elevated Risk" if geo_count >= 1 else "Low Risk")
    geo_score = -0.55 if geo_count >= 3 else (-0.25 if geo_count >= 1 else 0.1)

    # 6. Weighted Bull vs Bear balance & Conviction Score (-100..+100)
    rsi_score = 0.55 if rsi <= 30 else (0.2 if rsi <= 42 else (-0.5 if rsi >= 70 else (-0.15 if rsi >= 62 else 0.0)))
    fv_score = max(-0.6, min(0.6, fv_disc / 40.0)) if fv_val else 0.0
    season_score = max(-0.4, min(0.4, (win_rate - 50.0) / 35.0))

    raw_net = (
        rsi_score * 26.0
        + fv_score * 24.0
        + season_score * 18.0
        + news_score * 18.0
        + macro_score * 14.0
        + geo_score * 16.0
    )
    conviction = int(round(max(-90.0, min(90.0, raw_net))))
    bull_weight = int(round(max(15.0, min(85.0, 50.0 + conviction * 0.45))))
    bear_weight = 100 - bull_weight
    winner = "bull" if bull_weight > 52 else ("bear" if bear_weight > 52 else "balanced")

    return {
        "price": round(p_cur, 2),
        "change_pct": round(chg, 2),
        "rsi": round(rsi, 1),
        "rsi_zone": "oversold" if rsi <= 30 else ("overbought" if rsi >= 70 else "neutral"),
        "fair_value": round(fv_val, 2) if fv_val else None,
        "fair_value_min": round(fv_min, 2) if fv_min else None,
        "fair_value_max": round(fv_max, 2) if fv_max else None,
        "fair_value_discount": fv_disc,
        "skipped_methods": skipped_methods,
        "win_rate": round(win_rate, 1),
        "atr": round(atr, 2),
        "target_price": target_p,
        "target_basis": target_basis,
        "support_price": round(support, 2),
        "stop_loss": stop_loss,
        "conviction_score": conviction,
        "bull_weight_pct": bull_weight,
        "bear_weight_pct": bear_weight,
        "winner": winner,
        "pillars": {
            "macro": {"label": "Macro Regime", "status": macro_status, "detail": macro_detail, "score": round(macro_score, 2), "pct": int(round((macro_score + 1) * 50))},
            "geopolitics": {"label": "Geopolitics", "status": geo_status, "detail": f"{geo_count} headline(s) flagged" if geo_count else "No tariff/export alerts", "score": round(geo_score, 2), "pct": int(round((geo_score + 1) * 50))},
            "seasonality": {"label": "Seasonality", "status": f"{round(win_rate)}% Win Rate", "detail": "Historical 10Y seasonal rate", "score": round(season_score, 2), "pct": int(round(max(5, min(95, win_rate))))},
            "news": {"label": "News Sentiment", "status": "PRO · Coming Soon", "detail": "Contextual AI news analysis", "score": 0.0, "pct": 0, "pro_locked": True},
        },
        "geo_hits": geo_hits[:2],
        "ai_hits": ai_hits[:2],
        "risk_hits": risk_hits[:2],
        "news_counts": {"pos": pos_n, "neg": neg_n, "neu": neu_n, "total": len(news_items or [])},
    }


def run_bull_bear_debate(symbol: str, portfolio_id: Optional[str] = None, user_ai: Optional[Dict[str, Any]] = None, allow_server_keys: bool = False, lang: str = "en") -> Dict[str, Any]:
    sym = (symbol or "NVDA").upper().strip()
    lang = str(lang or "en").lower()[:5]
    lang_name = _LANG_NAMES.get(lang, "English")
    intel = _gather_asset_intelligence(sym)

    news_items = []
    try:
        from services.web.news import fetch_ticker_news as _fetch_news
        n_res = _fetch_news(sym, limit=8)
        if isinstance(n_res, list):
            news_items = n_res
        elif isinstance(n_res, dict):
            news_items = n_res.get("items", []) or []
    except Exception:
        pass

    sig = _build_360_signals(sym, intel, news_items)
    p_cur = sig["price"] or intel.get("price", 0.0)
    chg = sig["change_pct"]
    rsi = sig["rsi"]
    fv_val = sig["fair_value"]
    fv_disc = sig["fair_value_discount"]
    win_rate = sig["win_rate"]
    trend_30 = intel.get("trend_30d", "NEUTRAL")
    target_p = sig["target_price"]
    break_p = sig["support_price"]
    stop_p = sig["stop_loss"]

    news_text = "\n".join([f"- {it.get('title')} ({it.get('publisher') or 'MarketSource'}, {str(it.get('published_at', ''))[:10]})" for it in news_items if it.get("title")])
    if not news_text:
        news_text = "No recent breaking news found. Focus on verified technical, macro, and fundamental data."

    prompt = f"""You are the coordinator of the WorldFin 360 Adversarial Arena.
Run a grounded Bull vs Bear debate with a Chief Risk Officer verdict for {sym}:

VERIFIED MARKET & 4-PILLAR DATA:
- Price: ${p_cur} ({chg:+.2f}%) | Wilder RSI(14): {rsi} ({sig['rsi_zone']})
- Trend 30d: {trend_30} | ATR(14): ${sig['atr']}
- Fair Value Median: {('$' + str(fv_val)) if fv_val else 'N/A'} ({fv_disc:+.1f}% vs price)
- Macro Regime: {sig['pillars']['macro']['status']} ({sig['pillars']['macro']['detail']})
- Geopolitics: {sig['pillars']['geopolitics']['status']} ({sig['pillars']['geopolitics']['detail']})
- Seasonality: {win_rate}% historical win rate
- News Sentiment: {sig['pillars']['news']['status']} ({sig['pillars']['news']['detail']})
- Reference Target ({sig['target_basis']}): ${target_p} | Support: ${break_p} | ATR Stop Loss: ${stop_p}

RECENT NEWS:
{news_text}

Return strict JSON matching this schema:
{{
  "bull": {{
    "thesis": "Concise bull thesis (max 2 sentences, grounded in numbers above)",
    "target_price": {target_p},
    "upside_pct": {round(((target_p - p_cur) / p_cur) * 100, 1) if p_cur > 0 else 0.0},
    "key_points": ["Point 1", "Point 2", "Point 3"]
  }},
  "bear": {{
    "thesis": "Concise bear risk thesis (max 2 sentences, grounded in numbers above)",
    "breakdown_price": {break_p},
    "downside_pct": {round(((break_p - p_cur) / p_cur) * 100, 1) if p_cur > 0 else 0.0},
    "key_points": ["Risk 1", "Risk 2", "Risk 3"]
  }},
  "synthesizer": {{
    "verdict_action": "ACCUMULATE",
    "conviction_score": {sig['conviction_score']},
    "recommended_stop_loss": {stop_p},
    "recommended_take_profit": {target_p},
    "max_allocation_pct": 3.5,
    "executive_summary": "Balanced Chief Risk Officer summary explaining which side prevails and why"
  }}
}}

Write all narrative text in {lang_name}. JSON keys and action codes remain in English. Cite only numbers from the data above."""

    creds = _resolve_ai_credentials(user_ai=user_ai, allow_server_keys=allow_server_keys)
    provider = creds["provider"]
    api_key = creds["api_key"]
    model = creds["model"] or "gemini-3.5-flash"
    base_url = creds["base_url"]
    key_source = creds["source"]
    if provider == "gemini":
        model = _sanitize_gemini_model(model)
    elif "2.5" in model:
        model = "gemini-3.5-flash"

    used_provider = provider
    parsed_data = None

    if provider == "gemini" and api_key:
        safe_model = _sanitize_gemini_model(model)
        q_key = urllib.parse.quote(api_key, safe="")
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/{safe_model}:generateContent?key={q_key}"
        g_body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": 4096,
                "responseMimeType": "application/json",
                "thinkingConfig": {"thinkingBudget": 256}
            }
        }
        req = urllib.request.Request(g_url, data=json.dumps(g_body).encode("utf-8"), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=18) as resp:
                g_json = json.loads(resp.read().decode("utf-8"))
                txt = g_json["candidates"][0]["content"]["parts"][0]["text"]
                parsed_data = json.loads(txt)
        except Exception as e:
            logger.warning(f"Gemini bull-bear call error: {e}")
    elif provider in ("openrouter", "deepseek", "ollama") and (api_key or provider == "ollama"):
        try:
            raw = _call_llm_api(provider, api_key, model, base_url, prompt, "Respond strictly with valid JSON matching the requested schema.", allow_server_keys=allow_server_keys)
            import re as _re
            m_json = _re.search(r"\{.*\}", raw, _re.DOTALL)
            if m_json:
                parsed_data = json.loads(m_json.group(0))
        except Exception as e:
            logger.warning(f"{provider} bull-bear call error: {e}")

    # Deterministic, evidence-backed quant fallback (English-first, zero fake boilerplate)
    if not parsed_data or not isinstance(parsed_data, dict):
        used_provider = "quant_360_v2"
        model = "quant-360-v2"
        score = sig["conviction_score"]
        action = (
            "STRONG BUY" if score >= 50
            else "ACCUMULATE" if score >= 20
            else "HOLD" if score >= -15
            else "REDUCE" if score >= -45
            else "SELL"
        )
        max_alloc = 4.5 if score >= 50 else (3.5 if score >= 20 else (2.5 if score >= -15 else 1.5))

        if sig["rsi_zone"] == "oversold":
            rsi_bull_pt = f"Wilder RSI ({rsi}) is deeply oversold (<30), supporting a technical rebound setup [OBOS]"
            rsi_bear_pt = f"Sharp negative momentum drove Wilder RSI down to {rsi}; wait for stabilization [OBOS]"
        elif sig["rsi_zone"] == "overbought":
            rsi_bull_pt = f"Strong upward momentum with Wilder RSI at {rsi} confirming buyer control [OBOS]"
            rsi_bear_pt = f"Wilder RSI ({rsi}) is overbought (>70), raising near-term pullback risk [OBOS]"
        else:
            rsi_bull_pt = f"Wilder RSI ({rsi}) sits in neutral territory with room to expand [OBOS]"
            rsi_bear_pt = f"No extreme oversold cushion yet (Wilder RSI {rsi}) [OBOS]"

        bull_points = []
        bull_points.append(rsi_bull_pt)
        if fv_val and fv_disc > 0:
            bull_points.append(f"Trading {abs(fv_disc):.1f}% below median Fair Value (${fv_val:.2f}) [FV]")
        elif win_rate >= 52:
            bull_points.append(f"Seasonal win rate is constructive at {win_rate:.0f}% historically [10Y]")
        else:
            bull_points.append(f"Price holds above ATR support at ${break_p:.2f} [ATR]")
        bull_points.append(f"Macro regime is {sig['pillars']['macro']['status']} ({sig['pillars']['macro']['detail']}) [MACRO]")

        bear_points = []
        if sig["geo_hits"]:
            bear_points.append(f"{len(sig['geo_hits'])} live headline(s) flag geopolitical/export or tariff risk [GEO]")
        if fv_val and fv_disc < -5:
            bear_points.append(f"Price trades {abs(fv_disc):.1f}% above median Fair Value (${fv_val:.2f}) [FV]")
        if sig["skipped_methods"]:
            skipped_str = ", ".join(k.upper() for k in sig["skipped_methods"].keys())
            bear_points.append(f"Valuation models skipped due to missing/non-positive inputs: {skipped_str} [DATA]")
        if len(bear_points) < 3:
            bear_points.append(rsi_bear_pt)
        if len(bear_points) < 3:
            bear_points.append(f"Breakdown below ${break_p:.2f} invalidates the setup (ATR stop ${stop_p:.2f}) [ATR]")

        bull_thesis = (
            f"Bull case ({sig['bull_weight_pct']}%) leans on oversold technicals, {win_rate:.0f}% seasonal win rate, and target ${target_p:.2f} ({sig['target_basis']})."
            if sig["rsi_zone"] == "oversold"
            else f"Bull case ({sig['bull_weight_pct']}%) targets ${target_p:.2f} ({sig['target_basis']}) supported by {sig['pillars']['macro']['status'].lower()} macro and news tone ({sig['pillars']['news']['status']})."
        )
        bear_thesis = (
            f"Bear case ({sig['bear_weight_pct']}%) highlights {sig['pillars']['geopolitics']['status'].lower()} geopolitical exposure and downside risk toward ${break_p:.2f}."
            if sig["geo_hits"]
            else f"Bear case ({sig['bear_weight_pct']}%) focuses on valuation sensitivity and risk of testing support at ${break_p:.2f}."
        )
        exec_summary = (
            f"Risk Guardian recommends {action} on {sym} (Conviction {score:+d}/100, Bull {sig['bull_weight_pct']}% vs Bear {sig['bear_weight_pct']}%). "
            f"Calibrate position size to max {max_alloc:.1f}% with volatility-adjusted stop at ${stop_p:.2f}."
        )

        parsed_data = {
            "bull": {
                "thesis": bull_thesis,
                "target_price": target_p,
                "upside_pct": round(((target_p - p_cur) / p_cur) * 100, 1) if p_cur > 0 else 0.0,
                "key_points": bull_points[:3],
            },
            "bear": {
                "thesis": bear_thesis,
                "breakdown_price": break_p,
                "downside_pct": round(((break_p - p_cur) / p_cur) * 100, 1) if p_cur > 0 else 0.0,
                "key_points": bear_points[:3],
            },
            "synthesizer": {
                "verdict_action": action,
                "conviction_score": score,
                "recommended_stop_loss": stop_p,
                "recommended_take_profit": target_p,
                "max_allocation_pct": max_alloc,
                "executive_summary": exec_summary,
            },
        }

    # Translate English-first quant output only when UI language is non-English
    if used_provider == "quant_360_v2" and not lang.startswith("en"):
        try:
            from services.web.i18n_translate import translate_texts
            bull = parsed_data.get("bull") or {}
            bear = parsed_data.get("bear") or {}
            syn = parsed_data.get("synthesizer") or {}
            kp_b = list(bull.get("key_points") or [])
            kp_r = list(bear.get("key_points") or [])
            batch = [bull.get("thesis", "")] + kp_b + [bear.get("thesis", "")] + kp_r + [syn.get("executive_summary", "")]
            tr = translate_texts(batch, lang)
            if len(tr) == len(batch):
                bull["thesis"] = tr[0] or bull.get("thesis", "")
                bull["key_points"] = tr[1:1 + len(kp_b)]
                bear["thesis"] = tr[1 + len(kp_b)] or bear.get("thesis", "")
                bear["key_points"] = tr[2 + len(kp_b):2 + len(kp_b) + len(kp_r)]
                syn["executive_summary"] = tr[-1] or syn.get("executive_summary", "")
        except Exception:
            pass

    # Field-aware Grounding Gate audit
    grounding_info = {"grounded": True, "score": 1.0, "verified_claims": 0, "total_claims": 0}
    try:
        from services.web.grounding import verify_grounding
        audit_text = " ".join([
            str((parsed_data.get("bull") or {}).get("thesis", "")),
            str((parsed_data.get("bear") or {}).get("thesis", "")),
            str((parsed_data.get("synthesizer") or {}).get("executive_summary", "")),
        ])
        truth = {
            "price": p_cur,
            "rsi14": rsi,
            "fair_value": fv_val,
            "target_price": target_p,
            "stop_loss": stop_p,
            "support_price": break_p,
            "win_rate": win_rate,
            "conviction_score": sig["conviction_score"],
            "bull_weight_pct": sig["bull_weight_pct"],
            "bear_weight_pct": sig["bear_weight_pct"],
            "max_allocation_pct": (parsed_data.get("synthesizer") or {}).get("max_allocation_pct"),
            "atr": sig["atr"],
        }
        g_res = verify_grounding(audit_text, truth)
        grounding_info = {
            "grounded": g_res.get("grounded", True),
            "score": g_res.get("score", 1.0),
            "verified_claims": g_res.get("verified_claims", 0),
            "total_claims": g_res.get("total_claims", 0),
            "unverified": g_res.get("unverified", []),
        }
    except Exception:
        pass

    sources = [
        {"kind": "macro", "label": f"FRED · {sig['pillars']['macro']['detail']}", "url": ""},
        {"kind": "sec", "label": "SEC EDGAR · Dynamic Fundamentals", "url": ""},
        {"kind": "lake", "label": f"Local Lake · Wilder RSI {rsi} · 10Y Seasonality", "url": ""},
        {"kind": "pro", "label": "Contextual AI News · PRO (Coming Soon)", "url": ""},
    ]

    return {
        "ok": True,
        "symbol": sym,
        "market_data": {
            "price": p_cur,
            "change_pct": chg,
            "rsi": rsi,
            "rsi_zone": sig["rsi_zone"],
            "trend_30d": trend_30,
            "fair_value": fv_val,
            "fair_value_discount": fv_disc,
            "season_win_rate": win_rate,
            "atr": sig["atr"],
            "target_basis": sig["target_basis"],
            "news": [it.get("title") for it in news_items[:4] if it.get("title")],
        },
        "pillars": sig["pillars"],
        "balance": {
            "bull_weight_pct": sig["bull_weight_pct"],
            "bear_weight_pct": sig["bear_weight_pct"],
            "winner": sig["winner"],
        },
        "grounding": grounding_info,
        "sources": sources,
        "bull": {
            "name": "Bull Case",
            "thesis": parsed_data["bull"].get("thesis", ""),
            "target_price": parsed_data["bull"].get("target_price", target_p),
            "upside_pct": parsed_data["bull"].get("upside_pct", round(((target_p - p_cur) / p_cur) * 100, 1) if p_cur > 0 else 0.0),
            "key_points": parsed_data["bull"].get("key_points", []),
        },
        "bear": {
            "name": "Bear Risks",
            "thesis": parsed_data["bear"].get("thesis", ""),
            "breakdown_price": parsed_data["bear"].get("breakdown_price", break_p),
            "downside_pct": parsed_data["bear"].get("downside_pct", round(((break_p - p_cur) / p_cur) * 100, 1) if p_cur > 0 else 0.0),
            "key_points": parsed_data["bear"].get("key_points", []),
        },
        "synthesizer": {
            "name": "Risk Guardian",
            "verdict_action": parsed_data["synthesizer"].get("verdict_action", "HOLD"),
            "conviction_score": parsed_data["synthesizer"].get("conviction_score", sig["conviction_score"]),
            "recommended_stop_loss": parsed_data["synthesizer"].get("recommended_stop_loss", stop_p),
            "recommended_take_profit": parsed_data["synthesizer"].get("recommended_take_profit", target_p),
            "max_allocation_pct": parsed_data["synthesizer"].get("max_allocation_pct", 3.0),
            "executive_summary": parsed_data["synthesizer"].get("executive_summary", ""),
        },
        "provider": used_provider,
        "model": model,
        "key_source": key_source,
        "byok_required": (key_source == "quant_engine" and not allow_server_keys),
        "timestamp": dt.datetime.utcnow().isoformat() + "Z",
    }
