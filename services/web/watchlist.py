"""worldfin — persistent watchlist with atomic writes."""
import json, os, tempfile


def _write(path, lst):
    d = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".wl_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(lst, f)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except Exception:
                pass


def get(path):
    try:
        with open(path, encoding="utf-8") as f:
            return sorted(set(json.load(f)))
    except Exception:
        return []


def add(sym, path):
    sym = str(sym).strip().upper()
    if not sym:
        return False
    w = set(get(path))
    added = sym not in w
    w.add(sym)
    _write(path, sorted(w))
    return added


def remove(sym, path):
    sym = str(sym).strip().upper()
    w = set(get(path))
    had = sym in w
    w.discard(sym)
    if had:
        _write(path, sorted(w))
    return had
