# -*- coding: utf-8 -*-
"""On-demand free translation for dynamic content (news headlines, generated text).

Uses Google's public gtx endpoint (source language auto-detected) with a
disk cache under lake/i18n_cache.json so repeat requests are instant.

Design rules:
- Never raises: any failure returns the source text unchanged.
- Skips empty / pure-numeric / very long strings (headlines are short).
- Thread-pooled (max 8 concurrent requests) for batch translation.
"""
from __future__ import annotations

import concurrent.futures as _cf
import hashlib
import json
import os
import threading
import urllib.parse
import urllib.request

_TL = {
    "it": "it", "en": "en", "es": "es", "fr": "fr",
    "de": "de", "pt": "pt", "ja": "ja", "zh": "zh-CN",
}
_URL = "https://translate.googleapis.com/translate_a/single"
_MAX_CHARS = 4000
_MIN_CHARS = 2
_CACHE_CAP = 8000
_LOCK = threading.Lock()
_POOL = _cf.ThreadPoolExecutor(max_workers=8)

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_CACHE_PATH = os.path.join(_ROOT, "lake", "i18n_cache.json")

_CACHE = None


def _cache() -> dict:
    global _CACHE
    if _CACHE is None:
        with _LOCK:
            if _CACHE is None:
                data = {}
                try:
                    if os.path.exists(_CACHE_PATH):
                        with open(_CACHE_PATH, "r", encoding="utf-8") as f:
                            loaded = json.load(f)
                        if isinstance(loaded, dict):
                            data = loaded
                except Exception:
                    data = {}
                _CACHE = data
    return _CACHE


def _save_cache() -> None:
    try:
        c = _cache()
        with _LOCK:
            if len(c) > _CACHE_CAP:
                keys = list(c.keys())
                for k in keys[: len(keys) // 2]:
                    c.pop(k, None)
            snapshot = dict(c)
        os.makedirs(os.path.dirname(_CACHE_PATH), exist_ok=True)
        tmp = _CACHE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, ensure_ascii=False)
        os.replace(tmp, _CACHE_PATH)
    except Exception:
        pass


def _key(text: str, lang: str) -> str:
    return hashlib.sha256((lang + "||" + text).encode("utf-8")).hexdigest()


def _gtx(text: str, tl: str) -> str:
    params = urllib.parse.urlencode(
        {"client": "gtx", "sl": "auto", "tl": tl, "dt": "t"}
    )
    body = urllib.parse.urlencode({"q": text}).encode("utf-8")
    req = urllib.request.Request(
        _URL + "?" + params,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded",
                 "User-Agent": "Mozilla/5.0 (WorldFin local i18n)"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    segs = data[0] or []
    return "".join((s[0] or "") for s in segs if isinstance(s, list) and s)


_MM_URL = "https://api.mymemory.translated.net/get"


def _mymemory(text: str, tl: str) -> str:
    """Fallback backend: MyMemory free API (explicit it->tl language pair)."""
    params = urllib.parse.urlencode({"q": text, "langpair": "it|" + tl})
    req = urllib.request.Request(
        _MM_URL + "?" + params,
        headers={"User-Agent": "Mozilla/5.0 (WorldFin local i18n)"},
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    out = str((data.get("responseData") or {}).get("translatedText") or "").strip()
    if not out:
        return ""
    up = out.upper()
    if "MYMEMORY WARNING" in up or "QUERY LENGTH LIMIT" in up or "DO NOT MEANING" in up:
        return ""
    return out


def _translate_free(text: str, tl: str) -> str:
    """gtx first (auto-detect), MyMemory fallback. Returns '' on total failure."""
    try:
        out = _gtx(text, tl)
        if out and out.strip() != text.strip():
            return out
    except Exception:
        pass
    try:
        return _mymemory(text, tl)
    except Exception:
        return ""


def _eligible(text: str) -> bool:
    t = str(text or "").strip()
    if len(t) < _MIN_CHARS or len(t) > _MAX_CHARS:
        return False
    # pure numbers / symbols / punctuation -> nothing to translate
    if not any(ch.isalpha() for ch in t):
        return False
    return True


def translate_text(text, lang: str) -> str:
    """Translate a single string. Returns the original on any problem.

    Long texts (AI replies) are split on blank lines and translated
    paragraph by paragraph, then rejoined.
    """
    text = str(text or "")
    lang = str(lang or "en").lower()
    if not text.strip():
        return text
    tl = _TL.get(lang)
    if not tl:
        return text
    if len(text) > _MAX_CHARS:
        parts = text.split("\n\n")
        return "\n\n".join(
            (translate_text(p, lang) if (p.strip() and len(p) <= _MAX_CHARS) else p)
            for p in parts
        )
    if not _eligible(text):
        return text
    key = _key(text, lang)
    c = _cache()
    hit = c.get(key)
    if hit is not None:
        return hit
    out = _translate_free(text, tl)
    if not out:
        return text
    if not out or out.strip() == text.strip():
        return text if not out else out
    with _LOCK:
        c[key] = out
    _save_cache()
    return out


def translate_texts(texts, lang: str) -> list:
    """Translate a list of strings (parallel, cached). Order preserved."""
    lang = str(lang or "en").lower()
    texts = [str(t or "") for t in (texts or [])]
    if not texts:
        return []
    tl = _TL.get(lang)
    if not tl:
        return texts
    c = _cache()
    results: list = [None] * len(texts)
    pending = []
    for i, t in enumerate(texts):
        if not _eligible(t):
            # very long texts go through translate_text (paragraph chunking)
            if str(t).strip() and len(t) <= _MAX_CHARS * 4 and any(ch.isalpha() for ch in t):
                try:
                    results[i] = translate_text(t, lang)
                except Exception:
                    results[i] = t
            else:
                results[i] = t
            continue
        key = _key(t, lang)
        hit = c.get(key)
        if hit is not None:
            results[i] = hit
        else:
            pending.append((i, t, key))
    if pending:
        futs = {}
        for i, t, key in pending:
            futs[_POOL.submit(_translate_free, t, tl)] = (i, t, key)
        changed = False
        for fut in _cf.as_completed(futs):
            i, t, key = futs[fut]
            try:
                out = fut.result()
            except Exception:
                out = ""
            if out:
                results[i] = out
                with _LOCK:
                    c[key] = out
                changed = True
            else:
                results[i] = t
        if changed:
            _save_cache()
    for i in range(len(results)):
        if results[i] is None:
            results[i] = texts[i]
    return results