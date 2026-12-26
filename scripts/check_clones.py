#!/usr/bin/env python3
"""Scan GitHub for WorldFin forks with new commits and matching code signatures.

Requires the GitHub CLI (`gh`) authenticated locally.
Usage:
    python scripts/check_clones.py
"""
from __future__ import annotations

import json
import subprocess
import sys

REPO = "todda98/worldfin"
SIGNATURES = [
    "wf360-compact",
    "dash-algo-recs-tbody",
    "momentum_precision_35",
    "WorldFin-Origin: github.com/todda98/worldfin",
]


def _run_json(args: list[str]):
    proc = subprocess.run(args, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        print(f"[WARN] Command failed: {' '.join(args)}\n{proc.stderr.strip()}", file=sys.stderr)
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None


def main() -> int:
    print(f"=== WorldFin Clone & Fork Check ({REPO}) ===\n")

    print("1) Checking forks...")
    forks = _run_json([
        "gh", "api", f"repos/{REPO}/forks",
        "--paginate",
        "--jq", ".",
    ]) or []
    print(f"   Found {len(forks)} fork(s).")
    modified = 0
    for f in forks:
        name = f.get("full_name", "?")
        created = f.get("created_at", "")
        pushed = f.get("pushed_at", "")
        is_mod = bool(pushed and created and pushed > created)
        flag = "MODIFIED AFTER FORK" if is_mod else "unchanged copy"
        if is_mod:
            modified += 1
        print(f"   - {name:<32} [{flag}] created={created[:10]} pushed={pushed[:10]}")
    print(f"   Summary: {modified} fork(s) pushed commits after forking.\n")

    print("2) Checking GitHub code signatures (excluding own repo)...")
    for sig in SIGNATURES:
        hits = _run_json([
            "gh", "search", "code", sig,
            "--limit", "20",
            "--json", "repository,path,url",
        ]) or []
        ext = [
            h for h in hits
            if (h.get("repository") or {}).get("nameWithOwner", "").lower() != REPO.lower()
        ]
        print(f"   - '{sig}': {len(ext)} external match(es)")
        for h in ext[:10]:
            rname = (h.get("repository") or {}).get("nameWithOwner", "?")
            print(f"       -> {rname}: {h.get('path')} ({h.get('url')})")

    print("\nDone.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
