from fastapi import APIRouter, Depends, status
from core.auth import get_current_user
from schemas.workflow import WorkflowRequest
from schemas.token import TokenData
from services.workflows.openai_workflow import OpenAIWorkflow

router = APIRouter()

@router.post("/workflow/openai")
def execute_openai_workflow(
    body: WorkflowRequest,
    current_user: TokenData = Depends(get_current_user)):

    service = OpenAIWorkflow()
    return service.run(body)
