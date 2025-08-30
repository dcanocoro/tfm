# app/services/agents/actions/objects_financial.py
from __future__ import annotations
from typing import Any, Dict, List, Optional, Type, Literal, Union
from datetime import date
import hashlib

from pydantic import BaseModel, Field, field_validator
from app.services.agents.actions.base_object import ObjectSpec, register_object

# --- Ajusta esto al nombre del cliente en app.services.agents.actions.data_sources ---
SOURCE_NAME = "financial_db"  # e.g., "postgres", "warehouse", etc.

# ---------- Utilidades comunes ----------

def _canonical_list(x: Optional[Union[str, List[str]]]) -> Optional[List[str]]:
    if x is None:
        return None
    if isinstance(x, str):
        return [x]
    return x

def _clamp_limit(limit: Optional[int], hard_cap: int = 10_000, default: int = 2_000) -> int:
    if limit is None:
        return min(default, hard_cap)
    return max(1, min(limit, hard_cap))

def _ensure_subset(select: Optional[List[str]], allowed: List[str]) -> List[str]:
    if not select:
        return []
    allowed_set = set(allowed)
    bad = [c for c in select if c not in allowed_set]
    if bad:
        raise ValueError(f"Invalid select columns: {bad}. Allowed: {sorted(allowed)}")
    # Quitamos duplicados preservando orden
    seen = set()
    out: List[str] = []
    for c in select:
        if c not in seen:
            out.append(c)
            seen.add(c)
    return out

def _sig(obj_name: str, payload: Dict[str, Any]) -> str:
    raw = f"{obj_name}:{payload}".encode("utf-8", errors="ignore")
    return hashlib.sha1(raw).hexdigest()[:12]

# ---------- PRICES (daily_prices) ----------

PRICES_ALLOWED = [
    "symbol", "trade_date",
    "open_price", "high_price", "low_price", "close_price",
    "volume", "created_at",
]

class PricesArgs(BaseModel):
    symbol: Union[str, List[str]] = Field(..., description="Ticker(s), e.g., 'AAPL' or ['AAPL','MSFT']")
    start: Optional[date] = Field(None, description="Inclusive start trade_date")
    end: Optional[date]   = Field(None, description="Exclusive end trade_date")
    select: Optional[List[str]] = Field(
        None, description=f"Subset of columns. Allowed: {PRICES_ALLOWED}"
    )
    order: Literal["asc", "desc"] = "asc"
    limit: Optional[int] = Field(None, ge=1, le=10_000)

    @field_validator("select")
    @classmethod
    def validate_select(cls, v):
        return _ensure_subset(v, PRICES_ALLOWED)

class PricesObject(ObjectSpec):
    def name(self) -> str:
        return "prices"

    def args_model(self) -> Type[BaseModel]:
        return PricesArgs

    def reads(self) -> List[str]:
        return []

    def writes(self) -> List[str]:
        return [f"volatile.working_memory.fetch.{self.name()}"]

    def summarize(self, state: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "object": self.name(),
            "entity": "daily_prices",
            "allowed_fields": PRICES_ALLOWED,
            "defaults": {"order": "asc", "limit": 2000, "select_default": ["trade_date","close_price","volume"]},
        }

    # --- CONTRATO requerido por FetchVerb ---
    def fetch_spec(self, state, args: Dict[str, Any]) -> Dict[str, Any]:
        parsed = PricesArgs.model_validate(args)
        symbols = _canonical_list(parsed.symbol)
        if not symbols:
            raise ValueError("symbol is required")

        # select por defecto
        select = parsed.select or ["trade_date", "close_price", "volume"]

        where: List[Dict[str, Any]] = [
            {"field": "symbol", "op": "in" if len(symbols) > 1 else "=", "value": symbols if len(symbols) > 1 else symbols[0]}
        ]
        if parsed.start:
            where.append({"field": "trade_date", "op": ">=", "value": parsed.start.isoformat()})
        if parsed.end:
            where.append({"field": "trade_date", "op": "<", "value": parsed.end.isoformat()})

        order_by = [{"field": "trade_date", "dir": parsed.order}]
        limit = _clamp_limit(parsed.limit)

        query = {
            "entity": "daily_prices",
            "select": select,
            "where": where,
            "order_by": order_by,
            "limit": limit,
        }
        return {
            "source": SOURCE_NAME,
            "query": query,
            "query_sig": _sig(self.name(), {"symbols": symbols, "start": parsed.start, "end": parsed.end, "select": select}),
            "limit": limit,
        }

# ---------- INCOME STATEMENT (income_statements) ----------

INCOME_ALLOWED = [
    "symbol", "fiscal_date_ending", "reported_currency",
    "total_revenue", "gross_profit", "operating_income",
    "ebit", "ebitda", "net_income", "created_at",
]

class IncomeStatementArgs(BaseModel):
    symbol: Union[str, List[str]] = Field(..., description="Ticker(s)")
    start_fiscal_date: Optional[date] = Field(None, description="Inclusive lower bound for fiscal_date_ending")
    end_fiscal_date: Optional[date]   = Field(None, description="Exclusive upper bound for fiscal_date_ending")
    select: Optional[List[str]] = Field(
        None, description=f"Subset of columns. Allowed: {INCOME_ALLOWED}"
    )
    order: Literal["asc", "desc"] = "desc"
    limit: Optional[int] = Field(None, ge=1, le=10_000)

    @field_validator("select")
    @classmethod
    def validate_select(cls, v):
        return _ensure_subset(v, INCOME_ALLOWED)

