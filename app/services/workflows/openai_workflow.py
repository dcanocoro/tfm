from openai import OpenAI
from app.utils.config import settings
from app.schemas.workflow import WorkflowRequest
from app.services.workflows.base import Workflow

class OpenAIWorkflow(Workflow):
    """Implementación sencilla que llama al endpoint chat completions."""

    def __init__(self) -> None:
        self.client = OpenAI(api_key=settings.OPENAI_API_KEY)

    def run(self, request: WorkflowRequest) -> dict:
        response = self.client.chat.completions.create(
            model=request.model,
            messages=[msg.model_dump() for msg in request.messages],
            temperature=request.temperature,
            max_tokens=request.max_tokens,
        )
        # Convertir a objeto JSON serializable
        return response.model_dump()
