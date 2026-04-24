import logging
import json
from datetime import datetime
from sqlalchemy.orm import Session
from app.agent.models.trace import AgentTrace, TraceEvent

logger = logging.getLogger(__name__)

RESEARCH_EVENT_TYPES = {
    "research_started",
    "context_initialized",
    "question_framed",
    "planner_step",
    "operator_selected",
    "operator_started",
    "operator_finished",
    "epistemic_state_changed",
    "invariant_detected",
    "answer_committed",
    "research_finished",
    "research_failed",
}

NORMALIZED_CONTENT_KEYS = (
    "session_id",
    "step",
    "phase",
    "operator_id",
    "tool_name",
    "reason",
    "summary",
    "counts",
    "timing_ms",
    "artifacts",
    "epistemic_delta",
    "invariants",
)

class TraceRecorder:
    def __init__(self, db: Session, session_id: str):
        self.db = db
        self.session_id = session_id
        self.trace = None

    def start_trace(self):
        """Inicia una nueva traza de ejecución."""
        self.trace = AgentTrace(session_id=self.session_id)
        self.db.add(self.trace)
        self.db.commit()
        self.db.refresh(self.trace)
        logger.info(f"Trace started: {self.trace.id}")
        return self.trace.id

    def log_event(self, event_type: str, component: str, content: dict):
        """Registra un evento granular."""
        if not self.trace:
            logger.warning("Intentando loguear evento sin traza activa.")
            return

        normalized = self._normalize_content(event_type, content)

        # Ensure content is JSON serializable
        try:
            # Use default=str to handle datetime, uuid, or unknown objects
            safe_content = json.loads(json.dumps(normalized, default=str))
        except Exception as e:
            logger.warning(f"Error serializing content for event {event_type}: {e}")
            safe_content = {"error": "Serialization failed", "raw_str": str(normalized)[:1000]}

        event = TraceEvent(
            trace_id=self.trace.id,
            event_type=event_type,
            component=component,
            content=safe_content,
            timestamp=datetime.utcnow()
        )
        try:
            self.db.add(event)
            # Commit removed for performance/async compatibility. 
            # Events are buffered in the session and committed at end_trace or explicit flush.
            # self.db.commit() 
        except Exception as e:
            logger.error(f"Failed to add trace event to session: {e}")
            # self.db.rollback() # Don't rollback whole transaction on single log fail?

    def _normalize_content(self, event_type: str, content: dict | None) -> dict:
        normalized = dict(content or {})
        normalized.setdefault("session_id", self.session_id)
        if event_type in RESEARCH_EVENT_TYPES:
            for key in NORMALIZED_CONTENT_KEYS:
                normalized.setdefault(key, None)
            normalized["counts"] = normalized.get("counts") or {}
            normalized["artifacts"] = normalized.get("artifacts") or {}
            normalized["epistemic_delta"] = normalized.get("epistemic_delta") or {}
            normalized["invariants"] = normalized.get("invariants") or []
        return normalized

    def end_trace(self, status="success"):
        """Cierra la traza."""
        if self.trace:
            try:
                self.trace.end_time = datetime.utcnow()
                self.trace.status = status
                self.db.add(self.trace) # Ensure it's attached
                self.db.commit()
            except Exception as e:
                logger.error(f"Failed to end trace: {e}")
                self.db.rollback()
