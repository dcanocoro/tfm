from __future__ import annotations

from dataclasses import asdict
from typing import Any, Dict, Iterable, List, Optional, Sequence

import pandas as pd
from sqlalchemy.orm import Session

from app.agent.models.session import AgentSession
from app.agent.models.event import AgentEvent


class ExcelExporter:
    def export_sessions(self, sessions: Sequence[AgentSession], out_path: str) -> None:
        rows: List[Dict[str, Any]] = []
        for s in sessions:
            rows.append({
                "id": s.id,
                "session_id": s.session_id,
                "last_input": s.last_input,
                "last_answer": s.last_answer,
                "ledger_json": s.ledger,
                "scratchpad_json": s.scratchpad,
                "state_json": s.state,
                "created_at": s.created_at,
                "updated_at": s.updated_at,
            })
        df = pd.DataFrame(rows)
        with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
            df.to_excel(writer, sheet_name="agent_sessions", index=False)

    def export_events(self, events: Sequence[AgentEvent], out_path: str) -> None:
        rows: List[Dict[str, Any]] = []
        for e in events:
            rows.append({
                "id": e.id,
                "session_id": e.session_id,
                "event_idx": e.event_idx,
                "phase": e.phase,
                "tool_name": e.tool_name,
                "tool_args": e.tool_args,
                "result_kind": e.result_kind,
                "is_error": e.is_error,
                "error_type": e.error_type,
                "rationale": e.rationale,
                "result_text": e.result_text,
                "meta": e.meta,
                "created_at": e.created_at,
            })
        df = pd.DataFrame(rows)
        with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
            df.to_excel(writer, sheet_name="agent_events", index=False)

    def export_joined_view(
        self,
        sessions: Sequence[AgentSession],
        events: Sequence[AgentEvent],
        out_path: str,
    ) -> None:
        # Flatten sessions
        srows = []
        for s in sessions:
            srows.append({
                "session_id": s.session_id,
                "last_input": s.last_input,
                "last_answer": s.last_answer,
                "created_at": s.created_at,
                "updated_at": s.updated_at,
            })
        df_sessions = pd.DataFrame(srows)

        # Flatten events
        erows = []
        for e in events:
            erows.append({
                "session_id": e.session_id,
                "event_idx": e.event_idx,
                "phase": e.phase,
                "tool_name": e.tool_name,
                "result_kind": e.result_kind,
                "is_error": e.is_error,
                "error_type": e.error_type,
                "rationale": e.rationale,
                "result_preview": (e.result_text or "")[:200],
            })
        df_events = pd.DataFrame(erows)

        # Joined view: one row per event with session header fields
        df_joined = df_events.merge(df_sessions, on="session_id", how="left")

        with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
            df_joined.to_excel(writer, sheet_name="events_joined", index=False)
            df_sessions.to_excel(writer, sheet_name="sessions", index=False)
            df_events.to_excel(writer, sheet_name="events", index=False)
