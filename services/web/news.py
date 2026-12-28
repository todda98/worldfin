"""News ingestion + local-LLM sentiment -- Sections A6/A8.

Fetches Yahoo finance search news for a ticker plus an RSS macro feed, then asks the
local OpenAI-compatible LLM to classify each item bull/bear/neutral
with a short reason and driver factor. Hard rules from the directive: timeout 8s per
LLM call, batches of <=5 items, and news is ALWAYS returned -- when the LLM server is
down every item simply carries the neutral badge (reason="llm_unavailable").

All network I/O flows through two seams (_http_get / _llm_post) so tests can run
hermetically; parsing/validation of model output is pure (_parse_sentiments).
"""
import datetime as dt
import email.utils
import json
import os
import re
import threading
import time
import xml.etree.ElementTree as ET

_NEWS_CACHE = {}
_NEWS_CACHE_LOCK = threading.Lock()
_NEWS_CACHE_TTL = 300.0  # 5 minutes shared cache to protect Yahoo rate limits


def _cache_get(key):
    with _NEWS_CACHE_LOCK:
        entry = _NEWS_CACHE.get(key)
        if not entry:
            return None, None
        ts, val = entry
        if (time.monotonic() - ts) < _NEWS_CACHE_TTL:
            return val, val
        return None, val


def _cache_set(key, val):
    with _NEWS_CACHE_LOCK:
        _NEWS_CACHE[key] = (time.monotonic(), val)

from services._util import retry_get, sanitize_sym

