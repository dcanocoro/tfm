from __future__ import annotations

from typing import List, Optional

import typer
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from observability.repositories import SessionRepository, EventRepository
from observability.deriver import EventDeriver
from observability.exporter import ExcelExporter
from app.agent.models.event import AgentEvent
from app.agent.models.session import AgentSession


app = typer.Typer(help="Agent Logs CLI: derive agent_events and export to Excel.")


def _db() -> Session:
    return SessionLocal()


@app.command("derive-events")
def derive_events(
    session_id: Optional[List[str]] = typer.Option(None, "--session-id", help="Filter by session_id (repeatable)."),
    limit: int = typer.Option(1000, "--limit", help="Max sessions to read."),
    offset: int = typer.Option(0, "--offset", help="Offset for pagination."),
):
    """
    Backfill / upsert derived events into agent_events from agent_sessions.
    """
    db = _db()
    try:
        srepo = SessionRepository(db)
        erepo = EventRepository(db)
        deriver = EventDeriver()

        sessions = srepo.get_sessions(session_ids=session_id, limit=limit, offset=offset)
        total_events = 0

        for s in sessions:
            derived = deriver.derive(s)
            total_events += erepo.upsert_events(derived)

        typer.echo(f"Processed sessions={len(sessions)} upserted_events={total_events}")
    finally:
        db.close()


@app.command("export")
def export(
    table: str = typer.Option("events", "--table", help="events | sessions | joined"),
    out: str = typer.Option("agent_export.xlsx", "--out", help="Output .xlsx path."),
    session_id: Optional[List[str]] = typer.Option(None, "--session-id", help="Filter by session_id (repeatable)."),
    limit: int = typer.Option(2000, "--limit", help="Max rows/sessions to export."),
):
    """
    Export agent_sessions / agent_events / joined view to Excel.
    """
    db = _db()
    try:
        exporter = ExcelExporter()

        if table == "sessions":
            q = db.query(AgentSession)
            if session_id:
                q = q.filter(AgentSession.session_id.in_(session_id))
            sessions = q.order_by(AgentSession.updated_at.desc()).limit(limit).all()
            exporter.export_sessions(sessions, out)
            typer.echo(f"Exported {len(sessions)} sessions to {out}")
            return

        if table == "events":
            q = db.query(AgentEvent)
            if session_id:
                q = q.filter(AgentEvent.session_id.in_(session_id))
            events = q.order_by(AgentEvent.session_id.asc(), AgentEvent.event_idx.asc()).limit(limit).all()
            exporter.export_events(events, out)
            typer.echo(f"Exported {len(events)} events to {out}")
            return

        if table == "joined":
            # Export a joined view for easy reading in Excel
            sq = db.query(AgentSession)
            if session_id:
                sq = sq.filter(AgentSession.session_id.in_(session_id))
            sessions = sq.order_by(AgentSession.updated_at.desc()).limit(limit).all()

            e_q = db.query(AgentEvent)
            if session_id:
                e_q = e_q.filter(AgentEvent.session_id.in_(session_id))
            else:
                # if not filtering, only export events from the selected sessions (avoid huge export)
                selected = [s.session_id for s in sessions]
                if selected:
                    e_q = e_q.filter(AgentEvent.session_id.in_(selected))

            events = e_q.order_by(AgentEvent.session_id.asc(), AgentEvent.event_idx.asc()).all()
            exporter.export_joined_view(sessions, events, out)
            typer.echo(f"Exported joined view: sessions={len(sessions)} events={len(events)} to {out}")
            return

        raise typer.BadParameter("Invalid --table. Use: events | sessions | joined")
    finally:
        db.close()


if __name__ == "__main__":
    app()
