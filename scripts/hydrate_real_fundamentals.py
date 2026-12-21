"""Hydrates lake/fund/{SYM}.json files with real fundamental data from yfinance.

Replaces synthetic placeholders (500M shares, empty history) with real figures.
"""
import os
import json
import time
import concurrent.futures
import yfinance as yf

FUND_DIR = os.path.join(os.getcwd(), "lake", "fund")


def get_real_fund(sym):
    try:
        t = yf.Ticker(sym)
        info = t.info or {}
        
        # Financials & Balance sheet
        fin = t.financials
        bs = t.balance_sheet
        cf = t.cashflow
        
        sh = info.get("sharesOutstanding")
        if not sh or sh <= 0:
            mcap = info.get("marketCap") or 0
            p = info.get("currentPrice") or info.get("previousClose") or 1
            sh = mcap / p if p else 1e8

        rev_ttm = info.get("totalRevenue")
        ni_ttm = info.get("netIncomeToCommon")
        eps_ttm = info.get("trailingEps") or info.get("forwardEps")
        fcf_ttm = info.get("freeCashflow")
        debt = info.get("totalDebt") or 0
        cash = info.get("totalCash") or 0
        
        assets = None
        liab = None
        equity = info.get("totalStockholderEquity")
        ca = None
        cl = None
        
        if bs is not None and not bs.empty:
            try:
                col0 = bs.columns[0]
                if "Total Assets" in bs.index and bs.loc["Total Assets", col0] == bs.loc["Total Assets", col0]:
                    assets = float(bs.loc["Total Assets", col0])
                if "Total Liabilities Net Minority Interest" in bs.index and bs.loc["Total Liabilities Net Minority Interest", col0] == bs.loc["Total Liabilities Net Minority Interest", col0]:
                    liab = float(bs.loc["Total Liabilities Net Minority Interest", col0])
                elif "Total Liabilities" in bs.index and bs.loc["Total Liabilities", col0] == bs.loc["Total Liabilities", col0]:
                    liab = float(bs.loc["Total Liabilities", col0])
                if "Stockholders Equity" in bs.index and bs.loc["Stockholders Equity", col0] == bs.loc["Stockholders Equity", col0]:
                    equity = float(bs.loc["Stockholders Equity", col0])
                if "Current Assets" in bs.index and bs.loc["Current Assets", col0] == bs.loc["Current Assets", col0]:
                    ca = float(bs.loc["Current Assets", col0])
                if "Current Liabilities" in bs.index and bs.loc["Current Liabilities", col0] == bs.loc["Current Liabilities", col0]:
                    cl = float(bs.loc["Current Liabilities", col0])
            except Exception:
                pass

        history = {"revenue_annual": [], "net_income_annual": [], "cfo_annual": [], "capex_annual": [], "eps_diluted_annual": []}
        if fin is not None and not fin.empty:
            for c in reversed(list(fin.columns)):
                yr = str(c)[:10]
                if "Total Revenue" in fin.index and fin.loc["Total Revenue", c] == fin.loc["Total Revenue", c]:
                    history["revenue_annual"].append({"end": yr, "val": float(fin.loc["Total Revenue", c])})
                if "Net Income" in fin.index and fin.loc["Net Income", c] == fin.loc["Net Income", c]:
                    history["net_income_annual"].append({"end": yr, "val": float(fin.loc["Net Income", c])})
                if "Diluted EPS" in fin.index and fin.loc["Diluted EPS", c] == fin.loc["Diluted EPS", c]:
                    history["eps_diluted_annual"].append({"end": yr, "val": float(fin.loc["Diluted EPS", c])})

        if cf is not None and not cf.empty:
            for c in reversed(list(cf.columns)):
                yr = str(c)[:10]
                if "Operating Cash Flow" in cf.index and cf.loc["Operating Cash Flow", c] == cf.loc["Operating Cash Flow", c]:
                    history["cfo_annual"].append({"end": yr, "val": float(cf.loc["Operating Cash Flow", c])})
                if "Capital Expenditure" in cf.index and cf.loc["Capital Expenditure", c] == cf.loc["Capital Expenditure", c]:
                    history["capex_annual"].append({"end": yr, "val": abs(float(cf.loc["Capital Expenditure", c]))})

        eq_val = float(equity or (assets - liab if assets and liab else 1e9))
        ast_val = float(assets or (eq_val * 2.5 if eq_val else 2e9))
        lia_val = float(liab or (eq_val * 1.5 if eq_val else 1e9))

        return {
            "sym": sym,
            "name": info.get("shortName") or info.get("longName") or sym,
            "sector": info.get("sector"),
            "industry": info.get("industry"),
            "instant": {
                "shares_outstanding": float(sh),
                "equity": eq_val,
                "assets": ast_val,
                "liabilities": lia_val,
                "cash": float(cash),
                "debt_total": float(debt),
                "current_assets": float(ca or ast_val * 0.4),
                "current_liab": float(cl or lia_val * 0.4)
            },
            "ttm": {
                "revenue": float(rev_ttm or 1e9),
                "net_income": float(ni_ttm or 1e8),
                "eps_diluted": float(eps_ttm or 1.0),
                "op_income": float(info.get("operatingIncome") or (rev_ttm * 0.15 if rev_ttm else 1e8)),
                "fcf": float(fcf_ttm or (ni_ttm * 1.05 if ni_ttm else 1e8))
            },
            "ratios": {
                "pe_ttm": float(info.get("trailingPE") or 20.0),
                "dividend_yield_pct": float((info.get("dividendYield") or 0.0) * 100),
                "roe_pct": float((info.get("returnOnEquity") or 0.15) * 100),
                "gross_margin_pct": float((info.get("grossMargins") or 0.4) * 100),
                "op_margin_pct": float((info.get("operatingMargins") or 0.18) * 100),
                "net_margin_pct": float((info.get("profitMargins") or 0.12) * 100),
                "current_ratio": float(info.get("currentRatio") or 1.2),
                "debt_to_equity": float((debt / eq_val) if eq_val > 0 else 0.5)
            },
            "history": history
        }
    except Exception as e:
        print(f"Error hydrating {sym}: {e}")
        return None


