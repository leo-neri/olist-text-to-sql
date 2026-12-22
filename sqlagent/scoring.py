"""Execution accuracy: does the predicted SQL return the same data as the gold SQL?

Comparing SQL text is useless (many queries are equivalent), so both queries are
run and their results compared:
- every gold column must appear in the prediction (names and order of columns
  don't matter; extra columns are allowed);
- row counts must match;
- numbers match within 0.5 % relative tolerance, and a share given as a
  percentage (8.11 instead of 0.0811) also counts;
- row order matters only when the question asks for a ranking (`ordered`);
  otherwise each column is compared as a sorted list of values. That is a
  slightly lenient check, good enough for aggregate questions like these.
"""

from __future__ import annotations

import math
from datetime import date, datetime


def _norm(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()[:10]
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return float(v)
    if hasattr(v, "__float__"):  # Decimal
        return float(v)
    return str(v).strip().lower()


def _eq(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        if math.isclose(a, b, rel_tol=0.005, abs_tol=1e-9):
            return True
        return math.isclose(a * 100, b, rel_tol=0.005)  # share vs percentage
    return a == b


def _col_matches(gold: list, pred: list, ordered: bool) -> bool:
    if len(gold) != len(pred):
        return False
    if not ordered:
        key = lambda v: (v is None, str(type(v)), v if not isinstance(v, float) else round(v, 6))
        try:
            gold, pred = sorted(gold, key=key), sorted(pred, key=key)
        except TypeError:
            gold, pred = sorted(gold, key=str), sorted(pred, key=str)
    return all(_eq(g, p) for g, p in zip(gold, pred))


def same_result(gold_rows: list, pred_rows: list, ordered: bool = False) -> bool:
    if len(gold_rows) != len(pred_rows):
        return False
    if not gold_rows:
        return True
    gold_cols = list(zip(*[[_norm(v) for v in r] for r in gold_rows]))
    pred_cols = list(zip(*[[_norm(v) for v in r] for r in pred_rows]))
    used = set()
    for g in gold_cols:
        match = next((i for i, p in enumerate(pred_cols)
                      if i not in used and _col_matches(list(g), list(p), ordered)), None)
        if match is None:
            return False
        used.add(match)
    return True
