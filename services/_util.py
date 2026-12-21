"""Shared helpers: input sanitization + resilient HTTP for worldfin services."""
import logging
import re
import time

logger = logging.getLogger("worldfin")

_SYM_RE = re.compile(r"[^A-Za-z0-9.=^_-]+")
SYM_MAX_LEN = 24


def sanitize_sym(sym) -> str:
    """Whitelist-only symbol sanitizer (audit #13).

    Keeps [A-Za-z0-9 . = ^ _ -], drops everything else, prevents dot-traversal
    ('..' or leading '.'), and caps length at 24.
    Result is safe to interpolate into file paths, glob patterns, and URLs.
    Empty/None input -> "".
    """
    if not sym:
        return ""
    s = _SYM_RE.sub("", str(sym))
    while ".." in s:
        s = s.replace("..", "")
    s = s.lstrip(".")
    return s[:SYM_MAX_LEN]


# ------------------------------------------------------------------
# Category inference for download-on-demand (Section B, audit B2)
# ------------------------------------------------------------------
_INDEX_SYMS = {"GSPC", "IXIC", "DJI", "RUT", "VIX", "STOXX50E", "NDX", "SPX"}
_MACRO_IDS = {
    "CPIAUCSL", "FEDFUNDS", "UNRATE", "T10Y2Y", "DGS10", "GDP",
    "DGS10YR", "CPI", "UNEMP",
}


def guess_category(sym) -> str:
    """Heuristic category inference for download-on-demand (audit B2).

    Pure string logic, no I/O. Suffix rules first, then known index/macro
    symbols, default equity. Used by /resolve when a symbol is not yet in the
    lake so ingestion can be asked to pull it under the correct source.
    """
    s = sanitize_sym(str(sym or "")).strip().upper()
    if not s:
        return "equity"
    bare = s.lstrip("^")
    if s.endswith("=F"):
        return "commodity"
    if s.endswith("-USD"):
        return "crypto"
    if s.endswith("=X"):
        return "fx"
    if bare in _INDEX_SYMS or s in _INDEX_SYMS:
        return "index"
    if s in _MACRO_IDS or bare in _MACRO_IDS:
        return "macro"
    return "equity"


class PullerError(Exception):
    """Permanent puller failure with a machine-readable reason."""

    def __init__(self, reason: str, detail: str = ""):
        self.reason = reason  # rate_limit | bad_symbol | network | parse | auth
        self.detail = detail
        super().__init__(f"{reason}: {detail}")


def _transient(e) -> bool:
    import requests as _rq
    if isinstance(e, (_rq.Timeout, _rq.ConnectionError)):
        return True
    resp = getattr(e, "response", None)
    code = getattr(resp, "status_code", None)
    return isinstance(e, _rq.HTTPError) and (code == 429 or (code is not None and 500 <= code < 600))


def classify_http_error(e) -> PullerError:
    """Map a requests exception onto a classified PullerError."""
    import requests as _rq
    if isinstance(e, _rq.HTTPError):
        code = getattr(getattr(e, "response", None), "status_code", None)
        if code == 429:
            return PullerError("rate_limit", f"HTTP {code}")
        if code in (401, 403):
            return PullerError("auth", f"HTTP {code}")
        if code is not None and 500 <= code < 600:
            return PullerError("network", f"HTTP {code}")
        return PullerError("bad_symbol", f"HTTP {code}")
    if isinstance(e, _rq.Timeout):
        return PullerError("network", "timeout")
    if isinstance(e, _rq.ConnectionError):
        return PullerError("network", e.__class__.__name__)
    return PullerError("parse", f"{e.__class__.__name__}: {e}")


_BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")


def retry_get(url, *, retries=3, backoff=1.0, timeout=25, headers=None, params=None):
    """requests.get with bounded retries + exponential backoff on transient failures.

    Retries HTTP 429/5xx and Timeout/ConnectionError only. When all attempts are
    exhausted it raises the classified PullerError of the LAST attempt (never a raw exception).
    """
    last = None
    for attempt in range(retries):
        try:
            import requests as _rq
            h = dict(headers or {})
            h.setdefault("User-Agent", _BROWSER_UA)
            h.setdefault("Accept-Language", "en-US,en;q=0.9")
            return _rq.get(url, headers=h, params=params, timeout=timeout)
        except Exception as e:  # noqa: BLE001 - classified below
            last = e
            if not _transient(e) or attempt == retries - 1:
                break
            time.sleep(backoff * (2 ** attempt))
    raise classify_http_error(last)


def configure_logging(log_dir=None):
    """Idempotent root-logging setup: stderr + logs/app.log."""
    import os
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    root = logging.getLogger()
    if getattr(root, "_worldfin_cfg", False):
        return
    handlers = [logging.StreamHandler()]
    try:
        d = log_dir or "logs"
        os.makedirs(d, exist_ok=True)
        fh = logging.FileHandler(os.path.join(d, "app.log"))
        handlers.append(fh)
    except Exception:
        pass
    for h in handlers:
        h.setFormatter(fmt)
    root.handlers = handlers
    root.setLevel(logging.INFO)
    root._worldfin_cfg = True


FALLBACK_CATALOG = {
    "index": [("GSPC", "S&P 500"), ("IXIC", "Nasdaq Comp"), ("DJI", "Dow Jones")],
    "commodity": [("CL=F", "WTI crude"), ("BZ=F", "Brent"), ("GC=F", "Gold")],
    "crypto": [("BTC-USD", "Bitcoin"), ("ETH-USD", "Ethereum")],
    "fx": [("EURUSD=X", "EUR/USD"), ("GBPUSD", "GBP/USD")],
}
