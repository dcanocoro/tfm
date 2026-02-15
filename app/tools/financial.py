from typing import Optional, List, Dict, Any, Literal
from sqlalchemy import text
from app.db.session import SessionLocal

def get_financial_data(
    entity: Literal["daily_prices", "income_statements", "balance_sheets"],
    symbol: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 100
) -> List[Dict[str, Any]]:
    """
    Fetches financial data for a given entity and symbol using the database.
    
    Args:
        entity: The type of data to fetch (maps to table name).
        symbol: The stock ticker (e.g., 'AAPL').
        start_date: Start date (YYYY-MM-DD), inclusive.
        end_date: End date (YYYY-MM-DD), exclusive.
        limit: Max rows to return.
        
    Returns:
        List of records as dictionaries.
    """
    # Determine date column based on entity
    date_field = "trade_date" if entity == "daily_prices" else "fiscal_date_ending"
    
    # Build SQL Query
    # We use bind parameters for security
    query_str = f"SELECT * FROM {entity} WHERE symbol = :symbol"
    params = {"symbol": symbol}
    
    if start_date:
        query_str += f" AND {date_field} >= :start_date"
        params["start_date"] = start_date
    if end_date:
        query_str += f" AND {date_field} < :end_date"
        params["end_date"] = end_date
        
    query_str += f" ORDER BY {date_field} DESC LIMIT :limit"
    params["limit"] = limit
    
    try:
        with SessionLocal() as session:
            result = session.execute(text(query_str), params)
            # Convert rows to list of dicts using mappings() (SQLAlchemy 1.4+)
            return [dict(row) for row in result.mappings()]
    except Exception as e:
        return [{"error": f"Database query failed: {str(e)}"}]
