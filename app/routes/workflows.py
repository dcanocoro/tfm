from fastapi import APIRouter, Depends, status, HTTPException
from app.utils.auth import get_current_user
from app.schemas.financial_qa import QARequest, QAResponse
from app.schemas.workflow import WorkflowRequest
from app.schemas.token import TokenData
from app.services.workflows.openai_workflow import OpenAIWorkflow
from app.services.workflows.financial_qa import run
from app.utils.logging import get_logger


router = APIRouter()
logger = get_logger(__name__)

@router.post("/workflow/openai")
def execute_openai_workflow(
    body: WorkflowRequest,
    current_user: TokenData = Depends(get_current_user)):
    logger.info("OpenAI workflow requested")
    service = OpenAIWorkflow()
    result = service.run(body)
    logger.info("OpenAI workflow completed")
    return result


@router.post("/financial-qa", response_model=QAResponse)
async def financial_qa(req: QARequest):
    logger.info("Financial QA requested", symbol=req.symbol)
    try:
        answer = await run(req.symbol, req.question, req.user_id)
        logger.info("Financial QA completed")
        return QAResponse(answer=answer)
    except Exception as exc:
        logger.error("Financial QA failed", exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))