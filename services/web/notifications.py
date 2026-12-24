"""
Notification Service for WorldFin
Handles instant notifications (Email SMTP and optional Telegram) when users sign up.
"""

import html
import os
import json
import logging
import smtplib
import threading
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pathlib import Path
from typing import Dict, Any
from datetime import datetime

logger = logging.getLogger("worldfin.notifications")

CONFIG_FILE = Path(__file__).resolve().parent.parent.parent / "lake" / "notifications_config.json"

DEFAULT_CONFIG: Dict[str, Any] = {
    "email_enabled": False,
    "smtp_host": "smtp.gmail.com",
    "smtp_port": 465,
    "smtp_user": "",
    "smtp_password": "",  # Set via SMTP_PASSWORD in .env
    "recipient_email": "",
    "telegram_enabled": False,
    "telegram_bot_token": "",
    "telegram_chat_id": ""
}


def load_config() -> Dict[str, Any]:
    """Load configuration from lake/notifications_config.json or create default."""
    try:
        if CONFIG_FILE.exists():
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                cfg = {**DEFAULT_CONFIG, **data}
        else:
            CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(DEFAULT_CONFIG, f, indent=2)
            cfg = dict(DEFAULT_CONFIG)

        # Fallback to .env secrets if not populated in JSON
        if not cfg.get("smtp_password") and os.environ.get("SMTP_PASSWORD"):
            cfg["smtp_password"] = os.environ.get("SMTP_PASSWORD").strip()
        if not cfg.get("telegram_bot_token") and os.environ.get("TELEGRAM_BOT_TOKEN"):
            cfg["telegram_bot_token"] = os.environ.get("TELEGRAM_BOT_TOKEN").strip()
        if not cfg.get("telegram_chat_id") and os.environ.get("TELEGRAM_CHAT_ID"):
            cfg["telegram_chat_id"] = os.environ.get("TELEGRAM_CHAT_ID").strip()
        if not cfg.get("smtp_user") and os.environ.get("SMTP_USER"):
            cfg["smtp_user"] = os.environ.get("SMTP_USER").strip()
        if not cfg.get("recipient_email") and os.environ.get("RECIPIENT_EMAIL"):
            cfg["recipient_email"] = os.environ.get("RECIPIENT_EMAIL").strip()

        return cfg
    except Exception as e:
        logger.error(f"Errore caricamento notifications_config.json: {e}")
        return DEFAULT_CONFIG


