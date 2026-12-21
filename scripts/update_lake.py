"""Aggiorna in modo incrementale tutti i simboli presenti nel data lake (lake/yahoo_*.parquet)
scaricando gli ultimi 5 giorni di contrattazione e fondendoli atomicamente.
"""
import glob
import os
import sys
import time
from pathlib import Path

# Add project root to sys.path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.ingestion.pullers import yahoo
import duckdb

def update_all_stale(target_date="2026-09-25", batch_size=15):
    lake_dir = ROOT / "lake"
    files = list(lake_dir.glob("yahoo_*.parquet"))
    stale_syms = []
    
    print(f"[update_lake] Controllo {len(files)} file parquet nel lake...")
    for f in files:
        sym = f.stem.replace("yahoo_", "")
        try:
            m = duckdb.execute("SELECT max(date) FROM read_parquet(?)", [str(f)]).fetchone()[0]
            if not m or str(m) < target_date:
                stale_syms.append(sym)
        except Exception:
            stale_syms.append(sym)
            
    print(f"[update_lake] Trovati {len(stale_syms)} simboli da aggiornare a {target_date}.")
    if not stale_syms:
        print("[update_lake] Tutti i simboli sono già aggiornati!")
        return
        
    t0 = time.time()
    total_ok = 0
    for i in range(0, len(stale_syms), batch_size):
        batch = stale_syms[i:i+batch_size]
        print(f"[update_lake] Batch {i//batch_size + 1}/{(len(stale_syms)+batch_size-1)//batch_size} ({len(batch)} titoli)...", flush=True)
        try:
            res = yahoo.pull(batch, rng="5d")
            ok = sum(1 for _, st, _ in res if st == "ok")
            total_ok += ok
        except Exception as e:
            print(f"[update_lake] Errore nel batch: {e}", flush=True)
        time.sleep(0.5)
        
    print(f"[update_lake] Completato in {time.time()-t0:.1f}s! Aggiornati con successo {total_ok}/{len(stale_syms)} simboli.")

if __name__ == "__main__":
    update_all_stale()
