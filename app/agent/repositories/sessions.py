from sqlalchemy.orm import Session

from app.agent.common.memory.state import AgentState
from app.agent.models.session import AgentSession


def load_state(db: Session, session_id: str) -> AgentState:
    """Fetch AgentState for a session, or create a fresh one."""
    row = db.query(AgentSession).filter(AgentSession.session_id == session_id).first()
    if not row:
        return AgentState(input="", session_id=session_id)
    return AgentState.from_dict(row.state or {"input": "", "session_id": session_id})


def save_state(db: Session, state: AgentState, final_answer: str | None = None) -> AgentSession:
    """Persist AgentState snapshot into the database."""
    payload = state.to_dict()
    row = db.query(AgentSession).filter(AgentSession.session_id == state.session_id).first()
    if not row:
        row = AgentSession(session_id=state.session_id or "default_session")

    row.last_input = state.input
    row.last_answer = final_answer
    row.ledger = payload.get("ledger", [])
    row.scratchpad = payload.get("scratchpad", {})
    row.state = payload

    db.add(row)
    db.commit()
    db.refresh(row)
    return row
