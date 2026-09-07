from __future__ import annotations
from typing import List, Optional
import pydantic as pd

class HealthDoc(pd.BaseModel):
    service: str
    status: str = "ok"
    ts: float

class SeriesRef(pd.BaseModel):
    symbol: str
    source: str
    rows: int

class BarRow(pd.BaseModel):
    date: str
    open: Optional[float] = None
    high: Optional[float] = None
    low: Optional[float] = None
    close: Optional[float] = None
    volume: Optional[float] = None

class ForecastResult(pd.BaseModel):
    symbol: str
    horizon: int
    median: float
    levels: List[float]
    quantiles: List[float]

class FeedbackObject(pd.BaseModel):
    symbol: str
    regime: Optional[str] = None
    point_estimate: float
    uncertainty_low: float
    uncertainty_high: float
    drivers: List[str] = []
    analogues: int = 0
    confidence: Optional[float] = None
    alerts: List[str] = []
