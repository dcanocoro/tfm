from __future__ import annotations
from datetime import datetime
import uuid
from sqlalchemy import Column, String, DateTime, JSON, ForeignKey, Text
from sqlalchemy.orm import relationship
from app.db.base import Base

class AgentTrace(Base):
    """
    Representa una ejecución completa (un POST al endpoint /run).
    """
    __tablename__ = "agent_traces"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(String, index=True, nullable=False) # FK lógico a AgentSession
    start_time = Column(DateTime, default=datetime.utcnow)
    end_time = Column(DateTime, nullable=True)
    status = Column(String, default="running") # running, success, error
    
    # Relación con eventos
    events = relationship("TraceEvent", back_populates="trace", cascade="all, delete-orphan")

class TraceEvent(Base):
    """
    Nivel 1: Eventos crudos secuenciales.
    """
    __tablename__ = "trace_events"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    trace_id = Column(String, ForeignKey("agent_traces.id"), nullable=False)
    
    timestamp = Column(DateTime, default=datetime.utcnow)
    event_type = Column(String, nullable=False) # e.g., "llm_start", "llm_end", "tool_input", "tool_output"
    component = Column(String) # e.g., "Planner", "Retriever", "Executor"
    
    # Payload flexible: guarda prompts completos, JSONs, errores stacktrace
    content = Column(JSON, nullable=True) 
    
    trace = relationship("AgentTrace", back_populates="events")
