"""
WorldFin FIRE & ETF Intelligence Engine (JustETF-style).

Provides:
- Curated catalog of popular European UCITS & US ETFs with verified ISIN, TER,
  replication, distribution policy, domicile, benchmark, and geographic weights.
- Live ETF search combining local catalog + Yahoo Finance autocomplete (supports
  ticker, fund name, benchmark, and ISIN lookups).
- JustETF-style ETF dossier: composition (asset classes, top 10 holdings, sector
  weights, geography), costs & structure (TER, AUM, replication, distribution),
  and quantitative performance/risk metrics computed from adjusted total-return
  historical prices (1Y/3Y/5Y/10Y CAGR, Volatility, Sharpe, Max Drawdown,
  Calendar Year Returns, Growth of 10,000).
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import threading
import time
from typing import Any, Dict, List, Optional

import httpx
import numpy as np
import pandas as pd

logger = logging.getLogger("worldfin.fire_etf")

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_LAKE_DIR = os.path.join(_REPO_ROOT, "lake")
_CACHE_DIR = os.path.join(_LAKE_DIR, "etf_cache")
_CACHE_TTL_SEC = 12 * 3600  # 12 hours
_CACHE_SCHEMA_VERSION = 2
_MEM_CACHE: Dict[str, Dict[str, Any]] = {}
_MEM_LOCK = threading.Lock()

_SECTOR_LABELS_IT = {
    "technology": "Tecnologia",
    "financial_services": "Servizi Finanziari",
    "healthcare": "Salute & Pharma",
    "industrials": "Industriali",
    "consumer_cyclical": "Consumi Discrezionali",
    "consumer_defensive": "Beni di Prima Necessità",
    "communication_services": "Comunicazione & Media",
    "energy": "Energia",
    "utilities": "Servizi Pubblici",
    "realestate": "Immobiliare (REIT)",
    "basic_materials": "Materie Prime",
}

# Curated UCITS & US ETF Catalog with JustETF-grade metadata
ETF_CATALOG: List[Dict[str, Any]] = [
    {
        "symbol": "VWCE.DE",
        "isin": "IE00BK5BQT80",
        "name": "Vanguard FTSE All-World UCITS ETF (Acc)",
        "category": "Azionario Globale",
        "asset_class": "Equity",
        "benchmark": "FTSE All-World Index",
        "ter_pct": 0.22,
        "distribution": "Accumulazione",
        "replication": "Fisica (Campionamento)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "Vanguard",
        "geography": {"Nord America": 63.5, "Europa": 15.2, "Mercati Emergenti": 10.4, "Pacifico Sviluppato": 10.9},
        "default_cagr_pct": 9.8,
        "default_vol_pct": 15.2,
        "default_div_yield_pct": 1.65,
        "notes_it": "Il benchmark di riferimento per il PAC azionario globale 'one-fund' (Sviluppati + Emergenti).",
    },
    {
        "symbol": "SWDA.MI",
        "isin": "IE00B4L5Y983",
        "name": "iShares Core MSCI World UCITS ETF (Acc)",
        "category": "Azionario Globale",
        "asset_class": "Equity",
        "benchmark": "MSCI World Net TR",
        "ter_pct": 0.20,
        "distribution": "Accumulazione",
        "replication": "Fisica (Campionamento)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "iShares (BlackRock)",
        "geography": {"Stati Uniti": 71.2, "Europa": 16.4, "Giappone": 5.8, "Altri Sviluppati": 6.6},
        "default_cagr_pct": 10.4,
        "default_vol_pct": 15.5,
        "default_div_yield_pct": 1.50,
        "notes_it": "Esposizione ai 23 mercati sviluppati globali; su Borsa Italiana (MIL), altissima liquidità.",
    },
    {
        "symbol": "EUNL.DE",
        "isin": "IE00B4L5Y983",
        "name": "iShares Core MSCI World UCITS ETF (XETRA)",
        "category": "Azionario Globale",
        "asset_class": "Equity",
        "benchmark": "MSCI World Net TR",
        "ter_pct": 0.20,
        "distribution": "Accumulazione",
        "replication": "Fisica (Campionamento)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "iShares (BlackRock)",
        "geography": {"Stati Uniti": 71.2, "Europa": 16.4, "Giappone": 5.8, "Altri Sviluppati": 6.6},
        "default_cagr_pct": 10.4,
        "default_vol_pct": 15.5,
        "default_div_yield_pct": 1.50,
        "notes_it": "Stesso fondo di SWDA.MI quotato su XETRA (Francoforte).",
    },
    {
        "symbol": "SWRD.AS",
        "isin": "IE00BFY0GT14",
        "name": "SPDR MSCI World UCITS ETF (Acc)",
        "category": "Azionario Globale",
        "asset_class": "Equity",
        "benchmark": "MSCI World Net TR",
        "ter_pct": 0.12,
        "distribution": "Accumulazione",
        "replication": "Fisica (Campionamento)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "SPDR (State Street)",
        "geography": {"Stati Uniti": 71.0, "Europa": 16.5, "Giappone": 5.8, "Altri Sviluppati": 6.7},
        "default_cagr_pct": 10.5,
        "default_vol_pct": 15.4,
        "default_div_yield_pct": 1.50,
        "notes_it": "Alternativa ultra-economica su MSCI World con TER allo 0.12%.",
    },
    {
        "symbol": "WEBN.DE",
        "isin": "IE0003XJA0J9",
        "name": "Amundi Prime All Country World UCITS ETF (Acc)",
        "category": "Azionario Globale",
        "asset_class": "Equity",
        "benchmark": "Solactive GBS Global Markets Large & Mid Cap",
        "ter_pct": 0.07,
        "distribution": "Accumulazione",
        "replication": "Fisica (Campionamento)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "Amundi",
        "geography": {"Nord America": 64.0, "Europa": 15.0, "Mercati Emergenti": 10.5, "Pacifico": 10.5},
        "default_cagr_pct": 9.9,
        "default_vol_pct": 15.2,
        "default_div_yield_pct": 1.60,
        "notes_it": "ETF All-World con uno dei TER più bassi sul mercato europeo (0.07%).",
    },
    {
        "symbol": "IUSQ.DE",
        "isin": "IE00B6R52259",
        "name": "iShares MSCI ACWI UCITS ETF (Acc)",
        "category": "Azionario Globale",
        "asset_class": "Equity",
        "benchmark": "MSCI ACWI Net TR",
        "ter_pct": 0.20,
        "distribution": "Accumulazione",
        "replication": "Fisica (Campionamento)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "iShares (BlackRock)",
        "geography": {"Nord America": 64.5, "Europa": 14.8, "Mercati Emergenti": 10.2, "Pacifico": 10.5},
        "default_cagr_pct": 9.8,
        "default_vol_pct": 15.1,
        "default_div_yield_pct": 1.55,
        "notes_it": "Copre mercati sviluppati ed emergenti (ACWI) in un unico strumento ad accumulazione.",
    },
    {
        "symbol": "CSSPX.MI",
        "isin": "IE00B5BMR087",
        "name": "iShares Core S&P 500 UCITS ETF (Acc)",
        "category": "Azionario USA",
        "asset_class": "Equity",
        "benchmark": "S&P 500 Net TR",
        "ter_pct": 0.07,
        "distribution": "Accumulazione",
        "replication": "Fisica (Completa)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "iShares (BlackRock)",
        "geography": {"Stati Uniti": 100.0},
        "default_cagr_pct": 12.2,
        "default_vol_pct": 16.8,
        "default_div_yield_pct": 1.25,
        "notes_it": "Il più grande ETF UCITS sull'indice S&P 500, replica fisica completa e TER 0.07%.",
    },
    {
        "symbol": "SXR8.DE",
        "isin": "IE00B5BMR087",
        "name": "iShares Core S&P 500 UCITS ETF (XETRA)",
        "category": "Azionario USA",
        "asset_class": "Equity",
        "benchmark": "S&P 500 Net TR",
        "ter_pct": 0.07,
        "distribution": "Accumulazione",
        "replication": "Fisica (Completa)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "iShares (BlackRock)",
        "geography": {"Stati Uniti": 100.0},
        "default_cagr_pct": 12.2,
        "default_vol_pct": 16.8,
        "default_div_yield_pct": 1.25,
        "notes_it": "Quota XETRA di iShares Core S&P 500 Acc.",
    },
    {
        "symbol": "VUAA.MI",
        "isin": "IE00BFMXXD54",
        "name": "Vanguard S&P 500 UCITS ETF (Acc)",
        "category": "Azionario USA",
        "asset_class": "Equity",
        "benchmark": "S&P 500 Net TR",
        "ter_pct": 0.07,
        "distribution": "Accumulazione",
        "replication": "Fisica (Completa)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "Vanguard",
        "geography": {"Stati Uniti": 100.0},
        "default_cagr_pct": 12.1,
        "default_vol_pct": 16.8,
        "default_div_yield_pct": 1.25,
        "notes_it": "Prezzo quota più accessibile per PAC mensili piccoli su S&P 500 ad accumulazione.",
    },
    {
        "symbol": "SPXS.L",
        "isin": "IE00B3YCGJ38",
        "name": "Invesco S&P 500 UCITS ETF (Acc)",
        "category": "Azionario USA",
        "asset_class": "Equity",
        "benchmark": "S&P 500 Net TR",
        "ter_pct": 0.05,
        "distribution": "Accumulazione",
        "replication": "Sintetica (Swap)",
        "domicile": "Irlanda",
        "currency": "USD",
        "hedged": False,
        "provider": "Invesco",
        "geography": {"Stati Uniti": 100.0},
        "default_cagr_pct": 12.4,
        "default_vol_pct": 16.8,
        "default_div_yield_pct": 0.0,
        "notes_it": "Replica sintetica Swap esente da ritenuta USA sui dividendi (vantaggio fiscale S&P 500).",
    },
    {
        "symbol": "CSNDX.MI",
        "isin": "IE00B53SZB19",
        "name": "iShares Nasdaq 100 UCITS ETF (Acc)",
        "category": "Tematici & Tech",
        "asset_class": "Equity",
        "benchmark": "NASDAQ-100 Net TR",
        "ter_pct": 0.30,
        "distribution": "Accumulazione",
        "replication": "Fisica (Completa)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "iShares (BlackRock)",
        "geography": {"Stati Uniti": 98.5, "Altri": 1.5},
        "default_cagr_pct": 15.8,
        "default_vol_pct": 21.8,
        "default_div_yield_pct": 0.65,
        "notes_it": "Le 100 maggiori società non finanziarie del Nasdaq: elevato potenziale di crescita e volatilità.",
    },
    {
        "symbol": "EQQQ.MI",
        "isin": "IE0032077012",
        "name": "Invesco EQQQ Nasdaq-100 UCITS ETF (Dist)",
        "category": "Tematici & Tech",
        "asset_class": "Equity",
        "benchmark": "NASDAQ-100 Net TR",
        "ter_pct": 0.30,
        "distribution": "Distribuzione",
        "replication": "Fisica (Completa)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "Invesco",
        "geography": {"Stati Uniti": 98.5, "Altri": 1.5},
        "default_cagr_pct": 15.6,
        "default_vol_pct": 21.8,
        "default_div_yield_pct": 0.60,
        "notes_it": "Versione a distribuzione trimestrale sul Nasdaq-100.",
    },
    {
        "symbol": "QDVE.DE",
        "isin": "IE00B3WJKG14",
        "name": "iShares S&P 500 Information Technology Sector UCITS ETF",
        "category": "Tematici & Tech",
        "asset_class": "Equity",
        "benchmark": "S&P 500 Capped 35/20 Information Technology",
        "ter_pct": 0.15,
        "distribution": "Accumulazione",
        "replication": "Fisica (Completa)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "iShares (BlackRock)",
        "geography": {"Stati Uniti": 100.0},
        "default_cagr_pct": 19.2,
        "default_vol_pct": 23.5,
        "default_div_yield_pct": 0.55,
        "notes_it": "Satellite settoriale puro su Tech USA (Apple, Microsoft, Nvidia).",
    },
    {
        "symbol": "EIMI.MI",
        "isin": "IE00BKM4GZ66",
        "name": "iShares Core MSCI EM IMI UCITS ETF (Acc)",
        "category": "Mercati Emergenti",
        "asset_class": "Equity",
        "benchmark": "MSCI Emerging Markets IMI",
        "ter_pct": 0.18,
        "distribution": "Accumulazione",
        "replication": "Fisica (Campionamento)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "iShares (BlackRock)",
        "geography": {"Cina": 26.5, "India": 20.5, "Taiwan": 18.8, "Corea del Sud": 11.2, "Brasile & Altri": 23.0},
        "default_cagr_pct": 5.8,
        "default_vol_pct": 17.6,
        "default_div_yield_pct": 2.30,
        "notes_it": "Large, Mid e Small Cap dei mercati emergenti; complemento naturale di SWDA.",
    },
    {
        "symbol": "MEUD.MI",
        "isin": "LU0908500753",
        "name": "Amundi Core Stoxx Europe 600 UCITS ETF (Acc)",
        "category": "Azionario Europa",
        "asset_class": "Equity",
        "benchmark": "STOXX Europe 600 Net TR",
        "ter_pct": 0.07,
        "distribution": "Accumulazione",
        "replication": "Fisica (Completa)",
        "domicile": "Lussemburgo",
        "currency": "EUR",
        "hedged": False,
        "provider": "Amundi",
        "geography": {"Regno Unito": 22.0, "Francia": 17.5, "Svizzera": 14.5, "Germania": 13.5, "Altri Europa": 32.5},
        "default_cagr_pct": 7.6,
        "default_vol_pct": 14.9,
        "default_div_yield_pct": 2.95,
        "notes_it": "Ampia diversificazione su 600 titoli europei in Euro, TER 0.07%.",
    },
    {
        "symbol": "EXSA.DE",
        "isin": "DE0002635307",
        "name": "iShares STOXX Europe 600 UCITS ETF (DE)",
        "category": "Azionario Europa",
        "asset_class": "Equity",
        "benchmark": "STOXX Europe 600 Net TR",
        "ter_pct": 0.20,
        "distribution": "Distribuzione",
        "replication": "Fisica (Completa)",
        "domicile": "Germania",
        "currency": "EUR",
        "hedged": False,
        "provider": "iShares (BlackRock)",
        "geography": {"Regno Unito": 22.0, "Francia": 17.5, "Svizzera": 14.5, "Germania": 13.5, "Altri Europa": 32.5},
        "default_cagr_pct": 7.4,
        "default_vol_pct": 14.9,
        "default_div_yield_pct": 3.00,
        "notes_it": "Storico ETF europeo su STOXX 600 con distribuzione trimestrale.",
    },
    {
        "symbol": "ZPRV.DE",
        "isin": "IE00BSPLC413",
        "name": "SPDR MSCI USA Small Cap Value Weighted UCITS ETF",
        "category": "Factor & Small Cap",
        "asset_class": "Equity",
        "benchmark": "MSCI USA Small Cap Value Weighted",
        "ter_pct": 0.30,
        "distribution": "Accumulazione",
        "replication": "Fisica (Campionamento)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "SPDR (State Street)",
        "geography": {"Stati Uniti": 100.0},
        "default_cagr_pct": 10.6,
        "default_vol_pct": 20.4,
        "default_div_yield_pct": 1.70,
        "notes_it": "Fattore Size + Value USA molto apprezzato nei portafogli factor-investing / FIRE.",
    },
    {
        "symbol": "ZPRX.DE",
        "isin": "IE00BSPLC298",
        "name": "SPDR MSCI Europe Small Cap Value Weighted UCITS ETF",
        "category": "Factor & Small Cap",
        "asset_class": "Equity",
        "benchmark": "MSCI Europe Small Cap Value Weighted",
        "ter_pct": 0.30,
        "distribution": "Accumulazione",
        "replication": "Fisica (Campionamento)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "SPDR (State Street)",
        "geography": {"Regno Unito": 27.0, "Germania": 14.0, "Francia": 11.0, "Altri Europa": 48.0},
        "default_cagr_pct": 8.4,
        "default_vol_pct": 18.8,
        "default_div_yield_pct": 3.10,
        "notes_it": "Small Cap Value europee per diversificare lontano dalle mega-cap USA.",
    },
    {
        "symbol": "VHYL.MI",
        "isin": "IE00B8GKDB10",
        "name": "Vanguard FTSE All-World High Dividend Yield UCITS ETF (Dist)",
        "category": "Dividendi",
        "asset_class": "Equity",
        "benchmark": "FTSE All-World High Dividend Yield",
        "ter_pct": 0.29,
        "distribution": "Distribuzione",
        "replication": "Fisica (Campionamento)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "Vanguard",
        "geography": {"Nord America": 45.0, "Europa": 26.0, "Mercati Emergenti": 13.0, "Pacifico": 16.0},
        "default_cagr_pct": 8.2,
        "default_vol_pct": 13.6,
        "default_div_yield_pct": 3.25,
        "notes_it": "Oltre 1.800 azioni globali ad alto dividendo, ideale per flussi passivi FIRE.",
    },
    {
        "symbol": "TDIV.AS",
        "isin": "NL0011683594",
        "name": "VanEck Morningstar Developed Markets Dividend Leaders UCITS ETF",
        "category": "Dividendi",
        "asset_class": "Equity",
        "benchmark": "Morningstar Developed Markets Large Cap Dividend Leaders",
        "ter_pct": 0.38,
        "distribution": "Distribuzione",
        "replication": "Fisica (Completa)",
        "domicile": "Paesi Bassi",
        "currency": "EUR",
        "hedged": False,
        "provider": "VanEck",
        "geography": {"Europa": 42.0, "Nord America": 38.0, "Pacifico": 20.0},
        "default_cagr_pct": 9.5,
        "default_vol_pct": 14.4,
        "default_div_yield_pct": 4.10,
        "notes_it": "100 titoli globali selezionati per sostenibilità e crescita del dividendo.",
    },
    {
        "symbol": "AGGH.MI",
        "isin": "IE00BDBRDM35",
        "name": "iShares Core Global Aggregate Bond UCITS ETF EUR Hedged (Acc)",
        "category": "Obbligazionario",
        "asset_class": "Bond",
        "benchmark": "Bloomberg Global Aggregate Bond (EUR Hedged)",
        "ter_pct": 0.10,
        "distribution": "Accumulazione",
        "replication": "Fisica (Campionamento)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": True,
        "provider": "iShares (BlackRock)",
        "geography": {"Stati Uniti": 44.0, "Area Euro": 24.0, "Giappone": 11.0, "Altri": 21.0},
        "default_cagr_pct": 2.4,
        "default_vol_pct": 5.4,
        "default_div_yield_pct": 3.30,
        "notes_it": "Obbligazionario globale Investment Grade coperto in Euro (governativi + corporate).",
    },
    {
        "symbol": "VAGF.DE",
        "isin": "IE00BG47KH54",
        "name": "Vanguard Global Aggregate Bond UCITS ETF EUR Hedged (Acc)",
        "category": "Obbligazionario",
        "asset_class": "Bond",
        "benchmark": "Bloomberg Global Aggregate Float Adjusted (EUR Hedged)",
        "ter_pct": 0.10,
        "distribution": "Accumulazione",
        "replication": "Fisica (Campionamento)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": True,
        "provider": "Vanguard",
        "geography": {"Stati Uniti": 43.0, "Area Euro": 25.0, "Giappone": 11.0, "Altri": 21.0},
        "default_cagr_pct": 2.4,
        "default_vol_pct": 5.4,
        "default_div_yield_pct": 3.30,
        "notes_it": "Alternativa Vanguard a AGGH con copertura cambio Euro e TER 0.10%.",
    },
    {
        "symbol": "XGLE.MI",
        "isin": "LU0290355717",
        "name": "Xtrackers II Eurozone Government Bond UCITS ETF 1C",
        "category": "Obbligazionario",
        "asset_class": "Bond",
        "benchmark": "iBoxx Eurozone Sovereigns",
        "ter_pct": 0.15,
        "distribution": "Accumulazione",
        "replication": "Fisica (Campionamento)",
        "domicile": "Lussemburgo",
        "currency": "EUR",
        "hedged": False,
        "provider": "Xtrackers (DWS)",
        "geography": {"Francia": 25.0, "Italia": 23.0, "Germania": 21.0, "Spagna": 14.0, "Altri Eurozona": 17.0},
        "default_cagr_pct": 2.1,
        "default_vol_pct": 6.2,
        "default_div_yield_pct": 3.10,
        "notes_it": "Titoli di Stato Area Euro (tassazione agevolata 12.5% in Italia per quota White List).",
    },
    {
        "symbol": "XEON.DE",
        "isin": "LU0290358497",
        "name": "Xtrackers II EUR Overnight Rate Swap UCITS ETF 1C",
        "category": "Monetario",
        "asset_class": "Money Market",
        "benchmark": "Solactive €STR + 8.5 bps",
        "ter_pct": 0.10,
        "distribution": "Accumulazione",
        "replication": "Sintetica (Swap)",
        "domicile": "Lussemburgo",
        "currency": "EUR",
        "hedged": False,
        "provider": "Xtrackers (DWS)",
        "geography": {"Area Euro": 100.0},
        "default_cagr_pct": 2.6,
        "default_vol_pct": 0.4,
        "default_div_yield_pct": 0.0,
        "notes_it": "ETF monetario sul tasso BCE (€STR): volatilità quasi zero per fondo d'emergenza e liquidità.",
    },
    {
        "symbol": "SGLD.MI",
        "isin": "IE00B579F325",
        "name": "Invesco Physical Gold ETC",
        "category": "Oro & Materie Prime",
        "asset_class": "Commodity",
        "benchmark": "LBMA Gold Price PM",
        "ter_pct": 0.12,
        "distribution": "Accumulazione",
        "replication": "Fisica (Oro allocato)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "Invesco",
        "geography": {"Oro Fisico (Londra)": 100.0},
        "default_cagr_pct": 8.8,
        "default_vol_pct": 14.6,
        "default_div_yield_pct": 0.0,
        "notes_it": "ETC garantito da oro fisico allocato, ottimo decorrelatore in portafogli All-Weather.",
    },
    {
        "symbol": "IGLN.L",
        "isin": "IE00B4ND3602",
        "name": "iShares Physical Gold ETC",
        "category": "Oro & Materie Prime",
        "asset_class": "Commodity",
        "benchmark": "LBMA Gold Price",
        "ter_pct": 0.12,
        "distribution": "Accumulazione",
        "replication": "Fisica (Oro allocato)",
        "domicile": "Irlanda",
        "currency": "USD",
        "hedged": False,
        "provider": "iShares (BlackRock)",
        "geography": {"Oro Fisico": 100.0},
        "default_cagr_pct": 8.9,
        "default_vol_pct": 14.6,
        "default_div_yield_pct": 0.0,
        "notes_it": "ETC su oro fisico a basso TER (0.12%).",
    },
    {
        "symbol": "VNGA80.DE",
        "isin": "IE00BMVB5R75",
        "name": "Vanguard LifeStrategy 80% Equity UCITS ETF (Acc)",
        "category": "Multi-Asset",
        "asset_class": "Multi-Asset",
        "benchmark": "80% Global Equity / 20% Global Bond",
        "ter_pct": 0.25,
        "distribution": "Accumulazione",
        "replication": "Fisica (Fondo di ETF)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "Vanguard",
        "geography": {"Nord America": 55.0, "Europa": 20.0, "Mercati Emergenti": 9.0, "Pacifico & Altri": 16.0},
        "default_cagr_pct": 8.4,
        "default_vol_pct": 12.2,
        "default_div_yield_pct": 1.80,
        "notes_it": "Portafoglio bilanciato automatico 80/20 ribilanciato internamente da Vanguard.",
    },
    {
        "symbol": "VNGA60.DE",
        "isin": "IE00BMVB5P51",
        "name": "Vanguard LifeStrategy 60% Equity UCITS ETF (Acc)",
        "category": "Multi-Asset",
        "asset_class": "Multi-Asset",
        "benchmark": "60% Global Equity / 40% Global Bond",
        "ter_pct": 0.25,
        "distribution": "Accumulazione",
        "replication": "Fisica (Fondo di ETF)",
        "domicile": "Irlanda",
        "currency": "EUR",
        "hedged": False,
        "provider": "Vanguard",
        "geography": {"Nord America": 48.0, "Europa": 25.0, "Mercati Emergenti": 8.0, "Pacifico & Altri": 19.0},
        "default_cagr_pct": 6.9,
        "default_vol_pct": 9.8,
        "default_div_yield_pct": 2.10,
        "notes_it": "Classico portafoglio 60/40 chiavi in mano con ribilanciamento automatico.",
    },
    {
        "symbol": "SPY",
        "isin": "US78462F1030",
        "name": "SPDR S&P 500 ETF Trust",
        "category": "Azionario USA",
        "asset_class": "Equity",
        "benchmark": "S&P 500 TR",
        "ter_pct": 0.09,
        "distribution": "Distribuzione",
        "replication": "Fisica (Completa)",
        "domicile": "USA",
        "currency": "USD",
        "hedged": False,
        "provider": "SPDR (State Street)",
        "geography": {"Stati Uniti": 100.0},
        "default_cagr_pct": 12.4,
        "default_vol_pct": 16.5,
        "default_div_yield_pct": 1.25,
        "notes_it": "ETF USA benchmark su S&P 500 (non armonizzato UCITS).",
    },
    {
        "symbol": "VOO",
        "isin": "US9229083632",
        "name": "Vanguard S&P 500 ETF",
        "category": "Azionario USA",
        "asset_class": "Equity",
        "benchmark": "S&P 500 TR",
        "ter_pct": 0.03,
        "distribution": "Distribuzione",
        "replication": "Fisica (Completa)",
        "domicile": "USA",
        "currency": "USD",
        "hedged": False,
        "provider": "Vanguard",
        "geography": {"Stati Uniti": 100.0},
        "default_cagr_pct": 12.5,
        "default_vol_pct": 16.5,
        "default_div_yield_pct": 1.28,
        "notes_it": "ETF Vanguard US su S&P 500 (TER 0.03%).",
    },
    {
        "symbol": "VT",
        "isin": "US9220427424",
        "name": "Vanguard Total World Stock ETF",
        "category": "Azionario Globale",
        "asset_class": "Equity",
        "benchmark": "FTSE Global All Cap",
        "ter_pct": 0.07,
        "distribution": "Distribuzione",
        "replication": "Fisica (Campionamento)",
        "domicile": "USA",
        "currency": "USD",
        "hedged": False,
        "provider": "Vanguard",
        "geography": {"Stati Uniti": 62.5, "Europa": 15.5, "Mercati Emergenti": 10.5, "Pacifico": 11.5},
        "default_cagr_pct": 10.0,
        "default_vol_pct": 15.6,
        "default_div_yield_pct": 1.85,
        "notes_it": "Equivalente USA di VWCE su tutto il mercato azionario mondiale (incluse small cap).",
    },
    {
        "symbol": "QQQ",
        "isin": "US46090E1038",
        "name": "Invesco QQQ Trust (Nasdaq 100)",
        "category": "Tematici & Tech",
        "asset_class": "Equity",
        "benchmark": "NASDAQ-100",
        "ter_pct": 0.20,
        "distribution": "Distribuzione",
        "replication": "Fisica (Completa)",
        "domicile": "USA",
        "currency": "USD",
        "hedged": False,
        "provider": "Invesco",
        "geography": {"Stati Uniti": 98.5, "Altri": 1.5},
        "default_cagr_pct": 16.5,
        "default_vol_pct": 21.8,
        "default_div_yield_pct": 0.60,
        "notes_it": "Storico ETF USA sul Nasdaq-100.",
    },
    {
        "symbol": "SCHD",
        "isin": "US8085247976",
        "name": "Schwab U.S. Dividend Equity ETF",
        "category": "Dividendi",
        "asset_class": "Equity",
        "benchmark": "Dow Jones U.S. Dividend 100",
        "ter_pct": 0.06,
        "distribution": "Distribuzione",
        "replication": "Fisica (Completa)",
        "domicile": "USA",
        "currency": "USD",
        "hedged": False,
        "provider": "Charles Schwab",
        "geography": {"Stati Uniti": 100.0},
        "default_cagr_pct": 10.8,
        "default_vol_pct": 14.5,
        "default_div_yield_pct": 3.55,
        "notes_it": "Benchmark USA per strategie Dividend Growth FIRE.",
    },
    {
        "symbol": "BND",
        "isin": "US9219378356",
        "name": "Vanguard Total Bond Market ETF",
        "category": "Obbligazionario",
        "asset_class": "Bond",
        "benchmark": "Bloomberg U.S. Aggregate Float Adjusted",
        "ter_pct": 0.03,
        "distribution": "Distribuzione",
        "replication": "Fisica (Campionamento)",
        "domicile": "USA",
        "currency": "USD",
        "hedged": False,
        "provider": "Vanguard",
        "geography": {"Stati Uniti": 100.0},
        "default_cagr_pct": 2.8,
        "default_vol_pct": 5.6,
        "default_div_yield_pct": 3.80,
        "notes_it": "Obbligazionario totale USA.",
    },
    {
        "symbol": "GLD",
        "isin": "US78463V1070",
        "name": "SPDR Gold Shares",
        "category": "Oro & Materie Prime",
        "asset_class": "Commodity",
        "benchmark": "LBMA Gold Price",
        "ter_pct": 0.40,
        "distribution": "Accumulazione",
        "replication": "Fisica (Oro allocato)",
        "domicile": "USA",
        "currency": "USD",
        "hedged": False,
        "provider": "SPDR (State Street)",
        "geography": {"Oro Fisico": 100.0},
        "default_cagr_pct": 8.7,
        "default_vol_pct": 14.7,
        "default_div_yield_pct": 0.0,
        "notes_it": "ETF su oro fisico quotato al NYSE.",
    },
]

_CATALOG_BY_SYM: Dict[str, Dict[str, Any]] = {e["symbol"].upper(): e for e in ETF_CATALOG}
_CATALOG_BY_ISIN: Dict[str, List[Dict[str, Any]]] = {}
for _e in ETF_CATALOG:
    _CATALOG_BY_ISIN.setdefault(_e["isin"].upper(), []).append(_e)


def _safe_sym(sym: str) -> str:
    raw = str(sym or "").strip().upper()
    if not raw or ".." in raw or "/" in raw or "\\" in raw:
        return ""
    cleaned = re.sub(r"[^A-Za-z0-9._=\-^]", "", raw).lstrip(".")
    if not cleaned or ".." in cleaned or len(cleaned) > 24:
        return ""
    return cleaned


def _cache_file(sym: str) -> str:
    os.makedirs(_CACHE_DIR, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._\-]", "_", sym.upper())
    return os.path.join(_CACHE_DIR, f"{safe}.json")


def _read_cache(sym: str) -> Optional[Dict[str, Any]]:
    sym_u = sym.upper()
    with _MEM_LOCK:
        mem = _MEM_CACHE.get(sym_u)
        if mem and (time.time() - mem.get("_ts", 0)) < _CACHE_TTL_SEC:
            if mem["data"].get("_v") == _CACHE_SCHEMA_VERSION:
                return mem["data"]
    fp = _cache_file(sym_u)
    if os.path.exists(fp):
        try:
            with open(fp, "r", encoding="utf-8") as f:
                blob = json.load(f)
            if (time.time() - float(blob.get("fetched_at", 0))) < _CACHE_TTL_SEC:
                data = blob.get("data")
                if data and data.get("_v") == _CACHE_SCHEMA_VERSION:
                    with _MEM_LOCK:
                        _MEM_CACHE[sym_u] = {"_ts": float(blob.get("fetched_at", 0)), "data": data}
                    return data
        except Exception:
            pass
    return None


def _write_cache(sym: str, data: Dict[str, Any]) -> None:
    sym_u = sym.upper()
    now = time.time()
    with _MEM_LOCK:
        _MEM_CACHE[sym_u] = {"_ts": now, "data": data}
    try:
        fp = _cache_file(sym_u)
        with open(fp, "w", encoding="utf-8") as f:
            json.dump({"fetched_at": now, "data": data}, f)
    except Exception:
        pass


def get_catalog_categories() -> List[str]:
    cats = []
    seen = set()
    for e in ETF_CATALOG:
        c = e["category"]
        if c not in seen:
            seen.add(c)
            cats.append(c)
    return cats


def search_etfs(query: str = "", category: str = "", limit: int = 24) -> Dict[str, Any]:
    """
    Search ETFs across the curated UCITS/US catalog and live Yahoo Finance search.
    Supports ticker, ISIN (e.g. IE00BK5BQT80), name, provider, or benchmark.
    """
    q = str(query or "").strip()
    ql = q.lower()
    cat_l = str(category or "").strip().lower()
    results: List[Dict[str, Any]] = []
    seen_syms = set()

    def _add_catalog_item(item: Dict[str, Any], score: int = 0):
        s = item["symbol"].upper()
        if s in seen_syms:
            return
        seen_syms.add(s)
        results.append({
            "symbol": s,
            "isin": item.get("isin"),
            "name": item.get("name"),
            "category": item.get("category"),
            "asset_class": item.get("asset_class"),
            "benchmark": item.get("benchmark"),
            "ter_pct": item.get("ter_pct"),
            "distribution": item.get("distribution"),
            "replication": item.get("replication"),
            "domicile": item.get("domicile"),
            "currency": item.get("currency"),
            "provider": item.get("provider"),
            "default_cagr_pct": item.get("default_cagr_pct"),
            "default_vol_pct": item.get("default_vol_pct"),
            "in_catalog": True,
            "_score": score,
        })

    # 1) Curated catalog matching
    for item in ETF_CATALOG:
        if cat_l and cat_l != "tutte" and item["category"].lower() != cat_l:
            continue
        if not ql:
            _add_catalog_item(item, score=0)
            continue
        sym_l = item["symbol"].lower()
        isin_l = (item.get("isin") or "").lower()
        name_l = (item.get("name") or "").lower()
        bench_l = (item.get("benchmark") or "").lower()
        prov_l = (item.get("provider") or "").lower()
        cat_item_l = (item.get("category") or "").lower()
        if sym_l == ql or isin_l == ql:
            _add_catalog_item(item, score=0)
        elif sym_l.startswith(ql) or isin_l.startswith(ql):
            _add_catalog_item(item, score=1)
        elif any(ql in field for field in (name_l, bench_l, prov_l, cat_item_l, sym_l)):
            _add_catalog_item(item, score=2)

    # 2) Live Yahoo Finance autocomplete when user typed a query
    if ql and (not cat_l or not results):
        # If a category filter yielded zero catalog hits for the typed query,
        # also match against the rest of the curated catalog before Yahoo lookup.
        if cat_l and not results:
            for item in ETF_CATALOG:
                sym_l = item["symbol"].lower()
                isin_l = (item.get("isin") or "").lower()
                name_l = (item.get("name") or "").lower()
                bench_l = (item.get("benchmark") or "").lower()
                prov_l = (item.get("provider") or "").lower()
                if sym_l == ql or isin_l == ql:
                    _add_catalog_item(item, score=0)
                elif sym_l.startswith(ql) or isin_l.startswith(ql):
                    _add_catalog_item(item, score=1)
                elif any(ql in field for field in (name_l, bench_l, prov_l, sym_l)):
                    _add_catalog_item(item, score=2)
        try:
            r = httpx.get(
                "https://query1.finance.yahoo.com/v1/finance/search",
                params={"q": q, "quotesCount": 18, "newsCount": 0},
                headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
                timeout=6,
            )
            if r.status_code == 200:
                quotes = (r.json() or {}).get("quotes") or []
                for qt in quotes:
                    qtype = str(qt.get("quoteType") or "").upper()
                    sym = str(qt.get("symbol") or "").upper()
                    if not sym or qtype not in ("ETF", "MUTUALFUND"):
                        continue
                    if sym in seen_syms:
                        continue
                    seen_syms.add(sym)
                    cat_entry = _CATALOG_BY_SYM.get(sym)
                    long_n = qt.get("longname") or qt.get("shortname") or sym
                    # Heuristic distribution detection from name
                    dist_guess = "Accumulazione" if re.search(r"\b(acc|accum|1c)\b", long_n, re.I) else (
                        "Distribuzione" if re.search(r"\b(dist|dis|income|dividend)\b", long_n, re.I) else "N/D"
                    )
                    results.append({
                        "symbol": sym,
                        "isin": cat_entry["isin"] if cat_entry else (q.upper() if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{10}", q.upper()) else None),
                        "name": cat_entry["name"] if cat_entry else long_n,
                        "category": cat_entry["category"] if cat_entry else (qt.get("exchDisp") or "ETF"),
                        "asset_class": cat_entry["asset_class"] if cat_entry else "ETF",
                        "benchmark": cat_entry["benchmark"] if cat_entry else qt.get("exchDisp"),
                        "ter_pct": cat_entry["ter_pct"] if cat_entry else None,
                        "distribution": cat_entry["distribution"] if cat_entry else dist_guess,
                        "replication": cat_entry["replication"] if cat_entry else "N/D",
                        "domicile": cat_entry["domicile"] if cat_entry else "N/D",
                        "currency": cat_entry["currency"] if cat_entry else None,
                        "provider": cat_entry["provider"] if cat_entry else (qt.get("exchDisp") or "Yahoo Finance"),
                        "in_catalog": bool(cat_entry),
                        "_score": 3 if qtype == "ETF" else 4,
                    })
        except Exception as e:
            logger.debug("Yahoo ETF search fallback failed for %r: %s", q, e)

    results.sort(key=lambda x: (x.pop("_score", 5), 0 if x.get("in_catalog") else 1, x["symbol"]))
    return {
        "ok": True,
        "query": q,
        "category": category,
        "categories": get_catalog_categories(),
        "rows": results[:limit],
    }


def _infer_distribution(name: str, catalog_entry: Optional[Dict[str, Any]]) -> str:
    if catalog_entry and catalog_entry.get("distribution"):
        return catalog_entry["distribution"]
    if re.search(r"\b(acc|accum|accumulation|1c)\b", name or "", re.I):
        return "Accumulazione"
    if re.search(r"\b(dist|dis|distribution|dividend|1d|inc)\b", name or "", re.I):
        return "Distribuzione"
    return "N/D"


def _infer_ter(info: Dict[str, Any], funds_data: Any, catalog_entry: Optional[Dict[str, Any]]) -> tuple[float, bool]:
    if catalog_entry and catalog_entry.get("ter_pct") is not None:
        return float(catalog_entry["ter_pct"]), False
    for key in ("netExpenseRatio", "annualReportExpenseRatio"):
        val = info.get(key)
        if val is not None:
            try:
                f = float(val)
                # yfinance sometimes returns 0.22 (already %) or 0.0022 (ratio)
                if 0 < f < 0.05:
                    f = f * 100.0
                if 0 < f < 5.0:
                    return round(f, 3), False
            except Exception:
                pass
    if funds_data is not None:
        try:
            ops = getattr(funds_data, "fund_operations", None)
            if ops is not None and not ops.empty and "Annual Report Expense Ratio" in ops.index:
                v = ops.loc["Annual Report Expense Ratio"].iloc[0]
                if pd.notna(v):
                    f = float(v)
                    if 0 < f < 0.05:
                        f = f * 100.0
                    if 0 < f < 5.0:
                        return round(f, 3), False
        except Exception:
            pass
    # Conservative UCITS/ETF default estimate if provider omits it
    return 0.25, True


def _compute_history_metrics(hist_m: pd.DataFrame, hist_d: Optional[pd.DataFrame]) -> Dict[str, Any]:
    """Compute CAGR, Volatility, Sharpe, Max Drawdown, Calendar Years, and Growth-of-10k."""
    if hist_m is None or hist_m.empty or "Close" not in hist_m.columns:
        return {
            "has_history": False,
            "years_history": 0.0,
            "metrics": {},
            "calendar_returns": [],
            "growth_10k": [],
            "monthly_returns": [],
        }

    s = hist_m["Close"].dropna()
    s = s[s > 0]
    if len(s) < 3:
        return {
            "has_history": False,
            "years_history": 0.0,
            "metrics": {},
            "calendar_returns": [],
            "growth_10k": [],
            "monthly_returns": [],
        }

    # Ensure timezone-naive date strings
    dates = [pd.Timestamp(idx).strftime("%Y-%m-%d") for idx in s.index]
    vals = s.astype(float).tolist()

    # Latest daily price & 1D / 1M / YTD from daily series if available
    latest_price = vals[-1]
    change_1d_pct = None
    ret_1m_pct = None
    ret_ytd_pct = None

    if hist_d is not None and not hist_d.empty and "Close" in hist_d.columns:
        sd = hist_d["Close"].dropna()
        sd = sd[sd > 0]
        if len(sd) >= 1:
            latest_price = float(sd.iloc[-1])
        if len(sd) >= 2:
            change_1d_pct = round(((float(sd.iloc[-1]) / float(sd.iloc[-2])) - 1.0) * 100.0, 2)
        if len(sd) >= 22:
            ret_1m_pct = round(((float(sd.iloc[-1]) / float(sd.iloc[-22])) - 1.0) * 100.0, 2)
        cur_year = pd.Timestamp(sd.index[-1]).year
        prev_year_rows = sd[pd.Index([pd.Timestamp(x).year for x in sd.index]) < cur_year]
        if len(prev_year_rows) >= 1:
            ret_ytd_pct = round(((float(sd.iloc[-1]) / float(prev_year_rows.iloc[-1])) - 1.0) * 100.0, 2)
        else:
            ret_ytd_pct = round(((float(sd.iloc[-1]) / float(sd.iloc[0])) - 1.0) * 100.0, 2)

    # Monthly returns array
    arr = np.array(vals, dtype=float)
    m_rets = np.diff(arr) / arr[:-1]
    m_dates = dates[1:]

    # Trim extreme >100% single-month data glitches if any
    valid_mask = np.isfinite(m_rets) & (m_rets > -0.95) & (m_rets < 2.0)
    m_rets_clean = m_rets[valid_mask]

    n_months = len(m_rets_clean)
    years_hist = round(n_months / 12.0, 2)

    def _window_stats(months: int):
        if len(arr) <= months:
            return None, None, None
        sub = arr[-months - 1:]
        start_v = float(sub[0])
        end_v = float(sub[-1])
        if start_v <= 0:
            return None, None, None
        cum = ((end_v / start_v) - 1.0) * 100.0
        yrs = months / 12.0
        cagr = ((end_v / start_v) ** (1.0 / yrs) - 1.0) * 100.0
        sub_r = np.diff(sub) / sub[:-1]
        sub_r = sub_r[np.isfinite(sub_r) & (sub_r > -0.95) & (sub_r < 2.0)]
        w_vol = float(np.std(sub_r, ddof=1) * math.sqrt(12.0) * 100.0) if len(sub_r) >= 6 else None
        return round(float(cum), 2), round(float(cagr), 2), (round(w_vol, 2) if w_vol is not None else None)

    r1y_cum, _, _ = _window_stats(12)
    r3y_cum, r3y_cagr, _ = _window_stats(36)
    r5y_cum, r5y_cagr, vol_5y = _window_stats(60)
    r10y_cum, r10y_cagr, vol_10y = _window_stats(120)
    r15y_cum, r15y_cagr, vol_15y = _window_stats(180)
    r20y_cum, r20y_cagr, vol_20y = _window_stats(240)

    max_cum = round(float((arr[-1] / arr[0]) - 1.0) * 100.0, 2)
    max_cagr = round(float(((arr[-1] / arr[0]) ** (12.0 / max(1, len(arr) - 1))) - 1.0) * 100.0, 2)

    vol_ann = float(np.std(m_rets_clean, ddof=1) * math.sqrt(12.0) * 100.0) if len(m_rets_clean) >= 6 else 0.0
    rf_annual = 3.0  # 3% reference risk-free EUR/USD rate
    sharpe = round(float((max_cagr - rf_annual) / vol_ann), 2) if vol_ann > 0.05 else 0.0

    # Max drawdown
    peaks = np.maximum.accumulate(arr)
    dds = (arr / peaks) - 1.0
    trough_idx = int(np.argmin(dds))
    max_dd = round(float(dds[trough_idx]) * 100.0, 2)
    peak_idx = int(np.argmax(arr[: trough_idx + 1])) if trough_idx >= 0 else 0
    calmar = round(float(max_cagr / abs(max_dd)), 2) if max_dd < -0.5 else 0.0

    # Calendar year returns (from monthly end-of-year closes)
    df_m = pd.DataFrame({"date": pd.to_datetime(dates), "close": vals})
    df_m["year"] = df_m["date"].dt.year
    year_last = df_m.groupby("year")["close"].last()
    cal_rets = []
    yrs_sorted = list(year_last.index)
    for idx_y in range(1, len(yrs_sorted)):
        y = int(yrs_sorted[idx_y])
        prev_c = float(year_last.iloc[idx_y - 1])
        cur_c = float(year_last.iloc[idx_y])
        if prev_c > 0:
            cal_rets.append({"year": y, "return_pct": round(((cur_c / prev_c) - 1.0) * 100.0, 2)})

    # Growth of 10,000 normalized
    base_v = float(arr[0]) if arr[0] > 0 else 1.0
    growth_10k = [
        {"date": d[:7], "value": round((float(v) / base_v) * 10000.0, 2), "price": round(float(v), 4)}
        for d, v in zip(dates, vals)
    ]

    monthly_returns = [
        {"date": d[:7], "ret": round(float(r), 6)}
        for d, r in zip(m_dates, m_rets)
        if np.isfinite(r)
    ]

    return {
        "has_history": True,
        "years_history": years_hist,
        "latest_price": round(latest_price, 4),
        "change_1d_pct": change_1d_pct,
        "metrics": {
            "ret_1m_pct": ret_1m_pct,
            "ret_ytd_pct": ret_ytd_pct,
            "ret_1y_pct": r1y_cum,
            "ret_3y_cum_pct": r3y_cum,
            "ret_3y_cagr_pct": r3y_cagr,
            "ret_5y_cum_pct": r5y_cum,
            "ret_5y_cagr_pct": r5y_cagr,
            "vol_5y_pct": vol_5y,
            "ret_10y_cum_pct": r10y_cum,
            "ret_10y_cagr_pct": r10y_cagr,
            "vol_10y_pct": vol_10y,
            "ret_15y_cum_pct": r15y_cum,
            "ret_15y_cagr_pct": r15y_cagr,
            "vol_15y_pct": vol_15y,
            "ret_20y_cum_pct": r20y_cum,
            "ret_20y_cagr_pct": r20y_cagr,
            "vol_20y_pct": vol_20y,
            "ret_max_cum_pct": max_cum,
            "ret_max_cagr_pct": max_cagr,
            "volatility_ann_pct": round(vol_ann, 2),
            "sharpe_ratio": sharpe,
            "max_drawdown_pct": max_dd,
            "max_dd_peak_date": dates[peak_idx][:7],
            "max_dd_trough_date": dates[trough_idx][:7],
            "calmar_ratio": calmar,
        },
        "calendar_returns": cal_rets[-12:],
        "growth_10k": growth_10k,
        "monthly_returns": monthly_returns,
    }


def _extract_composition(info: Dict[str, Any], funds_data: Any, catalog_entry: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    asset_alloc = {"equity": 0.0, "bond": 0.0, "cash": 0.0, "other": 0.0}
    top_holdings: List[Dict[str, Any]] = []
    sector_weights: List[Dict[str, Any]] = []

    if funds_data is not None:
        # Asset classes
        try:
            ac = getattr(funds_data, "asset_classes", None) or {}
            if isinstance(ac, dict) and ac:
                eq = float(ac.get("stockPosition") or 0.0) * 100.0
                bd = float(ac.get("bondPosition") or 0.0) * 100.0
                ca = float(ac.get("cashPosition") or 0.0) * 100.0
                ot = (
                    float(ac.get("preferredPosition") or 0.0)
                    + float(ac.get("convertiblePosition") or 0.0)
                    + float(ac.get("otherPosition") or 0.0)
                ) * 100.0
                tot = eq + bd + ca + ot
                if tot > 0:
                    asset_alloc = {
                        "equity": round(eq, 2),
                        "bond": round(bd, 2),
                        "cash": round(ca, 2),
                        "other": round(ot, 2),
                    }
        except Exception:
            pass

        # Top holdings
        try:
            th = getattr(funds_data, "top_holdings", None)
            if th is not None and not th.empty:
                for idx_sym, row in th.head(10).iterrows():
                    w = float(row.get("Holding Percent") or 0.0)
                    if w <= 1.0:
                        w *= 100.0
                    top_holdings.append({
                        "symbol": str(idx_sym),
                        "name": str(row.get("Name") or idx_sym),
                        "weight_pct": round(w, 2),
                    })
        except Exception:
            pass

        # Sector weightings
        try:
            sw = getattr(funds_data, "sector_weightings", None) or {}
            if isinstance(sw, dict):
                for k, v in sw.items():
                    w = float(v or 0.0)
                    if w <= 1.0:
                        w *= 100.0
                    if w > 0.05:
                        sector_weights.append({
                            "key": k,
                            "sector": _SECTOR_LABELS_IT.get(k, k.replace("_", " ").title()),
                            "weight_pct": round(w, 2),
                        })
                sector_weights.sort(key=lambda x: x["weight_pct"], reverse=True)
        except Exception:
            pass

    # Fallbacks from catalog asset_class if Yahoo didn't populate asset_classes
    if sum(asset_alloc.values()) < 1.0 and catalog_entry:
        ac_type = catalog_entry.get("asset_class", "Equity")
        if ac_type == "Bond":
            asset_alloc = {"equity": 0.0, "bond": 100.0, "cash": 0.0, "other": 0.0}
        elif ac_type == "Money Market":
            asset_alloc = {"equity": 0.0, "bond": 0.0, "cash": 100.0, "other": 0.0}
        elif ac_type == "Commodity":
            asset_alloc = {"equity": 0.0, "bond": 0.0, "cash": 0.0, "other": 100.0}
        elif ac_type == "Multi-Asset":
            if "80" in catalog_entry.get("symbol", ""):
                asset_alloc = {"equity": 80.0, "bond": 20.0, "cash": 0.0, "other": 0.0}
            elif "60" in catalog_entry.get("symbol", ""):
                asset_alloc = {"equity": 60.0, "bond": 40.0, "cash": 0.0, "other": 0.0}
            else:
                asset_alloc = {"equity": 60.0, "bond": 40.0, "cash": 0.0, "other": 0.0}
        else:
            asset_alloc = {"equity": 100.0, "bond": 0.0, "cash": 0.0, "other": 0.0}

    geo_weights: List[Dict[str, Any]] = []
    if catalog_entry and catalog_entry.get("geography"):
        for reg, pct in catalog_entry["geography"].items():
            geo_weights.append({"region": reg, "weight_pct": round(float(pct), 2)})
        geo_weights.sort(key=lambda x: x["weight_pct"], reverse=True)

    return {
        "asset_allocation": asset_alloc,
        "top_holdings": top_holdings,
        "sector_weights": sector_weights,
        "geography_weights": geo_weights,
    }


def get_etf_profile(symbol: str, force_refresh: bool = False) -> Dict[str, Any]:
    """
    Retrieve JustETF-style comprehensive profile for an ETF symbol.
    Combines curated UCITS/US metadata with live Yahoo Finance info, holdings,
    sector allocations, and real adjusted historical prices.
    """
    sym = _safe_sym(symbol)
    if not sym:
        return {"ok": False, "error": "Simbolo ETF non valido."}

    if not force_refresh:
        cached = _read_cache(sym)
        if cached:
            return cached

    cat_entry = _CATALOG_BY_SYM.get(sym)
    info: Dict[str, Any] = {}
    funds_data = None
    hist_m = pd.DataFrame()
    hist_d = pd.DataFrame()
    live_ok = False

    try:
        import yfinance as yf
        t = yf.Ticker(sym)
        try:
            info = t.info or {}
        except Exception:
            info = {}
        try:
            funds_data = getattr(t, "funds_data", None)
        except Exception:
            funds_data = None
        try:
            hist_m = t.history(period="max", interval="1mo", auto_adjust=True)
        except Exception:
            hist_m = pd.DataFrame()
        try:
            hist_d = t.history(period="1y", interval="1d", auto_adjust=True)
        except Exception:
            hist_d = pd.DataFrame()
        if (info and (info.get("shortName") or info.get("longName"))) or not hist_m.empty:
            live_ok = True
    except Exception as e:
        logger.warning("yfinance fetch failed for %s: %s", sym, e)

    hist_stats = _compute_history_metrics(hist_m, hist_d)
    comp = _extract_composition(info, funds_data, cat_entry)

    name = (
        (cat_entry or {}).get("name")
        or info.get("longName")
        or info.get("shortName")
        or sym
    )
    ter_pct, ter_estimated = _infer_ter(info, funds_data, cat_entry)
    distribution = _infer_distribution(name, cat_entry)
    currency = info.get("currency") or (cat_entry or {}).get("currency") or "EUR"

    # AUM (Total Assets)
    total_assets = info.get("totalAssets")
    aum_millions = round(float(total_assets) / 1e6, 1) if total_assets else None

    # Dividend Yield (%)
    div_yield_pct = None
    for k in ("trailingAnnualDividendYield", "dividendYield", "yield"):
        v = info.get(k)
        if v is not None:
            try:
                f = float(v)
                if 0 < f < 0.25:
                    f *= 100.0
                if 0 <= f <= 20.0:
                    div_yield_pct = round(f, 2)
                    break
            except Exception:
                pass
    if div_yield_pct is None and cat_entry:
        div_yield_pct = cat_entry.get("default_div_yield_pct")

    # Recommended baseline expected return & volatility for simulations
    metrics = hist_stats.get("metrics") or {}
    cagr_used = (
        metrics.get("ret_10y_cagr_pct")
        or metrics.get("ret_max_cagr_pct")
        or (cat_entry or {}).get("default_cagr_pct")
        or 7.5
    )
    vol_used = (
        metrics.get("volatility_ann_pct")
        or (cat_entry or {}).get("default_vol_pct")
        or 15.0
    )

    profile = {
        "ok": True,
        "_v": _CACHE_SCHEMA_VERSION,
        "symbol": sym,
        "live_data": live_ok,
        "in_catalog": bool(cat_entry),
        "identity": {
            "symbol": sym,
            "isin": (cat_entry or {}).get("isin") or info.get("isin") or "N/D",
            "name": name,
            "provider": (cat_entry or {}).get("provider") or info.get("fundFamily") or "N/D",
            "benchmark": (cat_entry or {}).get("benchmark") or info.get("category") or "Indice di Mercato",
            "category": (cat_entry or {}).get("category") or info.get("category") or "ETF",
            "asset_class": (cat_entry or {}).get("asset_class") or (
                "Bond" if comp["asset_allocation"]["bond"] > 50 else "Equity"
            ),
            "currency": currency,
            "exchange": info.get("exchange") or info.get("fullExchangeName") or "N/D",
            "domicile": (cat_entry or {}).get("domicile") or ("USA" if currency == "USD" and "." not in sym else "Irlanda / UE"),
            "hedged": bool((cat_entry or {}).get("hedged")),
            "notes_it": (cat_entry or {}).get("notes_it") or info.get("longBusinessSummary") or "",
        },
        "costs_structure": {
            "ter_pct": ter_pct,
            "ter_estimated": ter_estimated,
            "distribution": distribution,
            "replication": (cat_entry or {}).get("replication") or "Fisica / Campionamento",
            "aum_millions": aum_millions,
            "dividend_yield_pct": div_yield_pct,
        },
        "quote": {
            "price": hist_stats.get("latest_price") or info.get("regularMarketPrice") or info.get("previousClose"),
            "currency": currency,
            "change_1d_pct": hist_stats.get("change_1d_pct"),
        },
        "performance": {
            "has_history": hist_stats["has_history"],
            "years_history": hist_stats["years_history"],
            "expected_cagr_pct": round(float(cagr_used), 2),
            "expected_vol_pct": round(float(vol_used), 2),
            **metrics,
            "calendar_returns": hist_stats["calendar_returns"],
            "growth_10k": hist_stats["growth_10k"],
        },
        "composition": comp,
        "monthly_returns": hist_stats["monthly_returns"],
    }

    if live_ok or cat_entry:
        _write_cache(sym, profile)

    return profile
