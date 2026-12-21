# Contributing to WorldFin

Thank you for your interest in contributing to **WorldFin**!

## Development Setup

```bash
git clone https://github.com/todda98/worldfin.git
cd worldfin
python -m venv .venv
# Activate venv, then:
pip install -r requirements.txt
cp .env.example .env
python run_local.py
```

## Guidelines

- **Keep it local-first & zero-telemetry:** Never introduce third-party analytics, tracking scripts, or mandatory cloud dependencies.
- **No secrets or personal paths:** Never commit `.env` files, API keys, personal emails, or hardcoded local filesystem paths.
- **Parameterized queries only:** Always use parameterized SQLite (`?`) and DuckDB (`read_parquet(?)`) queries — never interpolate user input or file paths directly into SQL strings.
- **Respect BYOK isolation:** Public/anonymous endpoints must never fall back to server `.env` LLM keys or probe local network services (`localhost` / RFC-1918).
- **Small, focused PRs:** Keep pull requests focused on one feature, engine, or bugfix with clear reproduction steps.

## Licensing

By contributing to WorldFin, you agree that your contributions will be licensed under the project's dual license (**AGPL-3.0 + Commercial**), as described in [LICENSE](LICENSE).
