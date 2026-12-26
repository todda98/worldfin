"""Optional loader for private WorldFin Pro modules (`worldfin_pro/`).

WorldFin uses an Open-Core architecture:
- The public repository (`todda98/worldfin`) contains the open-source core terminal
  (Fair Value, Solidity, Seasonality, Pattern, OBOS, SMC, Macro Cycles, FIRE, Screener).
- Optional Pro / server-managed modules (AI Council, Paper Portfolio execution,
  STOCK Act live sync, Auth/Waitlist/Licensing, SMTP/Telegram Notifications) live in
  the private `worldfin_pro/` repository on hosted deployments.

Set `WORLDFIN_DISABLE_PRO=1` (or `true`/`yes`) to run strictly in Open-Source Core mode
even when `worldfin_pro/` is present locally.
"""
from __future__ import annotations

import importlib.util
import os
import sys
from types import ModuleType
from typing import Dict, Optional

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PRO_DIR = os.path.join(_REPO_ROOT, "worldfin_pro")
PRO_MODULES = (
    "notifications",
    "paper_portfolio",
    "political_trades",
    "ai_advisor",
    "auth_waitlist",
    "fundamentals",
    "fair_value",
    "solidity",
    "seasonality",
    "pattern",
)

_INSTALLED = False
_LOADED_MODULES: Dict[str, bool] = {}


def is_pro_disabled() -> bool:
    """Return True when `WORLDFIN_DISABLE_PRO` forces Core-only mode."""
    val = os.environ.get("WORLDFIN_DISABLE_PRO", "").strip().lower()
    return val in {"1", "true", "yes", "on"}


def has_pro_module(name: str) -> bool:
    """Return True if the named module exists and Pro mode is enabled."""
    if is_pro_disabled():
        return False
    if name in _LOADED_MODULES:
        return bool(_LOADED_MODULES[name])
    if os.path.isfile(os.path.join(PRO_DIR, f"{name}.py")):
        return True
    local_web = os.path.dirname(os.path.abspath(__file__))
    return os.path.isfile(os.path.join(local_web, f"{name}.py"))


def is_pro_available() -> bool:
    """Return True if Pro mode is enabled and the private `worldfin_pro/` bundle is installed."""
    if is_pro_disabled():
        return False
    return os.path.isdir(PRO_DIR) and any(
        os.path.isfile(os.path.join(PRO_DIR, f"{m}.py")) for m in PRO_MODULES
    )


def get_pro_capabilities() -> Dict[str, object]:
    """Return runtime Open-Core capability flags for the frontend and diagnostics."""
    disabled = is_pro_disabled()
    modules = {m: (False if disabled else has_pro_module(m)) for m in PRO_MODULES}
    return {
        "ok": True,
        "pro_available": (False if disabled else any(modules.values())),
        "pro_disabled": disabled,
        "modules": modules,
    }


def load_pro_module(name: str) -> Optional[ModuleType]:
    """Dynamically load a module from `worldfin_pro/<name>.py` and register its alias."""
    if is_pro_disabled():
        return None
    full_name = f"services.web.{name}"
    if full_name in sys.modules:
        _LOADED_MODULES[name] = True
        return sys.modules[full_name]
    path = os.path.join(PRO_DIR, f"{name}.py")
    if not os.path.isfile(path):
        _LOADED_MODULES[name] = False
        return None
    spec = importlib.util.spec_from_file_location(full_name, path)
    if spec is None or spec.loader is None:
        _LOADED_MODULES[name] = False
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full_name] = mod
    spec.loader.exec_module(mod)
    _LOADED_MODULES[name] = True
    return mod


def install_pro_aliases() -> bool:
    """Pre-register any private `worldfin_pro/` modules under `services.web.*`."""
    global _INSTALLED
    if is_pro_disabled():
        _INSTALLED = True
        for name in PRO_MODULES:
            _LOADED_MODULES[name] = False
        return False
    if _INSTALLED:
        return is_pro_available()
    _INSTALLED = True
    if not is_pro_available():
        for name in PRO_MODULES:
            _LOADED_MODULES[name] = False
        return False
    for name in PRO_MODULES:
        try:
            loaded = load_pro_module(name)
            _LOADED_MODULES[name] = loaded is not None
        except Exception:
            _LOADED_MODULES[name] = False
            sys.modules.pop(f"services.web.{name}", None)
    return is_pro_available()
