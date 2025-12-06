from typing import Optional, List, Dict, Any, Union, Literal
from datetime import date
from pydantic import BaseModel, Field

# In a real app, you might want to dependency inject this client
# For now, we reuse the pattern from the old FetchVerb but make it a direct import
try:
    from app.agent.actions import data_sources
except ImportError:
    data_sources = None

SOURCE_NAME = "financial_db"

def get_financial_data(
    entity: Literal["daily_prices", "income_statements", "balance_sheets"],
    symbol: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 100
) -> List[Dict[str, Any]]:
    """
    Fetches financial data for a given entity and symbol.
    
    Args:
        entity: The type of data to fetch.
        symbol: The stock ticker (e.g., 'AAPL').
        start_date: Start date (YYYY-MM-DD), inclusive.
        end_date: End date (YYYY-MM-DD), exclusive.
        limit: Max rows to return.
        
    Returns:
        List of records.
    """
    if not data_sources:
        return [{"error": "Data sources module not found (simulation mode)"}]
        
    try:
        client = data_sources.get_client(SOURCE_NAME)
    except Exception as e:
        return [{"error": f"Client initialization failed: {str(e)}"}]

    # Build Query
    # This logic mimics the old ObjectSpec.fetch_spec
    
    date_field = "trade_date" if entity == "daily_prices" else "fiscal_date_ending"
    
    where = [{"field": "symbol", "op": "=", "value": symbol}]
    
    if start_date:
        where.append({"field": date_field, "op": ">=", "value": start_date})
    if end_date:
        where.append({"field": date_field, "op": "<", "value": end_date})

    query = {
        "entity": entity,
        "select": [], # Empty means all or default in the client
        "where": where,
        "order_by": [{"field": date_field, "dir": "desc"}],
        "limit": limit
    }
    
    try:
        result = client.query(query, timeout_s=10, limit=limit)
        return result.get("records", [])
    except Exception as e:
        return [{"error": f"Query failed: {str(e)}"}]
