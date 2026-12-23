"""Grounding Gate & Fact-Checking Engine for AI Deliberations & Financial Narrative.

Inspired by HKUDS/Vibe-Trading Grounding Gate:
- Extracts quantitative assertions (prices, percentages, multiples, financial metrics) from LLM output.
- Links metric-labeled assertions (P/E, RSI, Altman Z, Piotroski F, EPS, revenue, price, fair value,
  margins, ROE, debt/equity, dividend yield) to their specific ground-truth fields first so an
  unrelated matching number elsewhere in the context cannot falsely pass verification.
- Produces an audit report with grounding_score [0.0 - 1.0] and per-claim match_type.
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Set, Tuple


# Regexes to capture numbers, percentages, currency, and financial multiples
_PCT_REGEX = re.compile(r"([+-]?\d+(?:[\.,]\d+)?)\s*%", re.IGNORECASE)
_CURRENCY_REGEX = re.compile(r"\$\s*([+-]?\d+(?:[\.,]\d+)?)|([+-]?\d+(?:[\.,]\d+)?)\s*(?:\$|USD|EUR|€)", re.IGNORECASE)
_MULTIPLE_REGEX = re.compile(r"([+-]?\d+(?:[\.,]\d+)?)\s*x\b|(?:P/E|PE|EV/EBITDA|P/S|P/B|PB)\s*(?:of|di|is|=|:)?\s*([+-]?\d+(?:[\.,]\d+)?)", re.IGNORECASE)
_GENERAL_NUM_REGEX = re.compile(r"\b([+-]?\d+[\.,]\d{1,4})\b")

# Semantic field detectors checked on text preceding each claim span
_FIELD_DETECTORS: List[Tuple[str, re.Pattern]] = [
    ("pe_ratio", re.compile(r"\b(?:p\s*/\s*e|pe\s+ratio|price\s*/\s*earnings|rapporto\s+p/e|pe)\b", re.IGNORECASE)),
    ("eps", re.compile(r"\b(?:eps|utile\s+per\s+azione|earnings\s+per\s+share)\b", re.IGNORECASE)),
    ("rsi", re.compile(r"\b(?:rsi(?:\s*\(?\s*14\s*\)?)?)\b", re.IGNORECASE)),
    ("altman_z", re.compile(r"\b(?:altman\s*z(?:-?\s*score)?)\b", re.IGNORECASE)),
    ("piotroski_f", re.compile(r"\b(?:piotroski\s*f(?:-?\s*score)?)\b", re.IGNORECASE)),
    ("beneish_m", re.compile(r"\b(?:beneish\s*m(?:-?\s*score)?)\b", re.IGNORECASE)),
    ("fair_value", re.compile(r"\b(?:fair\s*value|valore\s+equo|valore\s+intrinseco)\b", re.IGNORECASE)),
    ("price", re.compile(r"\b(?:price|prezzo|quota|trades?\s+at|trading\s+at)\b", re.IGNORECASE)),
    ("revenue", re.compile(r"\b(?:revenue|ricavi|fatturato|sales)\b", re.IGNORECASE)),
    ("gross_margin", re.compile(r"\b(?:gross\s+margin|margine\s+lordo)\b", re.IGNORECASE)),
    ("op_margin", re.compile(r"\b(?:operating\s+margin|op\.?\s*margin|margine\s+operativo)\b", re.IGNORECASE)),
    ("net_margin", re.compile(r"\b(?:net\s+margin|margine\s+netto)\b", re.IGNORECASE)),
    ("roe", re.compile(r"\b(?:roe|return\s+on\s+equity)\b", re.IGNORECASE)),
    ("debt_to_equity", re.compile(r"\b(?:debt\s*/\s*equity|debt\s+to\s+equity|d/e)\b", re.IGNORECASE)),
    ("dividend_yield", re.compile(r"\b(?:dividend\s+yield|rendimento\s+dividendo)\b", re.IGNORECASE)),
]

# Canonical semantic field -> normalized ground-truth key substrings
_KEY_TO_FIELDS: List[Tuple[str, Tuple[str, ...]]] = [
    ("pe_ratio", ("pe_ratio", "pe", "trailingpe", "forwardpe", "p_e")),
    ("eps", ("eps", "eps_diluted", "eps_ttm")),
    ("rsi", ("rsi14", "rsi")),
    ("altman_z", ("altman_z", "altman")),
    ("piotroski_f", ("piotroski_f", "piotroski")),
    ("beneish_m", ("beneish_m", "beneish")),
    ("fair_value", ("fair_value", "avg_fv")),
    ("price", ("price", "last_close", "regular_price", "close")),
    ("revenue", ("revenue", "rev_ttm", "total_revenue")),
    ("gross_margin", ("gross_margin_pct", "gross_margin")),
    ("op_margin", ("op_margin_pct", "operating_margin", "op_margin")),
    ("net_margin", ("net_margin_pct", "net_margin")),
    ("roe", ("roe_pct", "roe")),
    ("debt_to_equity", ("debt_to_equity", "de_ratio")),
    ("dividend_yield", ("dividend_yield_pct", "dividend_yield")),
]


def _parse_num(s: str) -> Optional[float]:
    """Parse string representation of number handling decimal commas."""
    if not s:
        return None
    cleaned = s.replace(",", ".").strip()
    try:
        val = float(cleaned)
        return val if math.isfinite(val) else None
    except Exception:
        return None


def _detect_field(text: str, span: Tuple[int, int]) -> Optional[str]:
    """Detect the closest semantic financial field label referencing span."""
    start, end = span
    prefix = text[max(0, start - 28):start]
    # Also inspect the matched raw token itself (e.g. "P/E: 24.5")
    window = prefix + text[start:end]
    best_field = None
    best_pos = -1
    for field_name, pat in _FIELD_DETECTORS:
        for m in pat.finditer(window):
            if m.end() > best_pos:
                best_pos = m.end()
                best_field = field_name
    return best_field


def extract_claims(text: str) -> List[Dict[str, Any]]:
    """Extract numeric and percentage claims from a narrative text with optional field hints."""
    if not text:
        return []

    claims: List[Dict[str, Any]] = []
    seen_spans: Set[Tuple[int, int]] = set()

    def _add(claim_type: str, raw: str, val: float, span: Tuple[int, int]):
        if any(not (span[1] <= s[0] or span[0] >= s[1]) for s in seen_spans):
            return
        claims.append({
            "type": claim_type,
            "raw": raw,
            "value": val,
            "span": span,
            "field": _detect_field(text, span),
        })
        seen_spans.add(span)

    # 1. Percentages
    for m in _PCT_REGEX.finditer(text):
        val = _parse_num(m.group(1))
        if val is not None:
            _add("percentage", m.group(0), val, m.span())

    # 2. Currency amounts ($ or USD)
    for m in _CURRENCY_REGEX.finditer(text):
        raw_val = m.group(1) or m.group(2)
        val = _parse_num(raw_val)
        if val is not None:
            _add("currency", m.group(0), val, m.span())

    # 3. Valuation multiples (e.g. 15.2x, P/E: 24.5)
    for m in _MULTIPLE_REGEX.finditer(text):
        raw_val = m.group(1) or m.group(2)
        val = _parse_num(raw_val)
        if val is not None:
            _add("multiple", m.group(0), val, m.span())

    # 4. Floating point numbers not already covered
    for m in _GENERAL_NUM_REGEX.finditer(text):
        val = _parse_num(m.group(1))
        if val is not None and abs(val) > 0.0001:
            _add("number", m.group(0), val, m.span())

    return claims


def _num_variants(f: float) -> List[float]:
    out = [f]
    if -1.0 <= f <= 1.0 and abs(f) > 1e-5:
        out.append(round(f * 100.0, 2))
    elif 1.0 < abs(f) <= 100.0:
        out.append(round(f / 100.0, 4))
    return out


def _extract_ground_truth(context_obj: Any) -> Tuple[List[float], Dict[str, List[float]]]:
    """Recursively collect flat numbers AND field-mapped numbers from context_obj."""
    all_nums: List[float] = []
    field_map: Dict[str, List[float]] = {}

    def _record_field(key_name: str, val: float):
        lk = str(key_name).lower().strip()
        for canon, aliases in _KEY_TO_FIELDS:
            if lk in aliases:
                field_map.setdefault(canon, []).extend(_num_variants(val))

    def _walk(obj: Any, parent_key: Optional[str] = None):
        if isinstance(obj, bool):
            return
        if isinstance(obj, (int, float)):
            f = float(obj)
            if math.isfinite(f):
                all_nums.extend(_num_variants(f))
                if parent_key:
                    _record_field(parent_key, f)
        elif isinstance(obj, dict):
            # Support nested {"altman_z": {"score": 8.94}} shapes
            for k, v in obj.items():
                if isinstance(v, dict) and "score" in v and isinstance(v["score"], (int, float)) and not isinstance(v["score"], bool):
                    _record_field(str(k), float(v["score"]))
                _walk(v, str(k))
        elif isinstance(obj, (list, tuple, set)):
            for item in obj:
                _walk(item, parent_key)

    _walk(context_obj)
    return all_nums, field_map


def _is_close(target: float, candidates: List[float], rel_tolerance: float, abs_tolerance: float) -> bool:
    if not candidates:
        return False
    best_diff = min(abs(target - k) for k in candidates)
    rel_diff = best_diff / max(abs(target), 1e-4)
    return bool(best_diff <= abs_tolerance or rel_diff <= rel_tolerance)


def verify_grounding(
    text: str,
    ground_truth: Any,
    rel_tolerance: float = 0.05,
    abs_tolerance: float = 0.35,
) -> Dict[str, Any]:
    """Verify narrative text claims against ground-truth facts.

    Claims tied to a specific financial metric (e.g., P/E, RSI, Altman Z, EPS, price)
    are verified strictly against that field when present in ground_truth.
    """
    if not text:
        return {"grounded": True, "score": 1.0, "total_claims": 0, "verified_claims": 0, "unverified": []}

    claims = extract_claims(text)
    if not claims:
        return {
            "grounded": True,
            "score": 1.0,
            "total_claims": 0,
            "verified_claims": 0,
            "unverified": [],
            "annotated_text": text,
        }

    known_numbers, field_map = _extract_ground_truth(ground_truth)
    if not known_numbers:
        return {
            "grounded": False,
            "score": 0.0,
            "total_claims": len(claims),
            "verified_claims": 0,
            "unverified": [c["raw"] for c in claims],
            "annotated_text": text + " [Dati non verificabili nel contesto]",
        }

    verified_count = 0
    unverified_claims: List[Dict[str, Any]] = []

    for c in claims:
        target = c["value"]
        field = c.get("field")

        if field and field in field_map:
            # Strict semantic match: must match its own field, never an unrelated number
            if _is_close(target, field_map[field], rel_tolerance, abs_tolerance):
                c["verified"] = True
                c["match_type"] = "field_exact"
                verified_count += 1
            else:
                c["verified"] = False
                c["match_type"] = "field_mismatch"
                unverified_claims.append(c)
        elif _is_close(target, known_numbers, rel_tolerance, abs_tolerance):
            c["verified"] = True
            c["match_type"] = "context_pool"
            verified_count += 1
        else:
            c["verified"] = False
            c["match_type"] = "unverified"
            unverified_claims.append(c)

    score = round(verified_count / len(claims), 2)
    is_grounded = bool(score >= 0.75)

    return {
        "grounded": is_grounded,
        "score": score,
        "total_claims": len(claims),
        "verified_claims": verified_count,
        "unverified": [c["raw"] for c in unverified_claims],
        "claims_detail": claims,
    }


def audit_council_member(
    member_res: Dict[str, Any],
    candidate_data: Any,
) -> Dict[str, Any]:
    """Audit an individual council member's vote and commentary for factual grounding."""
    comment = member_res.get("comment", "")
    grounding_res = verify_grounding(comment, candidate_data)

    member_res["grounded"] = grounding_res["grounded"]
    member_res["grounding_score"] = grounding_res["score"]
    member_res["unverified_claims"] = grounding_res["unverified"]

    if not grounding_res["grounded"] and grounding_res["total_claims"] > 0:
        member_res["grounding_warning"] = (
            f"Attenzione: {len(grounding_res['unverified'])} valori citati nel commento non risultano verificati "
            f"rispetto ai dati reali del lake."
        )

    return member_res