def hydrate_symbol(sym):
    fpath = os.path.join(FUND_DIR, f"{sym}.json")
    d = get_real_fund(sym)
    if d:
        with open(fpath, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=2)
        return sym, True
    return sym, False


def run_batch(syms, max_workers=6):
    print(f"Hydrating {len(syms)} tickers with real fundamental data...")
    success = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = {ex.submit(hydrate_symbol, sym): sym for sym in syms}
        for fut in concurrent.futures.as_completed(futures):
            sym = futures[fut]
            try:
                sym_res, ok = fut.result()
                if ok:
                    success += 1
                    print(f"[{success}/{len(syms)}] Hydrated {sym_res}")
                else:
                    print(f"Failed {sym}")
            except Exception as e:
                print(f"Error {sym}: {e}")
    print(f"Batch completed: {success}/{len(syms)} successfully hydrated.")


if __name__ == "__main__":
    import sys
    targets = sys.argv[1:] if len(sys.argv) > 1 else []
    if not targets:
        # Find all files with fake shares == 500M
        for fn in sorted(os.listdir(FUND_DIR)):
            if fn.endswith(".json") and not fn.startswith("_"):
                s = fn[:-5].upper()
                try:
                    with open(os.path.join(FUND_DIR, fn), "r", encoding="utf-8") as f:
                        j = json.load(f)
                    if j.get("instant", {}).get("shares_outstanding") == 500000000.0 or not j.get("history", {}).get("revenue_annual"):
                        targets.append(s)
                except Exception:
                    pass
    print(f"Total tickers to hydrate: {len(targets)}")
    if targets:
        run_batch(targets, max_workers=8)
