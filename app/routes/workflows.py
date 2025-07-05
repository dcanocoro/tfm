from fastapi import APIRouter, Depends, status
from app.core.auth import get_current_user
from app.schemas.workflow import WorkflowRequest
from app.services.workflows.openai_workflow import OpenAIWorkflow

router = APIRouter()

@router.post(
    "/workflow/openai",
    status_code=status.HTTP_200_OK,
    summary="Ejecuta un workflow de OpenAI",
)
def execute_openai_workflow(
    body: WorkflowRequest,
    _user: dict = Depends(get_current_user),
):
    service = OpenAIWorkflow()
    return service.run(body)

def 
