from __future__ import annotations
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session
from app.db.session import SessionLocal
from app.db.models import CompanyOverview

def screen_companies(
    sector: Optional[str] = None,
    min_market_cap: Optional[Any] = None,
    max_pe: Optional[Any] = None,
    limit: int = 2,
) -> List[Dict[str, Any]]:
    """
    Deterministic screener over company_overviews.
    Works well as a 'symbolic' step before deeper analysis.
    """
    db: Session = SessionLocal()
    try:
        q = db.query(CompanyOverview)

        if sector:
            # Using ilike is generally safer for case-insensitive search in Postgres
            q = q.filter(CompanyOverview.sector.ilike(f"%{sector}%"))
            
        if min_market_cap is not None:
            # Normalize possible decimal-like strings/numbers (e.g. "50000000.0") to bigint-safe int.
            safe_market_cap = int(float(min_market_cap))
            q = q.filter(CompanyOverview.market_capitalization >= safe_market_cap)
            
        if max_pe is not None:
            q = q.filter(CompanyOverview.pe_ratio <= float(max_pe))

        # FIX: Updated sorting to use 'market_capitalization'
        q = q.order_by(CompanyOverview.market_capitalization.desc().nullslast()).limit(limit)

        out: List[Dict[str, Any]] = []
        for row in q.all():
            out.append({
                "symbol": row.symbol,
                "sector": row.sector,
                "pe_ratio": float(row.pe_ratio) if row.pe_ratio is not None else None,
                # FIX: Updated source attribute to 'market_capitalization'
                "market_cap": float(row.market_capitalization) if row.market_capitalization is not None else None,
                "description": row.description,
            })
        return out
    finally:
        db.close()
