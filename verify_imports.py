import sys
import os

# Add app to path
sys.path.append(os.getcwd())

print("Verifying imports...")

try:
    print("Importing common...")
    from app.agent.common.executor import ToolExecutor
    from app.agent.common.memory.state import AgentState
    from app.agent.common.memory.belief import BeliefBase
    
    print("Importing neural...")
    from app.agent.neural.react_engine import ExecutionEngine
    from app.agent.neural.llm_planner import LLMPlanner
    from app.agent.neural.interpreter import StateInterpreter
    from app.agent.neural.registry import WorkflowRegistry

    print("Importing symbolic...")
    from app.agent.symbolic.symbolic_engine import SymbolicEngine
    from app.agent.symbolic.symbolic_planner import SymbolicPlanner
    from app.agent.symbolic.semantic_exec import SemanticExecutor
    from app.agent.symbolic.workbench.api import WorkbenchAPI
    
    print("Importing models & repositories...")
    from app.agent.models.session import AgentSession
    from app.agent.repositories.sessions import load_state

    print("Importing endpoint...")
    from app.routes.endpoint import router

    print("SUCCESS: All imports verified.")
except Exception as e:
    print(f"FAILURE: {e}")
    # Print traceback
    import traceback
    traceback.print_exc()
    sys.exit(1)
