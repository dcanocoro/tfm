from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence

from sqlalchemy.orm import Session
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert  # if Postgres

from app.agent.models.session import AgentSession
from app.agent.models.event import AgentEvent
from observability.schemas import DerivedEvent


class SessionRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_sessions(
        self,
        session_ids: Optional[Sequence[str]] = None,
        limit: int = 1000,
        offset: int = 0,
    ) -> List[AgentSession]:
        q = self.db.query(AgentSession)
        if session_ids:
            q = q.filter(AgentSession.session_id.in_(list(session_ids)))
        return (
            q.order_by(AgentSession.updated_at.desc())
             .offset(offset)
             .limit(limit)
             .all()
        )


class EventRepository:
    def __init__(self, db: Session):
        self.db = db

    def upsert_events(self, events: Iterable[DerivedEvent]) -> int:
        """
        Upsert by (session_id, event_idx).
        For Postgres, we can do ON CONFLICT.
        For other DBs, fallback to merge().
        """
        events_list = list(events)
        if not events_list:
            return 0

        # Detect Postgres by dialect name (simple heuristic)
        dialect = self.db.bind.dialect.name if self.db.bind else ""

        if dialect == "postgresql":
            rows: List[Dict[str, Any]] = []
            for e in events_list:
                rows.append({
                    "session_id": e.session_id,
                    "event_idx": e.event_idx,
                    "phase": e.phase,
                    "tool_name": e.tool_name,
                    "tool_args": e.tool_args,
                    "result_text": e.result_text,
                    "result_kind": e.result_kind,
                    "is_error": e.is_error,
                    "error_type": e.error_type,
                    "rationale": e.rationale,
                    "meta": e.meta,
                })

            stmt = pg_insert(AgentEvent).values(rows)
            stmt = stmt.on_conflict_do_update(
                index_elements=["session_id", "event_idx"],
                set_={
                    "phase": stmt.excluded.phase,
                    "tool_name": stmt.excluded.tool_name,
                    "tool_args": stmt.excluded.tool_args,
                    "result_text": stmt.excluded.result_text,
                    "result_kind": stmt.excluded.result_kind,
                    "is_error": stmt.excluded.is_error,
                    "error_type": stmt.excluded.error_type,
                    "rationale": stmt.excluded.rationale,
                    "meta": stmt.excluded.meta,
                },
            )
            self.db.execute(stmt)
            self.db.commit()
            return len(events_list)

        # Generic fallback: merge one by one (works on SQLite/MySQL/etc.)
        for e in events_list:
            row = (
                self.db.query(AgentEvent)
                .filter(
                    AgentEvent.session_id == e.session_id,
                    AgentEvent.event_idx == e.event_idx,
                )
                .first()
            )
            if not row:
                row = AgentEvent(session_id=e.session_id, event_idx=e.event_idx)

            row.phase = e.phase
            row.tool_name = e.tool_name
            row.tool_args = e.tool_args
            row.result_text = e.result_text
            row.result_kind = e.result_kind
            row.is_error = e.is_error
            row.error_type = e.error_type
            row.rationale = e.rationale
            row.meta = e.meta

            self.db.add(row)

        self.db.commit()
        return len(events_list)
