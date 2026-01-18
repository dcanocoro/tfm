from sqlalchemy import (
    Column, 
    Integer, 
    String, 
    Numeric, 
    Date, 
    DateTime, 
    Text, 
    BigInteger, 
    UniqueConstraint
)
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

    # SQL is 'date', matches ORM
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

    # SQL is 'date', matches ORM
    created_at = Column(Date, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("symbol", "fiscal_date_ending", name="uq_income_symbol_date"),
    )


class CashFlow(Base):
    # This was missing in your original ORM but exists in SQL
    __tablename__ = "cash_flows"

    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String, index=True, nullable=False)
    fiscal_date_ending = Column(Date, nullable=False)
    reported_currency = Column(String, nullable=False)

    operating_cashflow = Column(Numeric, nullable=True)
    capital_expenditures = Column(Numeric, nullable=True)
    free_cash_flow = Column(Numeric, nullable=True)
    cash_flow_from_financing = Column(Numeric, nullable=True)
    cash_flow_from_investment = Column(Numeric, nullable=True)
    dividends_paid = Column(Numeric, nullable=True)

    created_at = Column(Date, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("symbol", "fiscal_date_ending", name="uq_cashflow_symbol_date"),
    )


class DailyPrice(Base):
    __tablename__ = "daily_prices"

    id = Column(Integer, primary_key=True)
    symbol = Column(String, index=True, nullable=False)
    trade_date = Column(Date, nullable=False)
    
    open_price = Column(Numeric)
    high_price = Column(Numeric)
    low_price = Column(Numeric)
    close_price = Column(Numeric)
    volume = Column(Integer)
    
    # SQL is 'date', matches ORM
    created_at = Column(Date, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("symbol", "trade_date", name="uq_symbol_date_price"),
    )


class CompanyOverview(Base):
    __tablename__ = "company_overviews"

    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String, index=True, nullable=False, unique=True)
    
    # String Fields
    asset_type = Column(String, nullable=True)
    name = Column(String, nullable=True)
    description = Column(Text, nullable=True) # Changed from String to Text to match SQL
    cik = Column(String, nullable=True)
    exchange = Column(String, nullable=True)
    currency = Column(String, nullable=True)
    country = Column(String, nullable=True)
    sector = Column(String, nullable=True)
    industry = Column(String, nullable=True)
    address = Column(String, nullable=True)
    official_site = Column(String, nullable=True)
    fiscal_year_end = Column(String, nullable=True)
    latest_quarter = Column(String, nullable=True)

    # BigInt Fields (SQL: bigint)
    market_capitalization = Column(BigInteger, nullable=True) # Renamed from market_cap
    ebitda = Column(BigInteger, nullable=True)
    revenue_ttm = Column(BigInteger, nullable=True)
    gross_profit_ttm = Column(BigInteger, nullable=True)
    shares_outstanding = Column(BigInteger, nullable=True)
    shares_float = Column(BigInteger, nullable=True)

    # Numeric Fields (SQL: numeric(20,6))
    pe_ratio = Column(Numeric(20, 6), nullable=True)
    peg_ratio = Column(Numeric(20, 6), nullable=True)
    book_value = Column(Numeric(20, 6), nullable=True)
    dividend_per_share = Column(Numeric(20, 6), nullable=True)
    dividend_yield = Column(Numeric(20, 6), nullable=True)
    eps = Column(Numeric(20, 6), nullable=True)
    revenue_per_share_ttm = Column(Numeric(20, 6), nullable=True)
    profit_margin = Column(Numeric(20, 6), nullable=True)
    operating_margin_ttm = Column(Numeric(20, 6), nullable=True)
    return_on_assets_ttm = Column(Numeric(20, 6), nullable=True)
    return_on_equity_ttm = Column(Numeric(20, 6), nullable=True)
    diluted_eps_ttm = Column(Numeric(20, 6), nullable=True)
    quarterly_earnings_growth_yoy = Column(Numeric(20, 6), nullable=True)
    quarterly_revenue_growth_yoy = Column(Numeric(20, 6), nullable=True)
    analyst_target_price = Column(Numeric(20, 6), nullable=True)
    trailing_pe = Column(Numeric(20, 6), nullable=True)
    forward_pe = Column(Numeric(20, 6), nullable=True)
    price_to_sales_ratio_ttm = Column(Numeric(20, 6), nullable=True)
    price_to_book_ratio = Column(Numeric(20, 6), nullable=True)
    ev_to_revenue = Column(Numeric(20, 6), nullable=True)
    ev_to_ebitda = Column(Numeric(20, 6), nullable=True)
    beta = Column(Numeric(20, 6), nullable=True)
    
    # Note: Python attributes can start with underscores
    _52_week_high = Column(Numeric(20, 6), nullable=True)
    _52_week_low = Column(Numeric(20, 6), nullable=True)
    _50_day_moving_average = Column(Numeric(20, 6), nullable=True)
    _200_day_moving_average = Column(Numeric(20, 6), nullable=True)
    percent_insiders = Column(Numeric(20, 6), nullable=True)
    percent_institutions = Column(Numeric(20, 6), nullable=True)

    dividend_date = Column(String, nullable=True)
    ex_dividend_date = Column(String, nullable=True)

    analyst_rating_strong_buy = Column(Integer, nullable=True)
    analyst_rating_buy = Column(Integer, nullable=True)
    analyst_rating_hold = Column(Integer, nullable=True)
    analyst_rating_sell = Column(Integer, nullable=True)
    analyst_rating_strong_sell = Column(Integer, nullable=True)

    # SQL is 'timestamp without time zone', ORM must use DateTime
    created_at = Column(DateTime, default=datetime.utcnow)