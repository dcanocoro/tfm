from openai import OpenAI
from app.utils.config import settings
from app.schemas.workflow import WorkflowRequest
from app.services.workflows.base import Workflow
from app.utils.logging import get_logger

class OpenAIWorkflow(Workflow):
    """Implementación sencilla que llama al endpoint chat completions."""

    def __init__(self) -> None:
        self.client = OpenAI(api_key=settings.OPENAI_API_KEY)
        self.logger = get_logger(self.__class__.__name__)

    def run(self, request: WorkflowRequest) -> dict:
        self.logger.info("Calling OpenAI API")
        response = self.client.chat.completions.create(
            model=request.model,
            messages=[msg.model_dump() for msg in request.messages],
            temperature=request.temperature,
            max_tokens=request.max_tokens,
        )
        self.logger.info("OpenAI API call completed")
        # Convertir a objeto JSON serializable
        return response.model_dump()
