from fastapi import APIRouter, Depends, status, HTTPException
from utils.auth import get_current_user
from schemas.financial_qa import QARequest, QAResponse
from schemas.workflow import WorkflowRequest
from schemas.token import TokenData
from services.workflows.openai_workflow import OpenAIWorkflow
from services.workflows.financial_qa import run as run_workflow


router = APIRouter()

@router.post("/workflow/openai")
def execute_openai_workflow(
    body: WorkflowRequest,
    current_user: TokenData = Depends(get_current_user)):

    service = OpenAIWorkflow()
    return service.run(body)


@router.post("/financial-qa", response_model=QAResponse)
async def financial_qa(req: QARequest):
    try:
        answer = await run(req.symbol, req.question, req.user_id)
        return QAResponse(answer=answer)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))