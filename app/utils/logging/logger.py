import logging
from datetime import datetime
import structlog

from .db import SessionLocal, Base, engine
from .models import LogEntry

class DBHandler(logging.Handler):
    """Logging handler that writes logs to the database."""

    def emit(self, record: logging.LogRecord) -> None:
        session = SessionLocal()
        try:
            log = LogEntry(
                level=record.levelname,
                message=record.getMessage(),
                timestamp=datetime.utcfromtimestamp(record.created),
                context=getattr(record, "context", {}),
            )
            session.add(log)
            session.commit()
        finally:
            session.close()

def init_logging(level: int = logging.INFO) -> None:
    """Initialise structured logging and database handler."""
    logging.basicConfig(level=level)
    structlog.configure(
        wrapper_class=structlog.make_filtering_bound_logger(level),
        processors=[
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ],
    )
    logging.getLogger().addHandler(DBHandler())
    Base.metadata.create_all(bind=engine)

def get_logger(name: str | None = None):
    return structlog.get_logger(name)
