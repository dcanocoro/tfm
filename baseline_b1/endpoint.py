from __future__ import annotations

from fastapi import APIRouter

from app.schemas.agent_schemas import ChatRequest
from app.utils.logging.logger import get_logger

from .agent import BaselineB1Agent, MAX_STEPS
from .metrics import build_response_metrics

router = APIRouter(prefix="/baseline-b1", tags=["baseline-b1"])
logger = get_logger(__name__)


def _preview(value: str, max_chars: int = 300) -> str:
    return value if len(value) <= max_chars else value[: max_chars - 3] + "..."


@router.post("/run")
def run(req: ChatRequest):
    logger.info(
        "b1_endpoint_request",
        session_id=req.session_id,
        message_preview=_preview(req.message),
    )
    agent = BaselineB1Agent(max_steps=MAX_STEPS)
    result = agent.run(req.message)
    answer = str(result.get("final_answer") or "")
    termination = str(result.get("termination") or "step_limit")
    step_count = int(result.get("step_count") or 0)
    error = result.get("error")
    response = build_response_metrics(
        answer=answer,
        step_count=step_count,
        termination=termination,
        collector=agent.collector,
        error=str(error) if error else None,
    )
    logger.info(
        "b1_endpoint_response",
        session_id=req.session_id,
        termination=termination,
        step_count=step_count,
        operator_sequence=response.get("operator_sequence"),
        answer_word_count=response.get("answer_word_count"),
        error=str(error) if error else None,
    )
    return response
