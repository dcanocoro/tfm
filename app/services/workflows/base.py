from abc import ABC, abstractmethod
from app.schemas.workflow import WorkflowRequest

class Workflow(ABC):
    """Interfaz base para todos los workflows."""

    @abstractmethod
    def run(self, request: WorkflowRequest) -> dict:
        """Ejecuta el workflow y devuelve la respuesta."""
        raise NotImplementedError
