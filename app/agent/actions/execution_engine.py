# app/services/agents/actions/execution_engine.py
from __future__ import annotations
from typing import Dict, Any

from app.agent.actions.base_object import OBJECT_REGISTRY
from app.agent.actions.base_verb import VERB_REGISTRY
from app.utils.logging.logger import get_logger
from app.agent.actions.base_action import ACTION_REGISTRY, get_action_key

logger = get_logger(__name__)

class ExecutionEngine:
    def run_step(self, state, plan: Dict[str, Any]) -> Dict[str, Any]:
        """
        Unified execution model:
        - If plan has "sequence": execute each action in order and return last payload.
        - If plan has "action": execute that single action.
        - Else fallback to legacy {verb, object, args}.
        """
        if "sequence" in plan:
            last_payload: Dict[str, Any] = {}
            for step in plan.get("sequence", []) or []:
                last_payload = self._execute_single(state, step)
            return last_payload

        # Normalize to a single-step dict
        step = plan
        if "action" in plan:
            step = {"action": plan["action"], "args": plan.get("args", {})}
        return self._execute_single(state, step)

    def _execute_single(self, state, step: Dict[str, Any]) -> Dict[str, Any]:
        # Determine verb/object and args
        if "action" in step and isinstance(step.get("action"), str):
            try:
                verb_name, obj_name = step["action"].split(".", 1)
            except ValueError:
                raise RuntimeError(f"Invalid action format: {step.get('action')} (expected 'verb.object')")
            args = step.get("args", {})
        else:
            verb_name = step.get("verb")
            obj_name = step.get("object")
            if not verb_name or not obj_name:
                raise RuntimeError("Missing 'action' or legacy 'verb'/'object' in step")
            args = step.get("args", {})

        action_key = get_action_key(verb_name, obj_name)

        # Preferred path: ACTION_REGISTRY
        if action_key in ACTION_REGISTRY:
            spec = ACTION_REGISTRY[action_key]
            args_model = spec.args_model()
            args = args_model.model_validate(args).model_dump()
            payload = spec.execute(state, args, tools={})
            state.append_step(action_key, args, payload)
            return payload

        # Legacy path: verb/object registries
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

        # Validate via object's schema when available
        try:
            args_model = obj.args_model()
            args = args_model.model_validate(args).model_dump()
        except Exception:
            # If object doesn't provide a model or validation fails, let verb handle it
            pass

        payload = verb.execute(obj, state, args, tools={})
        state.append_step(action_key, args, payload)
        return payload