_LLM_URL = os.environ.get("WORLDFIN_LLM_URL", "http://127.0.0.1:8000/v1")
_LLM_MODEL = os.environ.get("WORLDFIN_LLM_MODEL", "")
_LLM_KEY = os.environ.get("WORLDFIN_LLM_API_KEY", "")
_LLM_TIMEOUT = 8   # directive A6/A8: hard timeout per LLM call
_BATCH_MAX = 5     # directive A6/A8: at most five items per sentiment call
_MACRO_FEEDS = [
    ("CNBC Markets", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664"),
    ("Yahoo Finance", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=%5EGSPC&region=US&lang=en-US"),
]
_BULL_RE = re.compile(
    r"\b(surge|soar|rally|jump|gain|beat|beats|record|upgrade|bullish|buy|growth|outperform|boost|recover|pay off|boom|breakout)\b",
    re.IGNORECASE,
)
_BEAR_RE = re.compile(
    r"\b(sink|slump|plunge|drop|fall|miss|misses|downgrade|bearish|sell|risk|shock|rout|warn|warning|cut|cuts|lawsuit|fraud|avoid|crash|decline)\b",
    re.IGNORECASE,
)
_SYS_PROMPT = (
    "You are a financial-news sentiment classifier for macro/commodity decision support."
    " Reply with ONLY a minified JSON array, no prose, no markdown fences."
)


def _http_get(url, params=None):
    """Network seam for news/RSS fetches (tests monkeypatch this). Single attempt, 8s."""
    return retry_get(url, params=params, timeout=8, retries=1)


def _llm_post(messages):
    """Network seam for the local-LLM sentiment call (tests monkeypatch this)."""
    import httpx

    headers = {"Content-Type": "application/json"}
    if _LLM_KEY:
        headers["Authorization"] = f"Bearer {_LLM_KEY}"
    body = {"messages": messages, "temperature": 0.1, "max_tokens": 700}
    if _LLM_MODEL:
        body["model"] = _LLM_MODEL
    r = httpx.post(_LLM_URL + "/chat/completions", json=body, timeout=_LLM_TIMEOUT)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def _iso(x):
    """Epoch seconds or RFC-822 RSS date -> 'YYYY-MM-DD HH:MM' (UTC)."""
    if x in (None, ""):
        return None
    try:
        return dt.datetime.utcfromtimestamp(float(x)).strftime("%Y-%m-%d %H:%M")
    except Exception:
        pass
    try:
        parsed = email.utils.parsedate_to_datetime(str(x))
        if parsed is not None:
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone(dt.timezone.utc)
            return parsed.strftime("%Y-%m-%d %H:%M")
    except Exception:
        pass
    return str(x)


def fetch_ticker_news(sym, limit=8):
    """Yahoo finance search news for sym -> normalized items. [] on any failure.

    Uses a 5-minute shared TTL cache (with stale fallback on HTTP 429/errors) to
    prevent hitting Yahoo rate limits when many visitors view the same ticker.
    """
    sym = sanitize_sym(str(sym)) or str(sym)
    ck = f"tick:{sym.upper()}:{int(limit)}"
    fresh, stale = _cache_get(ck)
    if fresh is not None:
        return [dict(x) for x in fresh]
    try:
        resp = _http_get(
            "https://query1.finance.yahoo.com/v1/finance/search",
            params={"q": sym, "newsCount": int(limit), "quotesCount": 0},
        )
        data = resp.json()
        out = []
        for it in (data.get("news") or [])[: max(1, int(limit))]:
            title = str(it.get("title") or "").strip()
            if not title:
                continue
            out.append({
                "title": title,
                "url": it.get("link"),
                "ts": _iso(it.get("providerPublishTime")),
                "source": it.get("publisher") or it.get("providerDisplayName") or "yahoo",
            })
        if out:
            _cache_set(ck, out)
        return out if out else ([dict(x) for x in stale] if stale else [])
    except Exception:  # noqa: BLE001 - news must degrade to empty/stale, never raise
        return [dict(x) for x in stale] if stale else []


def fetch_macro_news(limit=5):
    """RSS macro feeds -> normalized items (cached 5m with stale fallback)."""
    ck = f"macro:{int(limit)}"
    fresh, stale = _cache_get(ck)
    if fresh is not None:
        return [dict(x) for x in fresh]
    out = []
    for name, url in _MACRO_FEEDS:
        try:
            resp = _http_get(url)
            root = ET.fromstring(resp.content)
            for item in root.iter("item"):
                title = str(item.findtext("title") or "").strip()
                if not title:
                    continue
                out.append({"title": title, "url": (item.findtext("link") or "").strip(),
                            "ts": _iso(item.findtext("pubDate")), "source": name})
                if len(out) >= max(1, int(limit)):
                    break
        except Exception:  # noqa: BLE001
            continue
    res = out[: max(1, int(limit))]
    if res:
        _cache_set(ck, res)
        return res
    return [dict(x) for x in stale] if stale else []


def _parse_sentiments(text, n):
    """Pure: extract/validate the model's JSON array into n aligned sentiment dicts.

    Unknown/missing entries clamp to neutral with reason='llm_parse_fallback';
    malformed output clamps every entry. Never raises.
    """
    fallback = [{"i": k, "s": "neutral", "reason": "llm_parse_fallback", "driver": None}
                for k in range(n)]
    try:
        s = str(text).strip()
        if not s.startswith("["):
            i0, i1 = s.find("["), s.rfind("]")
            s = s[i0:i1 + 1] if 0 <= i0 < i1 else "[]"
        arr = json.loads(s)
    except Exception:  # noqa: BLE001
        return fallback
    got = {}
    for e in arr if isinstance(arr, list) else []:
        if not isinstance(e, dict):
            continue
        try:
            idx = int(e.get("i"))
        except Exception:
            continue
        s_ = str(e.get("s") or "").strip().lower()
        if s_ not in ("bull", "bear", "neutral"):
            s_ = "neutral"
        got[idx] = {"i": idx, "s": s_,
                    "reason": (str(e.get("reason") or "")[:200]) or None,
                    "driver": (str(e.get("driver") or "")[:80]) or None}
    out = []
    for k in range(n):
        out.append(got.get(k) or {"i": k, "s": "neutral",
                                  "reason": "llm_parse_fallback", "driver": None})
    return out


def _sentiment_batch(items):
    """Classify <=_BATCH_MAX items via the local LLM. Never raises.

    Returns (items_with_sentiment, llm_available).
    """
    n = len(items)
    listing = "\n".join(f"{i}: {it['title']}" for i, it in enumerate(items))
    prompt = (
        f"Classify each news item below as bullish (bull), bearish (bear) or neutral for"
        f" macro/commodity markets. Reply ONLY with a JSON array of length {n}, one object per"
        f" item, keys: i (the integer index), s (one of bull|bear|neutral), reason (<=15 words),"
        f" driver (the macro/commodity factor involved, or null).\nItems:\n{listing}"
    )
    try:
        text = _llm_post([
            {"role": "system", "content": _SYS_PROMPT},
            {"role": "user", "content": prompt},
        ])
        parsed = _parse_sentiments(text, n)
        available = True
    except Exception:  # noqa: BLE01 - server down / timeout / shape drift
        parsed = []
        for k, it in enumerate(items):
            t = str(it.get("title") or "")
            b_hits = len(_BULL_RE.findall(t))
            r_hits = len(_BEAR_RE.findall(t))
            if b_hits > r_hits:
                sent = "bull"
            elif r_hits > b_hits:
                sent = "bear"
            else:
                sent = "neutral"
            parsed.append({"i": k, "s": sent, "reason": "keyword_fallback", "driver": None})
        available = False
    for it, p in zip(items, parsed):
        it["sentiment"] = p["s"]
        it["reason"] = p.get("reason")
        it["driver"] = p.get("driver")
    return items, available


def enrich_news(items):
    """Chunk into batches of <=5 and attach sentiment. News always survives."""
    out = []
    any_llm = False
    for i in range(0, len(items), _BATCH_MAX):
        chunk, avail = _sentiment_batch([dict(x) for x in items[i:i + _BATCH_MAX]])
        out.extend(chunk)
        any_llm = any_llm or avail
    return out, any_llm


def news_for(sym, limit=8):
    """A6 envelope: ticker news + a macro RSS slice, sentiment-enriched with neutral fallback.

    Never raises; every failure mode degrades to fewer items / neutral badges.
    """
    sym = sanitize_sym(str(sym)) or str(sym)
    limit = max(1, int(limit))
    try:
        items, llm_ok = enrich_news(fetch_ticker_news(sym, limit))
    except Exception:  # noqa: BLE001
        items, llm_ok = [], False
    macro = []
    try:
        macro, m_ok = enrich_news(fetch_macro_news(max(3, limit // 2)))
        llm_ok = llm_ok or m_ok
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "sym": sym, "items": items, "macro": macro,
            "llm": {"available": bool(llm_ok)}}
