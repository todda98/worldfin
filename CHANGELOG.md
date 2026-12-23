# Changelog

All notable changes to WorldFin will be documented in this file.

## [Unreleased]

### Added
- `compose/Dockerfile` and updated `compose/docker-compose.yml` (`WORLDFIN_INGESTION`, optional `.env` loading, restart policies).
- Explicit dependencies in `requirements.txt` (`numpy`, `scipy`, `yfinance`, `pypdf`).
- `.github/workflows/ci.yml` for compile checks, `ruff` fatal-error linting, `pytest` smoke tests, and Docker build verification.
- Issue and PR templates under `.github/`.
- `LICENSE-COMMERCIAL.md` separated from verbatim AGPL-3.0 `LICENSE` for clean SPDX detection.
- Smoke test suite in `tests/test_smoke.py`.
- Rate limiting on `POST /i18n/translate` and thread-safe cache writes with HTTPS + SHA-256 keys in `services/web/i18n_translate.py`.

### Changed
- Removed cross-repo personal reference from `README.md`.
- Ignored one-off `tools/` and `scratch/` directories in `.gitignore`.