def _send_email_sync(user_email: str, investor_type: str, ip: str, position: int, notes: str = ""):
    """Synchronous worker that connects to SMTP and sends the notification email."""
    cfg = load_config()
    if not cfg.get("email_enabled"):
        return

    smtp_user = cfg.get("smtp_user", "").strip()
    smtp_pass = cfg.get("smtp_password", "").strip()
    recipient = cfg.get("recipient_email", "").strip() or smtp_user
    smtp_host = cfg.get("smtp_host", "smtp.gmail.com").strip()
    smtp_port = int(cfg.get("smtp_port", 465))

    if not smtp_pass:
        logger.warning(
            f"[NOTIFICATIONS] Notifica email NON inviata per {user_email}: "
            f"'smtp_password' non configurata in {CONFIG_FILE}"
        )
        return

    now_str = datetime.now().strftime("%d/%m/%Y alle %H:%M:%S")
    safe_subject_email = user_email.replace("\r", "").replace("\n", "")[:200]
    subject = f"🚀 Nuovo iscritto alla Waitlist WorldFin (#{position}): {safe_subject_email}"
    esc_email = html.escape(user_email)
    esc_type = html.escape(investor_type)
    esc_ip = html.escape(ip)

    # Plain text version
    text_content = f"""
Nuova registrazione alla Waitlist di WorldFin.space!

Email: {user_email}
Profilo: {investor_type}
Posizione: #{position}
Data/Ora: {now_str}
Indirizzo IP: {ip}
Note: {notes or 'Nessuna'}

Pannello di controllo Admin:
https://worldfin.space/#admin
"""

    # HTML formatted version
    html_content = f"""
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #0b0f17; color: #f1f5f9; padding: 20px; }}
    .card {{ max-width: 520px; margin: 0 auto; background: #131b2e; border: 1px solid #1e293b; border-radius: 12px; padding: 24px; box-shadow: 0 10px 25px rgba(0,0,0,0.5); }}
    .badge {{ display: inline-block; padding: 4px 10px; border-radius: 6px; font-size: 12px; font-weight: 700; background: rgba(56,189,248,0.15); color: #38bdf8; border: 1px solid rgba(56,189,248,0.3); }}
    .title {{ font-size: 20px; font-weight: 800; color: #ffffff; margin: 12px 0 6px; }}
    .row {{ display: flex; justify-content: space-between; padding: 10px 0; border-bottom: 1px solid #1e293b; font-size: 13.5px; }}
    .lbl {{ color: #94a3b8; font-weight: 500; }}
    .val {{ color: #f8fafc; font-weight: 700; }}
    .btn {{ display: block; text-align: center; margin-top: 22px; padding: 12px; background: linear-gradient(135deg, #38bdf8 0%, #2563eb 100%); color: #ffffff; text-decoration: none; border-radius: 8px; font-weight: 700; font-size: 14px; }}
  </style>
</head>
<body>
  <div class="card">
    <span class="badge">WORLDFIN.SPACE WAITLIST</span>
    <div class="title">🎉 Nuovo Utente Registrato!</div>
    <p style="color: #94a3b8; font-size: 13px; margin: 0 0 16px;">Un nuovo visitatore ha richiesto l'accesso anticipato a WorldFin:</p>

    <div class="row">
      <span class="lbl">Email:</span>
      <span class="val" style="color: #38bdf8;">{esc_email}</span>
    </div>
    <div class="row">
      <span class="lbl">Profilo dichiarato:</span>
      <span class="val">{esc_type}</span>
    </div>
    <div class="row">
      <span class="lbl">Numero iscritto:</span>
      <span class="val">#{position}</span>
    </div>
    <div class="row">
      <span class="lbl">Data e Ora:</span>
      <span class="val">{now_str}</span>
    </div>
    <div class="row">
      <span class="lbl">Indirizzo IP:</span>
      <span class="val" style="font-family: monospace;">{esc_ip}</span>
    </div>

    <a href="https://worldfin.space" class="btn">Apri WorldFin Admin →</a>
  </div>
</body>
</html>
"""

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"WorldFin Bot <{smtp_user}>"
    msg["To"] = recipient

    msg.attach(MIMEText(text_content, "plain", "utf-8"))
    msg.attach(MIMEText(html_content, "html", "utf-8"))

    try:
        if smtp_port == 465:
            server = smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=12)
        else:
            server = smtplib.SMTP(smtp_host, smtp_port, timeout=12)
            server.starttls()

        server.login(smtp_user, smtp_pass)
        server.sendmail(smtp_user, [recipient], msg.as_string())
        server.quit()
        logger.info(f"[NOTIFICATIONS] Notifica email inviata con successo a {recipient} per {user_email}")
    except Exception as e:
        logger.error(f"[NOTIFICATIONS] Errore invio email SMTP: {e}")


def _send_telegram_sync(user_email: str, investor_type: str, ip: str, position: int):
    """Optional Telegram push notification."""
    cfg = load_config()
    if not cfg.get("telegram_enabled"):
        return

    bot_token = cfg.get("telegram_bot_token", "").strip()
    chat_id = cfg.get("telegram_chat_id", "").strip()
    if not bot_token or not chat_id:
        return

    text = (
        f"🚀 *Nuovo iscritto alla Waitlist WorldFin* (#{position})\n\n"
        f"📧 *Email:* `{user_email}`\n"
        f"👤 *Profilo:* {investor_type}\n"
        f"🌐 *IP:* `{ip}`\n"
        f"⏰ *Data:* {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}"
    )

    try:
        import urllib.request
        import urllib.parse
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        payload = json.dumps({"chat_id": chat_id, "text": text, "parse_mode": "Markdown"}).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            pass
        logger.info(f"[NOTIFICATIONS] Notifica Telegram inviata con successo")
    except Exception as e:
        logger.error(f"[NOTIFICATIONS] Errore invio Telegram: {e}")


def dispatch_waitlist_notification(user_email: str, investor_type: str, ip: str, position: int, notes: str = ""):
    """Dispatches notifications in a separate background thread so the HTTP response is instantaneous."""
    def _worker():
        _send_email_sync(user_email, investor_type, ip, position, notes)
        _send_telegram_sync(user_email, investor_type, ip, position)

    t = threading.Thread(target=_worker, daemon=True)
    t.start()


def dispatch_new_user_notification(user_email: str, display_name: str, ip: str, total_users: int):
    """Notify the admin via Email (and optional Telegram) when a new user creates an account."""
    def _worker():
        _send_email_sync(
            user_email=user_email,
            investor_type=f"Nuovo Account ({display_name})",
            ip=ip,
            position=total_users,
            notes="Registrazione completata dalla pagina /auth",
        )
        _send_telegram_sync(
            user_email=user_email,
            investor_type=f"Nuovo Account ({display_name})",
            ip=ip,
            position=total_users,
        )

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
