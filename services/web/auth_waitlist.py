"""Authentication, Access Keys & Waitlist Management Engine for WorldFin.

Operates locally using SQLite with WAL mode (zero latency, zero cloud dependency, rock-solid concurrency).
Provides:
1. Waitlist registration & CSV export for early-access leads.
2. Master Admin Key for administrator.
3. Custom Access Keys (Beta Passes / VIP codes) with usage limits for distributed access.
4. Fast session tokens stored in SQLite with automatic validation.
"""
from __future__ import annotations

import csv
import hashlib
import hmac
import io
import logging
import os
import re
import secrets
import sqlite3
import time
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel

from services.web.notifications import (
    dispatch_waitlist_notification,
    dispatch_new_user_notification,
    load_config,
    CONFIG_FILE,
)

logger = logging.getLogger("worldfin.auth")

_DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "lake", "access.db")
_MASTER_KEY = os.environ.get("WORLDFIN_ADMIN_KEY", "").strip().upper()
_EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+-]{1,64}@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+$")


def _master_key() -> str:
    return (os.environ.get("WORLDFIN_ADMIN_KEY", "").strip() or _MASTER_KEY).upper()


def _csv_safe(val: Any) -> str:
    """Prevent CSV formula injection (=, +, -, @, tab, CR) when opened in spreadsheets."""
    s = "" if val is None else str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s

router = APIRouter(prefix="/api", tags=["Auth & Waitlist"])


