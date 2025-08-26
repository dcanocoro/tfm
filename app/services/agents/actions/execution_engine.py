# app/services/agents/actions/execution_engine.py
from __future__ import annotations
from typing import Dict, Any

from app.services.agents.actions.base_object import OBJECT_REGISTRY
from app.services.agents.actions.base_verb import VERB_REGISTRY
from app.services.agents.actions.base_action import eval_precond  # reuse simple DSL
from app.utils.logging.logger import get_logger

logger = get_logger(__name__)

class ExecutionEngine:
    def run_step(self, state, plan: Dict[str, Any]) -> Dict[str, Any]:
        """
        plan = {
          "verb": "generate",
          "object": "answer",
          "args": {...},                 # validated by object's args_model
          "rationale": "...",            # optional
          "planner_source": "policy|llm",
          "plan_confidence": 0.0
        }
        """
        verb_name = plan["verb"]
        obj_name  = plan["object"]
        args      = plan.get("args", {})

        # 1) Resolve verb & object
        try:
            verb = VERB_REGISTRY[verb_name]
        except KeyError:
            raise RuntimeError(f"Unknown verb '{verb_name}'")
        try:
            obj = OBJECT_REGISTRY[obj_name]
        except KeyError:
            raise RuntimeError(f"Unknown object '{obj_name}'")

        if not verb.supports(obj):
            raise RuntimeError(f"Verb '{verb_name}' does not support object '{obj_name}'")

        # 2) Validate args against the object's schema
        args_model = obj.args_model()
        args = args_model.model_validate(args).model_dump()

        # 3) Cheap feasibility (preconditions from verb over object/args)
        for pre in verb.preconditions(obj, args):
            ok, msg = eval_precond(state, args, pre)
            if not ok:
                raise RuntimeError(f"Precondition failed: {msg}")
    
        # 4) Execute
        payload = verb.execute(obj, state, args, tools={})

        # 5) Record history in the current run (uses AgentState helper)
        state.append_step(f"{verb_name}.{obj_name}", args, payload)
        return payload

