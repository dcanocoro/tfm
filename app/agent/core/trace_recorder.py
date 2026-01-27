import logging
import json
from datetime import datetime
from sqlalchemy.orm import Session
from app.agent.models.trace import AgentTrace, TraceEvent

logger = logging.getLogger(__name__)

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

        # Ensure content is JSON serializable
        try:
            # Use default=str to handle datetime, uuid, or unknown objects
            safe_content = json.loads(json.dumps(content, default=str))
        except Exception as e:
            logger.warning(f"Error serializing content for event {event_type}: {e}")
            safe_content = {"error": "Serialization failed", "raw_str": str(content)[:1000]}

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