def _get_db() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(_DB_PATH), exist_ok=True)
    conn = sqlite3.connect(_DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def init_auth_db():
    """Initialize SQLite tables for waitlist, access keys, and sessions."""
    with _get_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS waitlist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL COLLATE NOCASE,
                investor_type TEXT DEFAULT 'Retail',
                ip TEXT,
                status TEXT DEFAULT 'pending',
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS access_keys (
                key_code TEXT PRIMARY KEY COLLATE NOCASE,
                label TEXT NOT NULL,
                is_admin INTEGER DEFAULT 0,
                max_uses INTEGER DEFAULT 1,
                used_count INTEGER DEFAULT 0,
                is_active INTEGER DEFAULT 1,
                expires_at INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                key_code TEXT NOT NULL,
                is_admin INTEGER DEFAULT 0,
                label TEXT,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL COLLATE NOCASE,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                password_salt TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'member',
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at INTEGER NOT NULL,
                last_login_at INTEGER
            );

            CREATE TABLE IF NOT EXISTS license_activations (
                key_code TEXT NOT NULL COLLATE NOCASE,
                machine_id TEXT NOT NULL,
                app_version TEXT DEFAULT '',
                first_seen_at INTEGER NOT NULL,
                last_seen_at INTEGER NOT NULL,
                PRIMARY KEY (key_code, machine_id)
            );
        """)

        # Ensure Master Admin Key exists (never seed a hardcoded public default key)
        if _MASTER_KEY:
            cur = conn.execute("SELECT key_code FROM access_keys WHERE key_code = ?", (_MASTER_KEY,))
            if not cur.fetchone():
                conn.execute(
                    "INSERT INTO access_keys (key_code, label, is_admin, max_uses, used_count, is_active) VALUES (?, ?, 1, -1, 0, 1)",
                    (_MASTER_KEY, "WorldFin Admin")
                )
        else:
            cur = conn.execute("SELECT COUNT(*) FROM access_keys WHERE is_admin = 1 AND is_active = 1")
            if cur.fetchone()[0] == 0:
                generated_key = f"WF-ADMIN-{secrets.token_hex(12).upper()}"
                conn.execute(
                    "INSERT INTO access_keys (key_code, label, is_admin, max_uses, used_count, is_active) VALUES (?, ?, 1, -1, 0, 1)",
                    (generated_key, "WorldFin Admin (Auto-Generated)")
                )
                logger.warning(
                    "[SECURITY] WORLDFIN_ADMIN_KEY not set in .env. Generated one-time admin key in lake/access.db. "
                    "Set WORLDFIN_ADMIN_KEY in .env to a strong secret before exposing this server publicly."
                )
        conn.commit()


# Initialize schema on load
def _migrate_auth_db():
    with _get_db() as conn:
        for stmt in (
            "ALTER TABLE access_keys ADD COLUMN expires_at INTEGER DEFAULT 0",
            "ALTER TABLE access_keys ADD COLUMN max_devices INTEGER DEFAULT 2",
        ):
            try:
                conn.execute(stmt)
                conn.commit()
            except Exception:
                pass
_migrate_auth_db()
init_auth_db()


# ---------------- Models ----------------

class WaitlistJoinRequest(BaseModel):
    email: str
    investor_type: Optional[str] = "Retail"
    notes: Optional[str] = None


class RedeemKeyRequest(BaseModel):
    key: str


class RegisterRequest(BaseModel):
    email: str
    password: str
    display_name: Optional[str] = None


class LoginRequest(BaseModel):
    email: str
    password: str


class LicenseVerifyRequest(BaseModel):
    key: str
    machine_id: str
    app_version: Optional[str] = "1.1.0"


def _license_signing_secret() -> bytes:
    env_sec = (
        os.environ.get("WORLDFIN_LICENSE_SECRET", "").strip()
        or os.environ.get("WORLDFIN_ADMIN_KEY", "").strip()
    )
    if env_sec:
        return env_sec.encode("utf-8")
    # Deterministic per-installation secret derived from the admin key stored locally
    with _get_db() as conn:
        row = conn.execute(
            "SELECT key_code FROM access_keys WHERE is_admin = 1 ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
    base = row["key_code"] if row else "worldfin-local-license"
    return hashlib.sha256(f"wf-license:{base}".encode("utf-8")).digest()


def _sign_license_lease(key_code: str, machine_id: str, tier: str, expires_at: int) -> str:
    payload = f"{key_code}|{machine_id}|{tier}|{expires_at}"
    sig = hmac.new(_license_signing_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{expires_at}.{sig}"


_PBKDF2_ITERS = 210_000


def _hash_password(password: str, salt_hex: Optional[str] = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERS)
    return digest.hex(), salt.hex()


def _verify_password(password: str, pwd_hash: str, salt_hex: str) -> bool:
    try:
        calc, _ = _hash_password(password, salt_hex)
        return hmac.compare_digest(calc, pwd_hash)
    except Exception:
        return False


def _issue_session(conn: sqlite3.Connection, key_code: str, is_admin: int, label: str, request: Request, response: Response) -> str:
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    expires_at = now + (30 * 24 * 3600)
    conn.execute(
        "INSERT INTO sessions (token, key_code, is_admin, label, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
        (token, key_code, int(is_admin), label, now, expires_at),
    )
    is_https = (
        request.url.scheme == "https"
        or (request.headers.get("x-forwarded-proto") or "").lower() == "https"
    )
    response.set_cookie(
        key="wf_session",
        value=token,
        max_age=30 * 24 * 3600,
        httponly=True,
        secure=is_https,
        samesite="lax",
        path="/",
    )
    return token


class CreateKeyRequest(BaseModel):
    key_code: Optional[str] = None
    label: str
    max_uses: Optional[int] = 1
    is_admin: Optional[bool] = False
    expires_in_days: Optional[int] = 30


# ---------------- Helpers ----------------

def _extract_token(authorization: Optional[str], request: Request) -> Optional[str]:
    if authorization and authorization.startswith("Bearer "):
        return authorization.split("Bearer ", 1)[1].strip()
    # Fallback to cookie
    return request.cookies.get("wf_session")


def _verify_session(token: Optional[str]) -> Optional[Dict[str, Any]]:
    if not token:
        return None
    with _get_db() as conn:
        row = conn.execute(
            """
            SELECT s.token, s.key_code, s.is_admin, s.label, s.expires_at,
                   k.is_active AS key_active, k.expires_at AS key_expires_at
            FROM sessions s
            LEFT JOIN access_keys k ON k.key_code = s.key_code
            WHERE s.token = ?
            """,
            (token,)
        ).fetchone()
        if not row:
            return None
        now = time.time()
        key_code = str(row["key_code"] or "")
        if key_code.startswith("user:"):
            try:
                uid = int(key_code.split(":", 1)[1])
            except ValueError:
                uid = -1
            urow = conn.execute("SELECT is_active FROM users WHERE id = ?", (uid,)).fetchone()
            if now > row["expires_at"] or not urow or not urow["is_active"]:
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                conn.commit()
                return None
        else:
            key_expired = bool(row["key_expires_at"] and now > row["key_expires_at"])
            if now > row["expires_at"] or not row["key_active"] or key_expired:
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                conn.commit()
                return None
        return {
            "token": row["token"],
            "key_code": row["key_code"],
            "is_admin": row["is_admin"],
            "label": row["label"],
            "expires_at": row["expires_at"],
        }


def _require_admin(authorization: Optional[str], request: Request) -> Dict[str, Any]:
    token = _extract_token(authorization, request)
    session = _verify_session(token)
    if not session or not session.get("is_admin"):
        raise HTTPException(status_code=403, detail="Accesso riservato all'amministratore.")
    return session


# ---------------- Public API Endpoints ----------------

def _get_client_ip(request: Optional[Request]) -> str:
    """Resolve real client IP safely behind Cloudflare Tunnel / local reverse proxy."""
    if not request:
        return "unknown"
    host = request.client.host if request.client else "unknown"
    if host in ("127.0.0.1", "::1", "localhost"):
        cf_ip = (request.headers.get("cf-connecting-ip") or "").strip()
        if cf_ip:
            return cf_ip[:64]
        xff = (request.headers.get("x-forwarded-for") or "").strip()
        if xff:
            return xff.split(",")[0].strip()[:64]
    return host


_WAITLIST_RATE: Dict[str, List[float]] = {}


def _check_waitlist_rate_limit(ip: str):
    now = time.time()
    hits = [t for t in _WAITLIST_RATE.get(ip, []) if now - t < 600]
    _WAITLIST_RATE[ip] = hits
    if len(hits) >= 5:
        raise HTTPException(status_code=429, detail="Troppi tentativi recenti. Riprova tra qualche minuto.")
    hits.append(now)


@router.post("/waitlist/join")
def join_waitlist(req: WaitlistJoinRequest, request: Request):
    """Register an email address to the early-access waitlist."""
    client_ip = _get_client_ip(request)
    _check_waitlist_rate_limit(client_ip)

    email = str(req.email).strip().lower()
    if len(email) > 254 or not _EMAIL_RE.fullmatch(email):
        raise HTTPException(status_code=400, detail="Indirizzo email non valido.")

    inv_type = re.sub(r"[<>\"'\r\n\t]", "", (req.investor_type or "Retail").strip())[:64] or "Retail"
    notes_clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", (req.notes or "").strip())[:500]

    with _get_db() as conn:
        try:
            conn.execute(
                "INSERT INTO waitlist (email, investor_type, ip, notes) VALUES (?, ?, ?, ?)",
                (email, inv_type, client_ip, notes_clean)
            )
            conn.commit()
            pos = conn.execute("SELECT COUNT(*) FROM waitlist").fetchone()[0]

            # Trigger background notification to admin (Email / Telegram)
            try:
                dispatch_waitlist_notification(email, inv_type, client_ip, pos, notes_clean)
            except Exception as ex:
                logger.error(f"[WAITLIST] Errore dispatch notifica: {ex}")

            return {
                "ok": True,
                "message": f"Congratulazioni! Sei in lista d'attesa (Posizione #{pos}). Ti invieremo un invito appena apriremo nuovi slot.",
                "position": pos
            }
        except sqlite3.IntegrityError:
            # Already exists
            return {
                "ok": True,
                "already_registered": True,
                "message": "Sei già registrato nella lista d'attesa! Riceverai l'invito all'indirizzo indicato."
            }


_FAILED_REDEEMS: Dict[str, List[float]] = {}

def _check_rate_limit(ip: str):
    now = time.time()
    attempts = [t for t in _FAILED_REDEEMS.get(ip, []) if now - t < 300]
    _FAILED_REDEEMS[ip] = attempts
    if len(attempts) >= 5:
        raise HTTPException(status_code=429, detail="Troppi tentativi errati di attivazione chiave. Riprova tra 15 minuti.")

def _record_failed_attempt(ip: str):
    now = time.time()
    attempts = [t for t in _FAILED_REDEEMS.get(ip, []) if now - t < 300]
    attempts.append(now)
    _FAILED_REDEEMS[ip] = attempts

@router.post("/auth/redeem-key")
def redeem_key(req: RedeemKeyRequest, response: Response, request: Request):
    """Validate an access key or master admin key and issue a 30-day session token with rate limiting and expiry check."""
    client_ip = _get_client_ip(request)
    _check_rate_limit(client_ip)

    key = str(req.key).strip().upper()
    if not key:
        raise HTTPException(status_code=400, detail="Chiave d'accesso mancante.")

    with _get_db() as conn:
        row = conn.execute(
            "SELECT key_code, label, is_admin, max_uses, used_count, is_active, expires_at FROM access_keys WHERE key_code = ?",
            (key,)
        ).fetchone()

        if not row:
            _record_failed_attempt(client_ip)
            raise HTTPException(status_code=401, detail="Chiave d'accesso non valida o inesistente.")

        row_dict = dict(row)
        expires_at = row_dict.get("expires_at") or 0
        if expires_at and int(time.time()) > expires_at:
            raise HTTPException(status_code=403, detail="Questa chiave d'accesso è scaduta.")

        if not row["is_active"]:
            raise HTTPException(status_code=403, detail="Questa chiave d'accesso è stata disattivata.")

        max_u = row["max_uses"]
        used_u = row["used_count"]
        if max_u != -1 and used_u >= max_u:
            raise HTTPException(status_code=403, detail="Questa chiave d'accesso ha raggiunto il limite massimo di utilizzi.")

        # Increment usage
        conn.execute("UPDATE access_keys SET used_count = used_count + 1 WHERE key_code = ?", (key,))

        # Create 30-day session token
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        expires_at = now + (30 * 24 * 3600)  # 30 days
        conn.execute(
            "INSERT INTO sessions (token, key_code, is_admin, label, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
            (token, key, row["is_admin"], row["label"], now, expires_at)
        )
        conn.commit()

        # Set hardened session cookie (HttpOnly prevents XSS token theft; Secure on HTTPS)
        is_https = (
            request.url.scheme == "https"
            or (request.headers.get("x-forwarded-proto") or "").lower() == "https"
        )
        response.set_cookie(
            key="wf_session",
            value=token,
            max_age=30 * 24 * 3600,
            httponly=True,
            secure=is_https,
            samesite="lax",
            path="/"
        )

        return {
            "ok": True,
            "token": token,
            "is_admin": bool(row["is_admin"]),
            "label": row["label"],
            "message": "Accesso autorizzato con successo!"
        }


@router.post("/auth/register")
def auth_register(req: RegisterRequest, response: Response, request: Request):
    """Create a standard member account (PBKDF2-HMAC-SHA256) and sign in immediately."""
    client_ip = _get_client_ip(request)
    _check_rate_limit(client_ip)

    email = str(req.email or "").strip().lower()
    if not _EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    password = str(req.password or "")
    if len(password) < 8 or len(password) > 128:
        raise HTTPException(status_code=400, detail="Password must be between 8 and 128 characters.")
    display_name = str(req.display_name or "").strip()[:60] or email.split("@")[0][:40]

    pwd_hash, salt_hex = _hash_password(password)
    now = int(time.time())
    with _get_db() as conn:
        exists = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")
        cur = conn.execute(
            "INSERT INTO users (email, display_name, password_hash, password_salt, role, is_active, created_at, last_login_at) VALUES (?, ?, ?, ?, 'member', 1, ?, ?)",
            (email, display_name, pwd_hash, salt_hex, now, now),
        )
        user_id = cur.lastrowid
        token = _issue_session(conn, f"user:{user_id}", 0, display_name, request, response)
        total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        conn.commit()
    try:
        dispatch_new_user_notification(email, display_name, client_ip, total_users)
    except Exception as ex:
        logger.error(f"[AUTH] Errore dispatch notifica nuovo account: {ex}")
    return {
        "ok": True,
        "token": token,
        "is_admin": False,
        "label": display_name,
        "email": email,
        "message": "Account created successfully.",
    }


@router.post("/auth/login")
def auth_login(req: LoginRequest, response: Response, request: Request):
    """Authenticate an existing email+password account with timing-safe verification."""
    client_ip = _get_client_ip(request)
    _check_rate_limit(client_ip)

    email = str(req.email or "").strip().lower()
    password = str(req.password or "")
    if not email or not password:
        raise HTTPException(status_code=400, detail="Email and password are required.")

    with _get_db() as conn:
        row = conn.execute(
            "SELECT id, email, display_name, password_hash, password_salt, role, is_active FROM users WHERE email = ?",
            (email,),
        ).fetchone()
        if not row or not _verify_password(password, row["password_hash"], row["password_salt"]):
            _record_failed_attempt(client_ip)
            raise HTTPException(status_code=401, detail="Invalid email or password.")
        if not row["is_active"]:
            raise HTTPException(status_code=403, detail="This account has been deactivated.")

        now = int(time.time())
        conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now, row["id"]))
        is_admin = 1 if str(row["role"]).lower() == "admin" else 0
        token = _issue_session(conn, f"user:{row['id']}", is_admin, row["display_name"], request, response)
        conn.commit()
    return {
        "ok": True,
        "token": token,
        "is_admin": bool(is_admin),
        "label": row["display_name"],
        "email": row["email"],
        "message": "Signed in successfully.",
    }


@router.post("/license/verify")
def verify_license(req: LicenseVerifyRequest, request: Request):
    """Verify a WorldFin Pro / Access key for a desktop install and bind an anonymous machine_id."""
    client_ip = _get_client_ip(request)
    _check_rate_limit(client_ip)

    key = str(req.key or "").strip().upper()
    machine_id = re.sub(r"[^a-zA-Z0-9_-]", "", str(req.machine_id or "").strip())[:128]
    if not key or not machine_id:
        raise HTTPException(status_code=400, detail="License key and machine_id are required.")

    app_ver = re.sub(r"[^a-zA-Z0-9._-]", "", str(req.app_version or "").strip())[:32]
    now = int(time.time())

    with _get_db() as conn:
        row = conn.execute(
            "SELECT key_code, label, is_admin, is_active, expires_at, max_devices FROM access_keys WHERE key_code = ?",
            (key,),
        ).fetchone()
        if not row:
            _record_failed_attempt(client_ip)
            raise HTTPException(status_code=401, detail="Invalid license key.")

        row_d = dict(row)
        if not row_d.get("is_active"):
            raise HTTPException(status_code=403, detail="This license key has been revoked.")
        key_exp = int(row_d.get("expires_at") or 0)
        if key_exp and now > key_exp:
            raise HTTPException(status_code=403, detail="This license key has expired.")

        max_dev = int(row_d.get("max_devices") if row_d.get("max_devices") is not None else 2)
        existing = conn.execute(
            "SELECT 1 FROM license_activations WHERE key_code = ? AND machine_id = ?",
            (key, machine_id),
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE license_activations SET last_seen_at = ?, app_version = ? WHERE key_code = ? AND machine_id = ?",
                (now, app_ver, key, machine_id),
            )
        else:
            used_dev = conn.execute(
                "SELECT COUNT(*) FROM license_activations WHERE key_code = ?",
                (key,),
            ).fetchone()[0]
            if max_dev != -1 and used_dev >= max_dev:
                raise HTTPException(
                    status_code=403,
                    detail=f"Device activation limit reached ({used_dev}/{max_dev}).",
                )
            conn.execute(
                "INSERT INTO license_activations (key_code, machine_id, app_version, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?)",
                (key, machine_id, app_ver, now, now),
            )
        used_after = conn.execute(
            "SELECT COUNT(*) FROM license_activations WHERE key_code = ?",
            (key,),
        ).fetchone()[0]
        conn.commit()

    tier = "admin" if row_d.get("is_admin") else "pro"
    lease_expires = now + (7 * 24 * 3600)
    if key_exp:
        lease_expires = min(lease_expires, key_exp)
    lease_token = _sign_license_lease(key, machine_id, tier, lease_expires)

    return {
        "ok": True,
        "valid": True,
        "tier": tier,
        "label": row_d.get("label") or "Pro User",
        "expires_at": key_exp,
        "lease_token": lease_token,
        "lease_expires_at": lease_expires,
        "max_devices": max_dev,
        "used_devices": used_after,
    }


@router.get("/auth/status")
def auth_status(request: Request, authorization: Optional[str] = Header(None)):
    """Check whether the current visitor is authenticated and whether they have admin rights."""
    token = _extract_token(authorization, request)
    session = _verify_session(token)
    if not session:
        return {"ok": True, "authenticated": False, "is_admin": False}
    return {
        "ok": True,
        "authenticated": True,
        "is_admin": bool(session["is_admin"]),
        "label": session.get("label", "Utente Autorizzato")
    }


@router.post("/auth/logout")
def auth_logout(request: Request, response: Response, authorization: Optional[str] = Header(None)):
    """Invalidate session token and remove cookie."""
    token = _extract_token(authorization, request)
    if token:
        with _get_db() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            conn.commit()
    response.delete_cookie("wf_session", path="/")
    return {"ok": True, "message": "Disconnesso con successo."}


@router.post("/auth/delete-account")
def auth_delete_account(request: Request, response: Response, authorization: Optional[str] = Header(None)):
    """GDPR Art. 17: Right to Erasure (Right to be Forgotten).
    Deletes the current user's session, invalidates access key, and deletes waitlist entry.
    """
    token = _extract_token(authorization, request)
    session = _verify_session(token)
    if not session:
        raise HTTPException(status_code=401, detail="Sessione non valida o scaduta.")

    if session.get("is_admin") and (session.get("key_code") or "").upper() == _master_key():
        raise HTTPException(status_code=400, detail="L'account Master Admin principale non può essere eliminato dall'interfaccia (protezione di sistema).")

    key_code = session.get("key_code")
    with _get_db() as conn:
        # Delete session
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        # If email+password user account, delete user record and all their sessions
        if key_code and str(key_code).startswith("user:"):
            try:
                uid = int(str(key_code).split(":", 1)[1])
                conn.execute("DELETE FROM users WHERE id = ?", (uid,))
                conn.execute("DELETE FROM sessions WHERE key_code = ?", (key_code,))
            except ValueError:
                pass
        # Delete single-use personal access key if not admin (do not revoke shared multi-use keys)
        elif key_code and not session.get("is_admin"):
            krow = conn.execute("SELECT max_uses FROM access_keys WHERE key_code = ?", (key_code,)).fetchone()
            if krow and krow["max_uses"] == 1:
                conn.execute("DELETE FROM access_keys WHERE key_code = ?", (key_code,))
                conn.execute("DELETE FROM sessions WHERE key_code = ?", (key_code,))
        # Delete waitlist entry matching label if it's an email
        label = session.get("label", "")
        if "@" in label:
            conn.execute("DELETE FROM waitlist WHERE email = ?", (label.lower().strip(),))
        conn.commit()

    response.delete_cookie("wf_session", path="/")
    return {"ok": True, "message": "Il tuo account e tutti i dati associati sono stati eliminati definitivamente a norma GDPR."}


@router.post("/waitlist/unsubscribe")
def waitlist_unsubscribe(request: Request, email: str = Query(...)):
    """GDPR Art. 17: Unsubscribe and delete email from waitlist (rate-limited, no email enumeration)."""
    _check_waitlist_rate_limit(_get_client_ip(request))
    em = email.strip().lower()
    if len(em) > 254 or not _EMAIL_RE.fullmatch(em):
        raise HTTPException(status_code=400, detail="Indirizzo email non valido.")
    with _get_db() as conn:
        conn.execute("DELETE FROM waitlist WHERE email = ?", (em,))
        conn.commit()
    return {"ok": True, "message": "Se l'indirizzo era presente nella lista d'attesa, è stato rimosso definitivamente."}


# ---------------- Admin API Endpoints ----------------

@router.get("/admin/waitlist")
def admin_get_waitlist(request: Request, authorization: Optional[str] = Header(None)):
    """Retrieve all waitlist subscribers (admin only)."""
    _require_admin(authorization, request)
    with _get_db() as conn:
        rows = conn.execute("SELECT id, email, investor_type, ip, status, created_at FROM waitlist ORDER BY id DESC").fetchall()
        types_count = conn.execute("SELECT investor_type, COUNT(*) as cnt FROM waitlist GROUP BY investor_type").fetchall()
        return {
            "ok": True,
            "total_count": len(rows),
            "breakdown": {r["investor_type"] or "Retail": r["cnt"] for r in types_count},
            "subscribers": [dict(r) for r in rows]
        }


@router.get("/admin/waitlist/export")
def admin_export_waitlist(request: Request, authorization: Optional[str] = Header(None)):
    """Download waitlist as a CSV spreadsheet (admin only)."""
    _require_admin(authorization, request)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Email", "Tipo Investitore", "IP", "Stato", "Data Registrazione"])

    with _get_db() as conn:
        rows = conn.execute("SELECT id, email, investor_type, ip, status, created_at FROM waitlist ORDER BY id ASC").fetchall()
        for r in rows:
            writer.writerow([
                r["id"],
                _csv_safe(r["email"]),
                _csv_safe(r["investor_type"]),
                _csv_safe(r["ip"]),
                _csv_safe(r["status"]),
                _csv_safe(r["created_at"]),
            ])

    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=worldfin_waitlist_{int(time.time())}.csv"}
    )


@router.get("/admin/keys")
def admin_get_keys(request: Request, authorization: Optional[str] = Header(None)):
    """List all created access keys and usage counts (admin only)."""
    _require_admin(authorization, request)
    with _get_db() as conn:
        rows = conn.execute("SELECT key_code, label, is_admin, max_uses, used_count, is_active, created_at FROM access_keys ORDER BY created_at DESC").fetchall()
        return {
            "ok": True,
            "keys": [dict(r) for r in rows]
        }


@router.post("/admin/keys/create")
def admin_create_key(req: CreateKeyRequest, request: Request, authorization: Optional[str] = Header(None)):
    """Create a new access key / invite pass (admin only)."""
    _require_admin(authorization, request)
    label = req.label.strip()
    if not label:
        raise HTTPException(status_code=400, detail="Etichetta / destinatario obbligatorio.")

    # Generate secure non-guessable key if not specified (16 random hex characters)
    if req.key_code and req.key_code.strip():
        code = req.key_code.strip().upper()
    else:
        code = f"WF-{secrets.token_hex(8).upper()}"

    max_uses = int(req.max_uses) if req.max_uses is not None else 1
    expires_at = (int(time.time()) + (int(req.expires_in_days) * 86400)) if req.expires_in_days else 0

    with _get_db() as conn:
        try:
            conn.execute(
                "INSERT INTO access_keys (key_code, label, is_admin, max_uses, used_count, is_active, expires_at) VALUES (?, ?, ?, ?, 0, 1, ?)",
                (code, label, 1 if req.is_admin else 0, max_uses, expires_at)
            )
            conn.commit()
            return {"ok": True, "key_code": code, "label": label, "max_uses": max_uses}
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=400, detail="Questo codice chiave esiste già.")


@router.post("/admin/keys/toggle")
def admin_toggle_key(key_code: str = Query(...), request: Request = None, authorization: Optional[str] = Header(None)):
    """Enable or disable an access key (admin only)."""
    _require_admin(authorization, request)
    code = key_code.strip().upper()
    with _get_db() as conn:
        row = conn.execute("SELECT is_active, is_admin FROM access_keys WHERE key_code = ?", (code,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Chiave non trovata.")
        if row["is_admin"] and code == _master_key():
            raise HTTPException(status_code=400, detail="Impossibile disattivare la Master Key principale.")
        new_state = 0 if row["is_active"] else 1
        conn.execute("UPDATE access_keys SET is_active = ? WHERE key_code = ?", (new_state, code))
        if new_state == 0:
            conn.execute("DELETE FROM sessions WHERE key_code = ?", (code,))
        conn.commit()
        return {"ok": True, "key_code": code, "is_active": bool(new_state)}


@router.post("/admin/keys/delete")
def admin_delete_key(key_code: str = Query(...), request: Request = None, authorization: Optional[str] = Header(None)):
    """Delete an access key (admin only)."""
    _require_admin(authorization, request)
    code = key_code.strip().upper()
    if code == _master_key():
        raise HTTPException(status_code=400, detail="Impossibile eliminare la Master Key principale.")
    with _get_db() as conn:
        conn.execute("DELETE FROM access_keys WHERE key_code = ?", (code,))
        conn.execute("DELETE FROM sessions WHERE key_code = ?", (code,))
        conn.commit()
        return {"ok": True, "message": f"Chiave {code} eliminata con successo."}


# ---------------- Notification Settings Endpoints ----------------

class NotificationConfigRequest(BaseModel):
    email_enabled: Optional[bool] = None
    smtp_host: Optional[str] = None
    smtp_port: Optional[int] = None
    smtp_user: Optional[str] = None
    smtp_password: Optional[str] = None
    recipient_email: Optional[str] = None
    telegram_enabled: Optional[bool] = None
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None


@router.get("/admin/notifications/config")
def admin_get_notification_config(request: Request = None, authorization: Optional[str] = Header(None)):
    """Retrieve notification configuration with masked secrets (admin only)."""
    _require_admin(authorization, request)
    cfg = load_config()
    safe_cfg = dict(cfg)
    pwd = safe_cfg.get("smtp_password", "")
    safe_cfg["smtp_password_configured"] = bool(pwd and pwd.strip())
    safe_cfg["smtp_password"] = "••••••••" if safe_cfg["smtp_password_configured"] else ""
    tg_tok = safe_cfg.get("telegram_bot_token", "")
    safe_cfg["telegram_bot_token_configured"] = bool(tg_tok and tg_tok.strip())
    safe_cfg["telegram_bot_token"] = "••••••••" if safe_cfg["telegram_bot_token_configured"] else ""
    return {"ok": True, "config": safe_cfg}


@router.post("/admin/notifications/config")
def admin_save_notification_config(req: NotificationConfigRequest, request: Request = None, authorization: Optional[str] = Header(None)):
    """Update notification settings (admin only)."""
    _require_admin(authorization, request)
    import json
    cfg = load_config()

    if req.email_enabled is not None: cfg["email_enabled"] = req.email_enabled
    if req.smtp_host is not None: cfg["smtp_host"] = req.smtp_host.strip()
    if req.smtp_port is not None: cfg["smtp_port"] = req.smtp_port
    if req.smtp_user is not None: cfg["smtp_user"] = req.smtp_user.strip()
    if req.smtp_password is not None and req.smtp_password.strip() and req.smtp_password != "••••••••":
        cfg["smtp_password"] = req.smtp_password.strip()
    if req.recipient_email is not None: cfg["recipient_email"] = req.recipient_email.strip()
    if req.telegram_enabled is not None: cfg["telegram_enabled"] = req.telegram_enabled
    if req.telegram_bot_token is not None and req.telegram_bot_token.strip() and req.telegram_bot_token != "••••••••":
        cfg["telegram_bot_token"] = req.telegram_bot_token.strip()
    if req.telegram_chat_id is not None and req.telegram_chat_id.strip():
        cfg["telegram_chat_id"] = req.telegram_chat_id.strip()

    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)

    return {"ok": True, "message": "Configurazione notifiche salvata con successo."}


@router.post("/admin/notifications/test")
def admin_test_notification(request: Request = None, authorization: Optional[str] = Header(None)):
    """Send an immediate test notification email to verify SMTP (admin only)."""
    _require_admin(authorization, request)
    from services.web.notifications import _send_email_sync
    cfg = load_config()
    if not cfg.get("smtp_password"):
        raise HTTPException(
            status_code=400,
            detail="Configura prima la password SMTP ('smtp_password') in lake/notifications_config.json."
        )
    try:
        _send_email_sync(
            user_email="test.visitator@example.com",
            investor_type="Test Quantitativo",
            ip="127.0.0.1",
            position=999,
            notes="Email di test inviata dal pannello di controllo"
        )
        return {"ok": True, "message": f"Email di test inviata a {cfg.get('recipient_email') or cfg.get('smtp_user')}!"}
    except Exception as ex:
        raise HTTPException(status_code=500, detail=f"Errore durante l'invio dell'email: {ex}")

