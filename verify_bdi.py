import sys
import os

# Ensure app is in path
sys.path.append(os.getcwd())

from app.agent.core.belief import BeliefBase
from app.agent.core.engine import ExecutionEngine
from app.agent.core.state import AgentState, Action
from app.agent.core.planner import Planner, PlanStep
from app.agent.core.executor import Executor
from unittest.mock import MagicMock

def test_bdi_integration():
    print("Initializing BeliefBase...")
    belief_base = BeliefBase("memory.ttl")
    
    print("\n--- Testing Knowledge Retrieval ---")
    query = "Engine"
    snapshot = belief_base.get_context_snapshot(query)
    print(f"Query: {query}")
    print(f"Snapshot:\n{snapshot}")
    
    if "BDI Loop" not in snapshot:
        print("FAIL: Expected 'BDI Loop' in snapshot.")
        return

    print("\n--- Testing Engine Integration ---")
    # Mock Planner and Executor
    mock_planner = MagicMock()
    mock_executor = MagicMock()
    
    # First plan step: Return Finish
    mock_planner.plan.return_value = PlanStep(
        kind="finish",
        answer="I used the context.",
        rationale="Testing"
    )

    engine = ExecutionEngine(
        planner=mock_planner,
        executor=mock_executor,
        belief_base=belief_base,
        max_steps=2
    )
    
    state = AgentState(input="Tell me about the Engine.")
    
    print("Running Engine Loop...")
    result = engine.loop(state)
    
    print(f"Engine Result: {result}")
    
    # Check if context was injected into state
    if state.belief_context and "BDI Loop" in state.belief_context:
        print("SUCCESS: Context correctly injected into AgentState.")
    else:
        print(f"FAIL: Context missing. State.belief_context: {state.belief_context}")

if __name__ == "__main__":
    test_bdi_integration()
