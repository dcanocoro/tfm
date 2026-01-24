from __future__ import annotations
from typing import List, Dict, Any, Optional
from pydantic import BaseModel
from app.agent.core.state import Action
from app.utils.logging.logger import get_logger

logger = get_logger(__name__)

class ActionTemplate(BaseModel):
    tool_name: str
    tool_args: Dict[str, Any]

    def resolve(self, params: Dict[str, Any]) -> Action:
        """
        Sustituye placeholders como "{symbol}" por valores reales.
        """
        resolved_args = {}
        for k, v in self.tool_args.items():
            if isinstance(v, str) and "{" in v and "}" in v:
                try:
                    # Inyección segura de variables
                    resolved_args[k] = v.format(**params)
                except KeyError:
                    resolved_args[k] = v
            else:
                resolved_args[k] = v
        
        return Action(tool_name=self.tool_name, tool_args=resolved_args)


class Workflow(BaseModel):
    id: str
    description: str
    steps: List[ActionTemplate]


class WorkflowRegistry:
    _instance = None
    _workflows: Dict[str, Workflow] = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(WorkflowRegistry, cls).__new__(cls)
        return cls._instance

    @classmethod
    def register(cls, workflow: Workflow):
        """Registra un workflow en el diccionario central."""
        if workflow.id in cls._workflows:
            logger.warning(f"Overwriting existing workflow: {workflow.id}")
        cls._workflows[workflow.id] = workflow
        logger.info(f"Workflow registered: {workflow.id}")

    @classmethod
    def get_workflow(cls, workflow_id: str) -> Optional[Workflow]:
        return cls._workflows.get(workflow_id)

    @classmethod
    def list_workflows(cls) -> Dict[str, Workflow]:
        return cls._workflows

# Decorador para usar en los archivos individuales
def register_workflow(workflow: Workflow):
    WorkflowRegistry.register(workflow)
    return workflow