# Security Policy

## Supported Versions

Security fixes are applied directly to the `main` branch.

## Reporting a Vulnerability

If you discover a security vulnerability in WorldFin, **please do not open a public GitHub issue**.

Instead, report it privately via **GitHub Security Advisories** ("Security" → "Report a vulnerability" on `todda98/worldfin`). Include:
- A clear description of the vulnerability and its potential impact.
- Minimal reproduction steps or a proof-of-concept request.
- Any suggested fix or mitigation.

We aim to acknowledge reports within 72 hours and release a fix as quickly as possible.

## Deployment Hardening Checklist

Before exposing a WorldFin instance publicly (e.g., via Cloudflare Tunnel or a reverse proxy):

1. **Set a strong `WORLDFIN_ADMIN_KEY`** in `.env` (at least 128 bits of entropy, e.g., `WF-ADMIN-<32-hex-chars>`). Never reuse example or test keys.
2. **Keep internal ports private:** Only expose port `8003` (`services.web.app`). Never expose ports `8001` (ingestion) or `8002` (analytics) outside `127.0.0.1`.
3. **Terminate TLS at the edge:** Always serve public deployments over HTTPS so `wf_session` cookies are marked `Secure` and `HttpOnly`.
4. **Never commit runtime files:** Keep `.env`, `lake/`, `logs/`, and `*.db` excluded via `.gitignore`.
5. **Use `WORLDFIN_AUTH_TOKEN` for private instances:** If you are self-hosting solely for personal use over the internet, set `WORLDFIN_AUTH_TOKEN` in `.env` or place the instance behind Tailscale / Cloudflare Access.
6. **Google Search Console verification:** Configure `WORLDFIN_GOOGLE_VERIFICATION_CODES` explicitly in `.env` rather than placing unvalidated verification routes online.
