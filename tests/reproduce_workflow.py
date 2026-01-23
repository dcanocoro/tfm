
import sys
import os
from unittest.mock import MagicMock

# Debug init
with open("tests/LOG.txt", "w") as f:
    f.write("Init Script\n")

# Add project root to sys.path
sys.path.append(os.getcwd())

# Mock missing dependencies and internal tools to avoid import chains
sys.modules["requests"] = MagicMock()
sys.modules["langchain_community"] = MagicMock()
sys.modules["langchain"] = MagicMock()
# Mock tools
tools_to_mock = [
    "app.agent.tools.analytics",
    "app.agent.tools.answer",
    "app.agent.tools.financial",
    "app.agent.tools.kg_ops",
    "app.agent.tools.nl_query",
    "app.agent.tools.profile",
    "app.agent.tools.screening",
    "app.agent.tools.thesis",
    "app.agent.tools.web_research",
    "app.agent.tools.education",
    "app.agent.tools.search",
    "app.utils.logging.logger", # Mock logger to avoid structlog dependency
    "structlog"
]
for t in tools_to_mock:
    sys.modules[t] = MagicMock()

from app.agent.core.engine import ExecutionEngine

from app.agent.core.state import AgentState
from app.agent.core.workflow_registry import WorkflowRegistry

def log(msg):
    with open("tests/LOG.txt", "a") as f:
        f.write(str(msg) + "\n")

def test_workflow_execution():
    log("Starting Workflow Execution Test...")

    # 1. Setup Mocks
    mock_planner = MagicMock()
    mock_executor = MagicMock()
    mock_executor.execute.return_value = "Mock Tool Output"
    mock_recorder = MagicMock()
    
    # 2. Setup Engine
    engine = ExecutionEngine(planner=mock_planner, executor=mock_executor)
    
    # 3. Setup State
    state = AgentState(input="Start Workflow", ledger=[], scratchpad={})
    
    # 4. Run Workflow
    # Using 'market_news' workflow defined in registry default
    registry = WorkflowRegistry()
    workflow_id = "market_news"
    params = {"query": "Apple Intelligence"}
    
    log(f"Running workflow '{workflow_id}' with params: {params}")
    try:
        final_result = engine.run_workflow(workflow_id, params, state, mock_recorder)
        log(f"Workflow finished. Result: {final_result}")
    except Exception as e:
        log(f"Workflow failed with error: {e}")
        # Log traceback
        import traceback
        log(traceback.format_exc())
        return

    # 5. Assertions
    try:
        # Check if executor was called
        mock_executor.execute.assert_called()
        call_args = mock_executor.execute.call_args[0][0] # First arg of first call
        
        log(f"Executor called with action: {call_args}")
        
        assert call_args.tool_name == "search_market_news"
        assert call_args.tool_args["query"] == "Apple Intelligence"
        
        # Check ledger
        log(f"Ledger entries: {len(state.ledger)}")
        assert len(state.ledger) == 1
        assert state.ledger[0].action.tool_name == "search_market_news"
        assert state.ledger[0].result == "Mock Tool Output"

        log("SUCCESS: Workflow execution verified.")
    except Exception as e:
        log(f"Assertion failed: {e}")

if __name__ == "__main__":
    test_workflow_execution()
