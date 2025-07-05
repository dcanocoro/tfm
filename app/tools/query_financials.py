from typing import List, Dict, Any, Optional
from datetime import date
from pydantic import BaseModel, Field, validator
from sqlalchemy.orm import Session
from sqlalchemy import and_
from app.db.session import SessionLocal
from app.db.models import IncomeStatement, BalanceSheets

ALLOWED_METRICS = {
    "net_income": (IncomeStatement, IncomeStatement.net_income),
    "ebitda": (IncomeStatement, IncomeStatement.ebitda),
    "total_assets": (BalanceSheets, BalanceSheets.total_assets),
    "total_liabilities": (BalanceSheets, BalanceSheets.total_liabilities),
    "total_revenue": (IncomeStatement, IncomeStatement.total_revenue),
}

class FinancialQueryParams(BaseModel):
    symbol: str = Field(..., description="Stock ticker, e.g., AAPL")
    metric_names: List[str] = Field(..., description="List of metric names to fetch")
    year: Optional[int] = Field(None, ge=1900, le=date.today().year)

    @validator("metric_names", each_item=True)
    def metric_must_be_allowed(cls, v):
        if v not in ALLOWED_METRICS:
            raise ValueError(f"Metric {v} not supported")
        return v

# Actual DB query function ----------------------------------------------------
def query_financials(params: FinancialQueryParams) -> Dict[str, Any]:
    db: Session = SessionLocal()
    try:
        results: Dict[str, Any] = {}
        for metric in params.metric_names:
            model, column = ALLOWED_METRICS[metric]
            qry = db.query(column).filter(model.symbol == params.symbol.upper())
            if params.year:
                start = date(params.year, 1, 1)
                end = date(params.year, 12, 31)
                qry = qry.filter(and_(model.fiscal_date_ending >= start, model.fiscal_date_ending <= end))
            value = qry.order_by(model.fiscal_date_ending.desc()).limit(1).scalar()
            results[metric] = float(value) if value is not None else None
        return results
    finally:
        db.close()