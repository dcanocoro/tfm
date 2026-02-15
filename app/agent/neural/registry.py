from __future__ import annotations
from typing import List, Dict, Any, Optional
from pydantic import BaseModel
from app.agent.common.memory.state import Action
from app.utils.logging.logger import get_logger

logger = get_logger(__name__)

class ActionTemplate(BaseModel):
    tool_name: str
    tool_args: Dict[str, Any]

    def resolve(self, params: Dict[str, Any]) -> Action:
        """
        Sustituye placeholders como "{symbol}" por valores reales.
        Supports fetching data from previous steps if they are in params.
        """
        resolved_args = {}
        for k, v in self.tool_args.items():
            if isinstance(v, str) and "{" in v and "}" in v:
                try:
                    # Inyección segura de variables
                    resolved_args[k] = v.format(**params)
                except KeyError:
                    # If specific key is missing, keep original template or raise error?
                    # For now keep original to avoid breaking partials, but ideally valid.
                     resolved_args[k] = v
            elif v == "PREV_STEP_OUTPUT":
                # Special keyword for piping
                resolved_args[k] = params.get("last_result")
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

    @classmethod
    def validate_params(cls, workflow_id: str, params: Dict[str, Any]) -> List[str]:
        """
        Validates that all required placeholders in the workflow steps are present in params.
        Returns a list of missing parameter names.
        """
        workflow = cls.get_workflow(workflow_id)
        if not workflow:
            return ["Workflow not found"]
            
        missing = set()
        for step in workflow.steps:
            for v in step.tool_args.values():
                if isinstance(v, str):
                    # Find all {var_name} patterns
                    import re
                    matches = re.findall(r'\{([^}]+)\}', v)
                    for match in matches:
                        if match not in params:
                            missing.add(match)
        
        return list(missing)

# Decorador para usar en los archivos individuales
def register_workflow(workflow: Workflow):
    WorkflowRegistry.register(workflow)
    return workflow
