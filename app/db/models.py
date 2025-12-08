from sqlalchemy import Column, Integer, String, Numeric, Date, UniqueConstraint
from datetime import datetime
from app.db.base import Base

class BalanceSheet(Base):
    __tablename__ = "balance_sheets"

    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String, index=True, nullable=False)
    fiscal_date_ending = Column(Date, nullable=False)
    reported_currency = Column(String, nullable=False)

    total_assets = Column(Numeric, nullable=True)
    total_liabilities = Column(Numeric, nullable=True)
    total_shareholder_equity = Column(Numeric, nullable=True)

    created_at = Column(Date, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("symbol", "fiscal_date_ending", name="uq_symbol_date"),
    )


class IncomeStatement(Base):
    __tablename__ = "income_statements"

    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String, index=True, nullable=False)
    fiscal_date_ending = Column(Date, nullable=False)
    reported_currency = Column(String, nullable=False)

    total_revenue = Column(Numeric, nullable=True)
    gross_profit = Column(Numeric, nullable=True)
    operating_income = Column(Numeric, nullable=True)
    ebit = Column(Numeric, nullable=True)
    ebitda = Column(Numeric, nullable=True)
    net_income = Column(Numeric, nullable=True)

    created_at = Column(Date, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("symbol", "fiscal_date_ending", name="uq_income_symbol_date"),
    )


class DailyPrice(Base):
    __tablename__ = "daily_prices"

    id            = Column(Integer, primary_key=True)
    symbol        = Column(String, index=True, nullable=False)
    trade_date    = Column(Date,   nullable=False)
    open_price    = Column(Numeric)
    high_price    = Column(Numeric)
    low_price     = Column(Numeric)
    close_price   = Column(Numeric)
    volume        = Column(Integer)
    created_at = Column(Date, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("symbol", "trade_date", name="uq_symbol_date_price"),
    )

class CompanyOverview(Base):
    __tablename__ = "company_overviews"

    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String, index=True, nullable=False, unique=True)
    sector = Column(String, nullable=True)
    pe_ratio = Column(Numeric, nullable=True)
    market_cap = Column(Numeric, nullable=True)
    description = Column(String, nullable=True)
    
    created_at = Column(Date, default=datetime.utcnow)
