# app/services/agents/plan/policy_gate.py
from __future__ import annotations
from typing import Dict, Any, List, Optional, Tuple

from app.services.agents.agent_state import AgentState
from app.services.agents.actions.base_verb import VERB_REGISTRY
from app.services.agents.actions.base_object import OBJECT_REGISTRY

TERMINAL_PAIR: Tuple[str, str] = ("generate", "answer")
FALLBACK_INTENTS = {"fallback_intent", None, ""}

class PolicyGate:
    """Pure policy: builds candidate (verb, object) pairs from state + config."""
    def __init__(
        self,
        *,
        intent_scopes: Optional[Dict[str, List[str]]] = None,  # patterns over "verb.object"
        allow_pairs: Optional[List[str]] = None,                # same patterning
        deny_pairs: Optional[List[str]] = None,
        force_terminal_on_last_step: bool = True,
        max_steps_total: int = 1,
    ):
        self.intent_scopes = intent_scopes or {}
        self.allow_pairs = allow_pairs or []
        self.deny_pairs = deny_pairs or []
        self.force_terminal_on_last_step = force_terminal_on_last_step
        self.max_steps_total = max_steps_total

    def quick_decision(self, state: AgentState) -> Optional[Tuple[str, str]]:

        # 1. Read intent from state
        intent = state.get("derived", {}).get("intent", {}).get("name")

        # 2. Read number of runs from ledger and compute steps left
        runs = state.get("ledger", {}).get("runs", [])
        steps_taken = len(runs[-1].get("steps", [])) if runs else 0
        steps_left = max(self.max_steps_total - steps_taken, 0)

        # 3. Decide if we must terminate right now
        if intent in FALLBACK_INTENTS:
            return TERMINAL_PAIR
        if self.force_terminal_on_last_step and steps_left <= 1:
            return TERMINAL_PAIR
        return None

    def candidates(self, state: AgentState) -> List[Tuple[str, str]]:
        
        # 1) cross all supported verb-object pairs
        pairs: List[Tuple[str, str]] = []
        for vname, verb in VERB_REGISTRY.items():
            for oname, obj in OBJECT_REGISTRY.items():
                try:
                    if verb.supports(obj):
                        pairs.append((vname, oname))
                except Exception:
                    continue

        def _match_any(names: List[str], patterns: List[str]) -> List[str]:
            import fnmatch
            return [n for n in names if any(fnmatch.fnmatch(n, p) for p in patterns)]

        pretty = [f"{v}.{o}" for v, o in pairs]

        # 2) intent scoping — read intent correctly
        intent = state.get("derived", {}).get("intent", {}).get("name")
        if intent and intent in self.intent_scopes:
            pretty = _match_any(pretty, self.intent_scopes[intent])

        # 3) allow / deny
        if self.allow_pairs:
            pretty = _match_any(pretty, self.allow_pairs)
        if self.deny_pairs:
            denied = set(_match_any([f"{v}.{o}" for v, o in pairs], self.deny_pairs))
            pretty = [p for p in pretty if p not in denied]

        # 4) append terminal guarantee
        if "generate.answer" not in pretty:
            pretty.append("generate.answer")

        # 5) de-dup while preserving order
        seen, filtered = set(), []
        for p in pretty:
            if p not in seen:
                seen.add(p)
                filtered.append(p)

        # 6) back to tuples
        out: List[Tuple[str, str]] = []
        for p in filtered:
            v, o = p.split(".", 1)
            out.append((v, o))
        return out
