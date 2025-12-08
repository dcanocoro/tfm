from typing import Any, Dict, List, Union
import json
import logging
from app.agent.llm_client.llm_client import LLMClient
from app.utils.db_inspector import get_schema_description
from app.db.session import SessionLocal
from sqlalchemy import text

logger = logging.getLogger(__name__)

SYSTEM_PROMPT_TEMPLATE = """You are an SQL Expert.
Goal: Translate the natural language query into a standard SQL query.

Schema:
{schema}

Instructions:
1. Output ONLY the raw SQL query. No markdown, no explanations.
2. The query must be compatible with SQLite (or standard SQL).
3. READ ONLY allowed (SELECT). DML (INSERT, UPDATE, DROP, DELETE) is FORBIDDEN.
4. If the query cannot be answered with the schema, return "SELECT 'Error: Cannot answer' as error;"

"""

def generate_sql_query(user_query: str, schema_context: str) -> str:
    """
    Neural Step: Translates NL to SQL using LLM.
    """
    client = LLMClient() # Defaults to settings
    
    system_prompt = SYSTEM_PROMPT_TEMPLATE.format(schema=schema_context)
    
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_query}
    ]
    
    try:
        response = client.chat(messages)
        content = response["message"].content.strip()
        # Cleanup if LLM wraps in markdown
        if content.startswith("```sql"):
            content = content[6:]
        if content.startswith("```"):
            content = content[3:]
        if content.endswith("```"):
            content = content[:-3]
        return content.strip()
    except Exception as e:
        logger.error(f"SQL Generation failed: {e}")
        return "SELECT 'Error: Generation failed' as error"

def clean_result(rows: List[Any], limit: int = 20) -> str:
    """
    Formats the result for the agent.
    """
    if not rows:
        return "No results found."
        
    # Convert rows to dicts if possible, or just stringify
    # SQLAlchemy rows are often KeyedTuple or Row objects
    
    data = []
    for row in rows:
        # simpler approach: convert row to dict if it supports it, else tuple
        try:
            data.append(row._asdict())
        except AttributeError:
             data.append(str(row))
    
    if len(data) > limit:
        truncated = data[:limit]
        return json.dumps(truncated, default=str, indent=2) + f"\n... (Truncated {len(data) - limit} more rows. Refine query.)"
    
    return json.dumps(data, default=str, indent=2)

def ask_database(question: str) -> str:
    """
    Translates a natural language question into SQL and executes it against the financial database.
    Use this to answer questions about Balance Sheets, Income Statements, Daily Prices, and Company Overviews.
    
    Args:
        question: The natural language question (e.g., "What is the PE ratio of Apple?").
    """
    # 1. Get Schema
    schema = get_schema_description()
    
    # 2. Neural Step: Generate SQL
    sql_query = generate_sql_query(question, schema)
    logger.info(f"Generated SQL: {sql_query}")
    
    # Safety Check (Basic) - FR-06
    upper_sql = sql_query.upper()
    forbidden = ["INSERT ", "UPDATE ", "DELETE ", "DROP ", "ALTER ", "TRUNCATE "]
    if any(cmd in upper_sql for cmd in forbidden):
        return "Error: DML operations are not allowed."
            
    # 3. Symbolic Step: Execute
    session = SessionLocal()
    try:
        result_proxy = session.execute(text(sql_query))
        # For SELECT, we can iterate
        if result_proxy.returns_rows:
            rows = result_proxy.fetchall()
            return clean_result(rows)
        else:
            return "Query executed successfully (No rows returned)."
    except Exception as e:
        logger.error(f"Query execution failed: {e}")
        # FR-10: Descriptive error
        return f"Database Error: {str(e)}"
    finally:
        session.close()
