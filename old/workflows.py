from fastapi import APIRouter, Depends, status, HTTPException, Header
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.user_management.services.auth import get_current_user
from app.schemas.financial_qa import QARequest, QAResponse
from app.schemas.workflow import WorkflowRequest
from app.user_management.schemas.token import TokenData
from app.services.workflows.openai_workflow import OpenAIWorkflow
from app.services.workflows.financial_qa import FinancialQAWorkflow
from app.utils.logging import get_logger

router = APIRouter()
logger = get_logger(__name__)

@router.post("/workflow/openai")
def execute_openai_workflow(
    body: WorkflowRequest,
    db: Session = Depends(get_db),
    current_user: TokenData = Depends(get_current_user),
    use_memory: bool = Header(default=True, alias="X-Use-Memory"),
):
    workflow = OpenAIWorkflow()
    if use_memory:
        return workflow.run_with_memory(body, db=db, current_user=current_user)
    else:
        return workflow.run(body)

@router.post("/financial-qa", response_model=QAResponse)
async def financial_qa(req: QARequest):
    logger.info("Financial QA requested", symbol=req.symbol)
    try:
        service = FinancialQAWorkflow()
        answer = await service.run(req.symbol, req.question, req.user_id)
        logger.info("Financial QA completed")
        return QAResponse(answer=answer)
    except Exception as exc:
        logger.error("Financial QA failed", exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))