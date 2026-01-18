from __future__ import annotations

from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, Boolean, JSON, Text, Index
from app.db.base import Base


class AgentEvent(Base):
    __tablename__ = "agent_events"

    id = Column(Integer, primary_key=True, index=True)

    # FK-like (you can add ForeignKey if you want)
    session_id = Column(String, index=True, nullable=False)

    # Ordering within session
    event_idx = Column(Integer, nullable=False)

    # Core event fields
    phase = Column(String, nullable=False)  # e.g. "tool", "finish", "error"
    tool_name = Column(String, nullable=True)
    tool_args = Column(JSON, nullable=True)

    # Result fields
    result_text = Column(Text, nullable=True)
    result_kind = Column(String, nullable=True)   # "json" | "text" | "error_text"
    is_error = Column(Boolean, default=False, nullable=False)
    error_type = Column(String, nullable=True)    # e.g. "planner_validation"

    # Optional rationale
    rationale = Column(Text, nullable=True)

    # Minimal metadata (future: trace ids, latencies, model, tokens, etc.)
    meta = Column(JSON, default=dict, nullable=False)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        # Ensure idempotent upserts per session
        Index("ux_agent_events_session_idx", "session_id", "event_idx", unique=True),
    )
