from __future__ import annotations
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session
from app.db.session import SessionLocal
from app.db.models import CompanyOverview

def screen_companies(
    sector: Optional[str] = None,
    min_market_cap: Optional[float] = None,
    max_pe: Optional[float] = None,
    limit: int = 25,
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
            # FIX: Updated to use the correct ORM attribute 'market_capitalization'
            q = q.filter(CompanyOverview.market_capitalization >= min_market_cap)
            
        if max_pe is not None:
            q = q.filter(CompanyOverview.pe_ratio <= max_pe)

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
