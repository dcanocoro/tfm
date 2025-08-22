# app/services/agents/plan/policy_gate.py
from __future__ import annotations
from typing import Dict, Any, List, Optional
from app.services.agents.agent_state import AgentState
from app.services.agents.actions.base_action import ACTION_REGISTRY, PreconditionError

TERMINAL_ACTION = "generate.answer"
FALLBACK_INTENTS = {"fallback_intent", None, ""}

class PolicyGate:
    """Pure policy: builds the candidate action list from state + config."""
    def __init__(
        self,
        *,
        intent_scopes: Optional[Dict[str, List[str]]] = None,
        allow_actions: Optional[List[str]] = None,
        deny_actions: Optional[List[str]] = None,
        force_terminal_on_last_step: bool = True,
        max_steps_total: int = 1,
    ):
        self.intent_scopes = intent_scopes or {}
        self.allow_actions = allow_actions or []
        self.deny_actions = deny_actions or []
        self.force_terminal_on_last_step = force_terminal_on_last_step
        self.max_steps_total = max_steps_total

    def quick_decision(self, state: AgentState) -> Optional[str]:
        """Return an immediate action (e.g., terminal) or None to continue."""
        intent = state.get("intent")
        steps_taken = len(state.get("history_steps", []))
        steps_left = max(self.max_steps_total - steps_taken, 0)

        if intent in FALLBACK_INTENTS:
            return TERMINAL_ACTION
        if self.force_terminal_on_last_step and steps_left <= 1:
            return TERMINAL_ACTION
        return None

    def candidates(self, state: AgentState) -> List[str]:
        """Return filtered list of feasible actions plus terminal as safety."""
        intent = state.get("intent")
        names = ACTION_REGISTRY.list_names()

        # 1) intent scopes (optional)
        if intent and intent in self.intent_scopes:
            names = _match_any(names, self.intent_scopes[intent])

        # 2) global allow (optional)
        if self.allow_actions:
            names = _match_any(names, self.allow_actions)

        # 3) global deny (optional)
        if self.deny_actions:
            deny = set(_match_any(ACTION_REGISTRY.list_names(), self.deny_actions))
            names = [n for n in names if n not in deny]

        # 4) cheap feasibility (state-only preconditions)
        feas = []
        for n in names:
            if self._feasible_now(state, n):
                feas.append(n)

        # 5) always include terminal
        out = list(dict.fromkeys(feas + [TERMINAL_ACTION]))
        return out

    def _feasible_now(self, state: AgentState, action_name: str) -> bool:
        try:
            spec = ACTION_REGISTRY.get(action_name)
        except Exception:
            return True
        try:
            spec.check_preconditions(state, {})  # args-less feasibility
            return True
        except PreconditionError:
            return False
        except Exception:
            return True  # permissive fallback


def _match_any(names: List[str], patterns: List[str]) -> List[str]:
    import fnmatch
    out = []
    for n in names:
        if any(fnmatch.fnmatch(n, p) for p in patterns):
            out.append(n)
    # preserve order, dedupe
    seen = set()
    res = []
    for n in out:
        if n not in seen:
            seen.add(n)
            res.append(n)
    return res
