
import sys
import os

# Add project root to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.agent.tools.nl_query import generate_sql_query, ask_database, get_schema_description
from unittest.mock import MagicMock, patch

def test_schema_extraction():
    print("Testing Schema Extraction...")
    schema = get_schema_description()
    assert "Table: balance_sheets" in schema
    assert "total_assets (decimal)" in schema
    assert "Table: company_overviews" in schema
    print("PASS: Schema content found.")

@patch("app.agent.tools.nl_query.LLMClient")
def test_sql_generation(MockLLMClient):
    print("\nTesting SQL Generation...")
    
    # Mock Response
    mock_instance = MockLLMClient.return_value
    mock_msg = MagicMock()
    mock_msg.content = "SELECT * FROM daily_prices LIMIT 5;"
    mock_instance.chat.return_value = {"message": mock_msg}
    
    schema = "Table: daily_prices..."
    sql = generate_sql_query("Show me prices", schema)
    
    assert sql == "SELECT * FROM daily_prices LIMIT 5;"
    print("PASS: valid SQL generated.")

@patch("app.agent.tools.nl_query.SessionLocal")
def test_query_execution(MockSession):
    print("\nTesting Query Execution...")
    
    # Mock DB execution
    mock_session = MockSession.return_value
    mock_result = MagicMock()
    mock_result.returns_rows = True
    
    # Mock Row
    class MockRow:
        def __init__(self, d): self.d = d
        def _asdict(self): return self.d
        
    mock_result.fetchall.return_value = [MockRow({"id": 1, "symbol": "AAPL"})]
    mock_session.execute.return_value = mock_result
    
    # Mock LLM to return SQL so we don't hit real LLM
    with patch("app.agent.tools.nl_query.generate_sql_query", return_value="SELECT * FROM test"):
        result = ask_database("Test query")
        
    assert '"symbol": "AAPL"' in result
    print("PASS: Execution result formatted.")

if __name__ == "__main__":
    try:
        test_schema_extraction()
        test_sql_generation()
        test_query_execution()
        print("\nALL TESTS PASSED.")
    except Exception as e:
        print(f"\nFAILED: {e}")
        import traceback
        traceback.print_exc()