class IncomeStatementObject(ObjectSpec):
    def name(self) -> str:
        return "income_statement"

    def args_model(self) -> Type[BaseModel]:
        return IncomeStatementArgs

    def reads(self) -> List[str]:
        return []

    def writes(self) -> List[str]:
        return [f"volatile.working_memory.fetch.{self.name()}"]

    def summarize(self, state: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "object": self.name(),
            "entity": "income_statements",
            "allowed_fields": INCOME_ALLOWED,
            "defaults": {"order": "desc", "limit": 500, "select_default": [
                "fiscal_date_ending", "reported_currency",
                "total_revenue", "gross_profit", "operating_income", "net_income"
            ]},
        }

    def fetch_spec(self, state, args: Dict[str, Any]) -> Dict[str, Any]:
        parsed = IncomeStatementArgs.model_validate(args)
        symbols = _canonical_list(parsed.symbol)
        if not symbols:
            raise ValueError("symbol is required")

        select = parsed.select or [
            "fiscal_date_ending", "reported_currency",
            "total_revenue", "gross_profit", "operating_income", "net_income"
        ]

        where: List[Dict[str, Any]] = [
            {"field": "symbol", "op": "in" if len(symbols) > 1 else "=", "value": symbols if len(symbols) > 1 else symbols[0]}
        ]
        if parsed.start_fiscal_date:
            where.append({"field": "fiscal_date_ending", "op": ">=", "value": parsed.start_fiscal_date.isoformat()})
        if parsed.end_fiscal_date:
            where.append({"field": "fiscal_date_ending", "op": "<", "value": parsed.end_fiscal_date.isoformat()})

        order_by = [{"field": "fiscal_date_ending", "dir": parsed.order}]
        limit = _clamp_limit(parsed.limit, default=500)

        query = {
            "entity": "income_statements",
            "select": select,
            "where": where,
            "order_by": order_by,
            "limit": limit,
        }
        return {
            "source": SOURCE_NAME,
            "query": query,
            "query_sig": _sig(self.name(), {"symbols": symbols, "range": [parsed.start_fiscal_date, parsed.end_fiscal_date], "select": select}),
            "limit": limit,
        }

# ---------- BALANCE SHEET (balance_sheets) ----------

BALANCE_ALLOWED = [
    "symbol", "fiscal_date_ending", "reported_currency",
    "total_assets", "total_liabilities", "total_shareholder_equity", "created_at",
]

class BalanceSheetArgs(BaseModel):
    symbol: Union[str, List[str]] = Field(..., description="Ticker(s)")
    start_fiscal_date: Optional[date] = Field(None)
    end_fiscal_date: Optional[date]   = Field(None)
    select: Optional[List[str]] = Field(
        None, description=f"Subset of columns. Allowed: {BALANCE_ALLOWED}"
    )
    order: Literal["asc", "desc"] = "desc"
    limit: Optional[int] = Field(None, ge=1, le=10_000)

    @field_validator("select")
    @classmethod
    def validate_select(cls, v):
        return _ensure_subset(v, BALANCE_ALLOWED)

class BalanceSheetObject(ObjectSpec):
    def name(self) -> str:
        return "balance_sheet"

    def args_model(self) -> Type[BaseModel]:
        return BalanceSheetArgs

    def reads(self) -> List[str]:
        return []

    def writes(self) -> List[str]:
        return [f"volatile.working_memory.fetch.{self.name()}"]

    def summarize(self, state: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "object": self.name(),
            "entity": "balance_sheets",
            "allowed_fields": BALANCE_ALLOWED,
            "defaults": {"order": "desc", "limit": 500, "select_default": [
                "fiscal_date_ending", "reported_currency",
                "total_assets", "total_liabilities", "total_shareholder_equity"
            ]},
        }

    def fetch_spec(self, state, args: Dict[str, Any]) -> Dict[str, Any]:
        parsed = BalanceSheetArgs.model_validate(args)
        symbols = _canonical_list(parsed.symbol)
        if not symbols:
            raise ValueError("symbol is required")

        select = parsed.select or [
            "fiscal_date_ending", "reported_currency",
            "total_assets", "total_liabilities", "total_shareholder_equity"
        ]

        where: List[Dict[str, Any]] = [
            {"field": "symbol", "op": "in" if len(symbols) > 1 else "=", "value": symbols if len(symbols) > 1 else symbols[0]}
        ]
        if parsed.start_fiscal_date:
            where.append({"field": "fiscal_date_ending", "op": ">=", "value": parsed.start_fiscal_date.isoformat()})
        if parsed.end_fiscal_date:
            where.append({"field": "fiscal_date_ending", "op": "<", "value": parsed.end_fiscal_date.isoformat()})

        order_by = [{"field": "fiscal_date_ending", "dir": parsed.order}]
        limit = _clamp_limit(parsed.limit, default=500)

        query = {
            "entity": "balance_sheets",
            "select": select,
            "where": where,
            "order_by": order_by,
            "limit": limit,
        }
        return {
            "source": SOURCE_NAME,
            "query": query,
            "query_sig": _sig(self.name(), {"symbols": symbols, "range": [parsed.start_fiscal_date, parsed.end_fiscal_date], "select": select}),
            "limit": limit,
        }

# ---------- Registro en el OBJECT_REGISTRY ----------

register_object(PricesObject())
register_object(IncomeStatementObject())
register_object(BalanceSheetObject())
