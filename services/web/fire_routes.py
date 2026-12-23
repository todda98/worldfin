"""FastAPI router for the WorldFin FIRE & ETF Planner module."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Header, HTTPException, Request
from pydantic import BaseModel, Field

from services.web.fire_etf import get_etf_profile, search_etfs
from services.web.fire_sim import (
    analyze_portfolio_etfs,
    delete_fire_portfolio,
    list_fire_portfolios,
    run_fire_simulation,
    save_fire_portfolio,
)

router = APIRouter(prefix="/api/fire", tags=["fire"])


class AllocationItem(BaseModel):
    symbol: str
    weight_pct: float = Field(..., gt=0)
    ter_pct: Optional[float] = None
    expected_return_pct: Optional[float] = None


class SavePortfolioRequest(BaseModel):
    id: Optional[str] = None
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    allocations: List[AllocationItem] = Field(..., min_length=1, max_length=30)
    sim_config: Dict[str, Any] = Field(default_factory=dict)


class SimulateRequest(BaseModel):
    allocations: List[AllocationItem] = Field(..., min_length=1, max_length=30)
    initial_capital: float = Field(default=10000.0, ge=0.0, le=1e11)
    monthly_contribution: float = Field(default=600.0, ge=0.0, le=1e8)
    contribution_growth_pct: float = Field(default=2.0, ge=-50.0, le=50.0)
    horizon_years: int = Field(default=25, ge=1, le=60)
    inflation_pct: float = Field(default=2.5, ge=-10.0, le=50.0)
    inflation_mode: str = "cpi_20y"
    ter_mode: str = "auto"
    ter_override_pct: Optional[float] = Field(default=None, ge=0.0, le=10.0)
    broker_fee_monthly: float = Field(default=2.0, ge=0.0, le=10000.0)
    annual_bollo_pct: float = Field(default=0.20, ge=0.0, le=5.0)
    tax_rate_pct: float = Field(default=26.0, ge=0.0, le=80.0)
    return_mode: str = "historical"
    custom_return_pct: Optional[float] = Field(default=None, ge=-50.0, le=50.0)
    custom_vol_pct: Optional[float] = Field(default=None, ge=0.0, le=150.0)
    current_age: Optional[int] = Field(default=30, ge=1, le=120)
    monthly_expenses_today: float = Field(default=2000.0, ge=0.0, le=1e7)
    swr_pct: float = Field(default=4.0, ge=1.0, le=12.0)
    decumulation_years: int = Field(default=30, ge=10, le=50)
    n_sims: int = Field(default=1000, ge=200, le=3000)


def _require_fire_write_auth(request: Request, authorization: Optional[str]):
    from services.web.auth_waitlist import _extract_token, _verify_session
    sess = _verify_session(_extract_token(authorization, request))
    if not sess:
        raise HTTPException(
            status_code=403,
            detail="Autenticazione richiesta per salvare o eliminare portafogli FIRE.",
        )
    return sess


@router.get("/etf/search")
def api_fire_etf_search(q: str = "", category: str = "", limit: int = 24):
    try:
        return search_etfs(query=q, category=category, limit=max(1, min(50, limit)))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/etf/{symbol}")
def api_fire_etf_detail(symbol: str, refresh: bool = False):
    try:
        res = get_etf_profile(symbol, force_refresh=refresh)
        if not res.get("ok"):
            raise HTTPException(status_code=404, detail=res.get("error", "ETF non trovato"))
        return res
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/portfolios")
def api_fire_list_portfolios():
    try:
        return {"ok": True, "portfolios": list_fire_portfolios()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/portfolios")
def api_fire_save_portfolio(body: SavePortfolioRequest, request: Request, authorization: Optional[str] = Header(None)):
    _require_fire_write_auth(request, authorization)
    try:
        saved = save_fire_portfolio(
            name=body.name,
            description=body.description,
            allocations=[a.model_dump() for a in body.allocations],
            sim_config=body.sim_config,
            portfolio_id=body.id,
        )
        return {"ok": True, "portfolio": saved}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/portfolios/{portfolio_id}")
def api_fire_delete_portfolio(portfolio_id: str, request: Request, authorization: Optional[str] = Header(None)):
    _require_fire_write_auth(request, authorization)
    try:
        ok = delete_fire_portfolio(portfolio_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Portafoglio non trovato")
        return {"ok": True, "deleted": portfolio_id}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/analyze")
def api_fire_analyze(allocations: List[AllocationItem] = Body(..., min_length=1, max_length=30)):
    try:
        res = analyze_portfolio_etfs([a.model_dump() for a in allocations])
        res.pop("_aligned_df", None)
        res.pop("_norm_allocs", None)
        return {"ok": True, **res}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/simulate")
def api_fire_simulate(body: SimulateRequest):
    try:
        return run_fire_simulation(body.model_dump())
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
