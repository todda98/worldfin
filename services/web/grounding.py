"""Grounding Gate & Fact-Checking Engine for AI Deliberations & Financial Narrative.

Inspired by HKUDS/Vibe-Trading Grounding Gate:
- Extracts quantitative assertions (prices, percentages, multiples, financial metrics) from LLM output.
- Verifies assertions against ground-truth data in the local lake / candidate context.
- Flags or sanitizes ungrounded hallucinations (invented prices, returns, or balance sheet numbers).
- Produces an audit report with grounding_score [0.0 - 1.0].
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple, Union


# Regexes to capture numbers, percentages, currency, and financial multiples
_PCT_REGEX = re.compile(r"([+-]?\d+(?:[\.,]\d+)?)\s*%", re.IGNORECASE)
_CURRENCY_REGEX = re.compile(r"\$\s*([+-]?\d+(?:[\.,]\d+)?)|([+-]?\d+(?:[\.,]\d+)?)\s*(?:\$|USD|EUR|€)", re.IGNORECASE)
_MULTIPLE_REGEX = re.compile(r"([+-]?\d+(?:[\.,]\d+)?)\s*x\b|(?:P/E|PE|EV/EBITDA|P/S|PB)\s*(?:di|=|:)?\s*([+-]?\d+(?:[\.,]\d+)?)", re.IGNORECASE)
_GENERAL_NUM_REGEX = re.compile(r"\b([+-]?\d+[\.,]\d{1,4})\b")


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


def extract_claims(text: str) -> List[Dict[str, Any]]:
    """Extract numeric and percentage claims from a narrative text."""
    if not text:
        return []

    claims: List[Dict[str, Any]] = []
    seen_spans: Set[Tuple[int, int]] = set()

    # 1. Percentages
    for m in _PCT_REGEX.finditer(text):
        val = _parse_num(m.group(1))
        if val is not None:
            claims.append({
                "type": "percentage",
                "raw": m.group(0),
                "value": val,
                "span": m.span(),
            })
            seen_spans.add(m.span())

    # 2. Currency amounts ($ or USD)
    for m in _CURRENCY_REGEX.finditer(text):
        raw_val = m.group(1) or m.group(2)
        val = _parse_num(raw_val)
        if val is not None:
            claims.append({
                "type": "currency",
                "raw": m.group(0),
                "value": val,
                "span": m.span(),
            })
            seen_spans.add(m.span())

    # 3. Valuation multiples (e.g. 15.2x, P/E: 24.5)
    for m in _MULTIPLE_REGEX.finditer(text):
        raw_val = m.group(1) or m.group(2)
        val = _parse_num(raw_val)
        if val is not None:
            claims.append({
                "type": "multiple",
                "raw": m.group(0),
                "value": val,
                "span": m.span(),
            })
            seen_spans.add(m.span())

    # 4. Floating point numbers not already covered
    for m in _GENERAL_NUM_REGEX.finditer(text):
        span = m.span()
        # Avoid overlapping with already extracted entities
        if any(not (span[1] <= s[0] or span[0] >= s[1]) for s in seen_spans):
            continue
        val = _parse_num(m.group(1))
        if val is not None and abs(val) > 0.0001:
            claims.append({
                "type": "number",
                "raw": m.group(0),
                "value": val,
                "span": span,
            })

    return claims


def _extract_ground_truth_numbers(context_obj: Any) -> List[float]:
    """Recursively collect all numeric facts from a dictionary, candidate list, or float sequence."""
    collected: List[float] = []

    def _walk(obj: Any):
        if isinstance(obj, (int, float)):
            f = float(obj)
            if math.isfinite(f):
                collected.append(f)
                # Also collect percentage variants (e.g. 0.05 -> 5.0)
                if -1.0 <= f <= 1.0 and abs(f) > 1e-5:
                    collected.append(round(f * 100.0, 2))
                elif 1.0 < abs(f) <= 100.0:
                    collected.append(round(f / 100.0, 4))
        elif isinstance(obj, dict):
            for v in obj.values():
                _walk(v)
        elif isinstance(obj, (list, tuple, set)):
            for item in obj:
                _walk(item)

    _walk(context_obj)
    return collected


def verify_grounding(
    text: str,
    ground_truth: Any,
    rel_tolerance: float = 0.05,
    abs_tolerance: float = 0.35,
) -> Dict[str, Any]:
    """Verify narrative text claims against ground-truth facts.

    rel_tolerance: Max relative discrepancy (default 5%).
    abs_tolerance: Max absolute discrepancy for small numbers (default 0.35).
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

    known_numbers = _extract_ground_truth_numbers(ground_truth)
    if not known_numbers:
        # If no ground truth facts available at all, mark as neutral unverified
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
        # Find closest match in known facts
        best_diff = min(abs(target - k) for k in known_numbers)
        rel_diff = best_diff / max(abs(target), 1e-4)

        if best_diff <= abs_tolerance or rel_diff <= rel_tolerance:
            c["verified"] = True
            verified_count += 1
        else:
            c["verified"] = False
            unverified_claims.append(c)

    score = round(verified_count / len(claims), 2)
    # Grounded if at least 75% of numeric claims are verified against lake facts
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
