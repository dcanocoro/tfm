from __future__ import annotations

import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse, StreamingResponse

from app.agent.common.executor import ToolExecutor
from app.agent.common.memory.retriever import SemanticRetriever
from app.agent.symbolic.symbolic_engine import SymbolicEngine
from app.llm_client.llm_client import LLMClient
from app.schemas.agent_schemas import ChatRequest
from app.tools.neural.context import ToolContext
from app.utils.logging.logger import get_logger

router = APIRouter(prefix="/agent", tags=["agent"])
logger = get_logger(__name__)

llm_client = LLMClient()
executor = ToolExecutor(ctx=ToolContext(llm_client=llm_client))
retriever = SemanticRetriever(belief_base=None, llm_client=llm_client)

_session_run_locks: dict[str, asyncio.Lock] = {}


def _get_session_lock(session_id: str) -> asyncio.Lock:
    lock = _session_run_locks.get(session_id)
    if lock is None:
        lock = asyncio.Lock()
        _session_run_locks[session_id] = lock
    return lock


@router.post("/run")
async def chat(req: ChatRequest):
    session_id = req.session_id or "default_session"
    session_lock = _get_session_lock(session_id)
    if session_lock.locked():
        return JSONResponse(
            status_code=409,
            content={
                "status": "already_running",
                "detail": f"Session '{session_id}' already has a running symbolic loop.",
            },
        )

    async def event_generator():
        async with session_lock:
            engine = SymbolicEngine(retriever, executor)
            async for event_sse in engine.astream_loop(
                user_input=req.message,
                session_id=session_id,
            ):
                yield event_sse

    logger.info("symbolic_request_received", session_id=session_id)
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
