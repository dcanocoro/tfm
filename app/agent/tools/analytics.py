from __future__ import annotations
from typing import Any, Dict, Optional, List
from math import sqrt
from statistics import pstdev

from app.agent.tools.financial import get_financial_data

def _max_drawdown(prices: List[float]) -> float:
    peak = -1e18
    max_dd = 0.0
    for p in prices:
        peak = max(peak, p)
        if peak > 0:
            dd = (p / peak) - 1.0
            max_dd = min(max_dd, dd)
    return float(max_dd)

def compute_price_metrics(
    symbol: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 260,
) -> Dict[str, Any]:
    """
    Computes simple quant metrics from daily_prices:
    - total_return
    - annualized_volatility (approx)
    - max_drawdown
    - last_close
    """
    rows = get_financial_data(
        entity="daily_prices",
        symbol=symbol,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )

    if not rows or isinstance(rows, dict) or (rows and isinstance(rows[0], dict) and rows[0].get("error")):
        return {"error": "No price data available", "raw": rows}

    # Expecting records sorted desc by date (your get_financial_data does desc).
    # Convert to ascending for return computations.
    rows_sorted = list(reversed(rows))
    closes = []
    for r in rows_sorted:
        c = r.get("close_price") or r.get("close") or r.get("closePrice")
        if c is None:
            continue
        closes.append(float(c))

    if len(closes) < 3:
        return {"error": "Insufficient close prices", "n": len(closes)}

    total_return = (closes[-1] / closes[0]) - 1.0
    daily_rets = [(closes[i] / closes[i-1]) - 1.0 for i in range(1, len(closes))]
    vol = pstdev(daily_rets) * sqrt(252)  # rough annualization
    mdd = _max_drawdown(closes)

    return {
        "symbol": symbol,
        "n": len(closes),
        "start_close": closes[0],
        "last_close": closes[-1],
        "total_return": total_return,
        "annualized_volatility": vol,
        "max_drawdown": mdd,
    }
