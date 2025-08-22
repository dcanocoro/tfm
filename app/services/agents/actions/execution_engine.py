from __future__ import annotations
from typing import Dict, Any

from app.services.agents.actions.base_action import ACTION_REGISTRY, Action

class ExecutionEngine:
    def run_step(self, state, action: Action) -> Dict[str, Any]:
        # 1. Lookup action spec
        spec = ACTION_REGISTRY.get(action.name)

        # 2. Validate args
        args = spec.validate_args(action.args).model_dump()

        # 3. Check preconditions
        spec.check_preconditions(state, args)

        # 4. Call action
        payload = {"state": state, "args": args, "tools": {}}
        result = spec.executor(payload)

        # 5. Record history
        state["history_steps"].append({
            "name": action.name,
            "args": args,
            "result": result,
        })

        return result
