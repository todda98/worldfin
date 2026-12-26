"""Optional loader for private WorldFin Pro modules (`worldfin_pro/`).

WorldFin uses an Open-Core architecture:
- The public repository (`todda98/worldfin`) contains the open-source core terminal
  (Fair Value, Solidity, Seasonality, Pattern, OBOS, SMC, Macro Cycles, FIRE, Screener).
- Optional Pro / server-managed modules (AI Council, Paper Portfolio execution,
  STOCK Act live sync, Auth/Waitlist/Licensing, SMTP/Telegram Notifications) live in
  the private `worldfin_pro/` directory on hosted deployments.

When `worldfin_pro/` is present locally, `install_pro_aliases()` exposes its modules
under `services.web.<name>` so existing code runs seamlessly.
When absent, `is_pro_available()` returns False and the core runs cleanly without login gates.
"""
from __future__ import annotations

import importlib.util
import os
import sys
from types import ModuleType
from typing import Optional

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PRO_DIR = os.path.join(_REPO_ROOT, "worldfin_pro")
PRO_MODULES = (
    "notifications",
    "paper_portfolio",
    "political_trades",
    "ai_advisor",
    "auth_waitlist",
)

_INSTALLED = False


def has_pro_module(name: str) -> bool:
    """Return True if the named module exists in `worldfin_pro/` or `services/web/`."""
    if os.path.isfile(os.path.join(PRO_DIR, f"{name}.py")):
        return True
    local_web = os.path.dirname(os.path.abspath(__file__))
    return os.path.isfile(os.path.join(local_web, f"{name}.py"))


def is_pro_available() -> bool:
    """Return True if the private `worldfin_pro/` bundle is installed."""
    return os.path.isdir(PRO_DIR) and any(
        os.path.isfile(os.path.join(PRO_DIR, f"{m}.py")) for m in PRO_MODULES
    )


def load_pro_module(name: str) -> Optional[ModuleType]:
    """Dynamically load a module from `worldfin_pro/<name>.py` and register its alias."""
    full_name = f"services.web.{name}"
    if full_name in sys.modules:
        return sys.modules[full_name]
    path = os.path.join(PRO_DIR, f"{name}.py")
    if not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location(full_name, path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full_name] = mod
    spec.loader.exec_module(mod)
    return mod


def install_pro_aliases() -> bool:
    """Pre-register any private `worldfin_pro/` modules under `services.web.*`."""
    global _INSTALLED
    if _INSTALLED:
        return is_pro_available()
    _INSTALLED = True
    if not is_pro_available():
        return False
    # Load in dependency order (notifications -> auth_waitlist, paper_portfolio -> ai_advisor)
    for name in PRO_MODULES:
        try:
            load_pro_module(name)
        except Exception:
            # Leave non-critical optional Pro module unloaded on error
            sys.modules.pop(f"services.web.{name}", None)
    return True
