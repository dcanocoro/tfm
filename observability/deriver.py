from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from app.agent.models.session import AgentSession
from observability.schemas import DerivedEvent


class EventDeriver:
    """
    Converts AgentSession rows (ledger/state JSON) into a canonical event stream.
    This is intentionally heuristic now, but structured for future evolution.
    """

    def derive(self, session: AgentSession) -> List[DerivedEvent]:
        sid = session.session_id
        ledger = session.ledger or []
        state = session.state or {}

        events: List[DerivedEvent] = []

        # Optional "run_start" event
        events.append(DerivedEvent(
            session_id=sid,
            event_idx=0,
            phase="run_start",
            meta={
                "created_at": session.created_at.isoformat() if session.created_at else None,
                "updated_at": session.updated_at.isoformat() if session.updated_at else None,
                "last_input": session.last_input,
            }
        ))

        base_idx = 1
        for i, step in enumerate(ledger):
            # step shape: {"action": {"tool_name":..., "tool_args":...}, "result": "...", "rationale": "..."}
            action = (step or {}).get("action") or {}
            tool_name = action.get("tool_name")
            tool_args = action.get("tool_args") or {}
            result_text = (step or {}).get("result")
            rationale = (step or {}).get("rationale")

            is_error, error_type = self._classify_error(tool_name, result_text)
            result_kind = self._classify_result_kind(result_text)

            phase = "tool"
            if tool_name == "finish":
                phase = "finish"
                # A finish that contains an error text is really an error-phase finish
                if is_error:
                    phase = "error"

            events.append(DerivedEvent(
                session_id=sid,
                event_idx=base_idx + i,
                phase=phase,
                tool_name=tool_name,
                tool_args=tool_args,
                result_text=result_text,
                result_kind=result_kind,
                is_error=is_error,
                error_type=error_type,
                rationale=rationale,
                meta={}
            ))

        # Optional "run_end" event (useful if you later add durations, etc.)
        events.append(DerivedEvent(
            session_id=sid,
            event_idx=base_idx + len(ledger),
            phase="run_end",
            tool_name=None,
            meta={
                "last_answer": session.last_answer,
                "belief_context_present": bool(state.get("belief_context")),
                "conversation_history_len": len((state.get("scratchpad") or {}).get("conversation_history") or []),
                "n_steps": len(ledger),
            }
        ))

        return events

    def _classify_result_kind(self, result_text: Optional[str]) -> Optional[str]:
        if result_text is None:
            return None
        t = result_text.strip()
        if not t:
            return "text"
        # very light heuristic
        if t.startswith("{") or t.startswith("["):
            try:
                json.loads(t)
                return "json"
            except Exception:
                return "text"
        return "text"

    def _classify_error(self, tool_name: Optional[str], result_text: Optional[str]) -> Tuple[bool, Optional[str]]:
        if not result_text:
            return False, None

        txt = result_text.lower()

        # Planner parsing/validation error surfaced as a finish result in your sample
        if "error in planning" in txt or "validation error for planstep" in txt:
            return True, "planner_validation"

        if "tool_not_found" in txt or "tool '" in txt and "not found" in txt:
            return True, "tool_not_found"

        if "tool_argument_error" in txt or "error calling" in txt:
            return True, "tool_argument_error"

        if "error executing" in txt or "tool_execution_failed" in txt:
            return True, "tool_execution_failed"

        # Generic "error:" prefix
        if txt.startswith("error:") or " traceback" in txt:
            return True, "unknown_error"

        # Otherwise not error
        return False, None
