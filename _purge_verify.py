import json, os, sys; sys.path.insert(0, ".")
from services.ingestion.pullers import edgar
official = edgar._tickers_map() or {}
cp="lake/fund/_cik.json"; cache=json.load(open(cp,encoding="utf-8"))
if not official: official=(cache.get("_full") or {}).get("map") or {}
fixed=[]
for sym in [k for k in list(cache) if not str(k).startswith("_")]:
    off=official.get(sym)
    if off is not None and int(off)!=int(cache[sym]):
        fixed.append((sym,cache[sym],off)); del cache[sym]
json.dump(cache,open(cp+".tmp","w",encoding="utf-8")); os.replace(cp+".tmp",cp)
print("PURGED:",fixed or "none",flush=True)
syms={f[:-5] for f in os.listdir("lake/fund") if f.endswith(".json") and not f.startswith("_")}
try: syms|=set(json.load(open("lake/watchlist.json")))
except Exception: pass
try:
    from services.web.screener import universe; syms|={str(s).upper() for s in (universe() or [])}
except Exception as e: print("universe():",type(e).__name__,flush=True)
print("PULLING:",sorted(syms),flush=True)
res=edgar.pull(sorted(syms))
try: print("PULL:",[(s,st) for s,st,_ in res],flush=True)
except Exception as e: print("PULL(raw):",res,flush=True)
rows=[]; bad=[]
for sym in sorted(syms):
    try: d=json.load(open(f"lake/fund/{sym}.json",encoding="utf-8"))
    except Exception as e: print(sym,"FAIL unreadable",e,flush=True); continue
    h=d.get("history") or {}; ra=(h.get("revenue_annual") or [])
    last=ra[-1] if ra else {}
    rows.append((sym,str(d.get("name"))[:28],d.get("cik"),str(last.get("end"))[:7],last.get("val"),bool(last.get("derived",False))))
print("",flush=True)
print("SYM   NAME                        CIK     LAST_END  REV($B)  DERIVED",flush=True)
for sym,name,cik,end,rev,der in rows:
    rv=(f"{(rev or 0)/1e9:8.2f}" if rev is not None else "      N/D")
    print(f"{sym:6} {name:28} {str(cik):7} {end:9} {rv}  {der}",flush=True)
vals={}
for sym,name,cik,end,rev,der in rows:
    if rev is not None: vals.setdefault(round(rev/1e6),[]).append(sym)
dups={v:s for v,s in vals.items() if len(s)>1}
print("DUP-REV:", dups or "none",flush=True)
frow=[r for r in rows if r[0]=="F"]; arow=[r for r in rows if r[0]=="AMD"]
ok=True
if not (frow and frow[0][4] and 1e11 < frow[0][4] < 3.5e11): print("CHECK F: FAIL",frow,flush=True); ok=False
else: print(f"CHECK F: PASS Ford-scale {frow[0][4]/1e9:.1f}B",flush=True)
if not (arow and arow[0][4] and 3e9 < arow[0][4] < 6e10): print("CHECK AMD: FAIL",arow,flush=True); ok=False
else: print(f"CHECK AMD: PASS {arow[0][4]/1e9:.1f}B",flush=True)
print("VERIFY:", "PASS" if (ok and not dups) else "REVIEW",flush=True)
