from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.agent.symbolic.knowledge_model import ArtifactSpec, GoalSpec


@dataclass
class PlanningState:
    workbench_snapshot: Optional[Dict[str, Any]]
    execution_history: List[str]
    root_goal: Optional[Dict[str, Any]]
    root_goal_spec: Optional[GoalSpec]
    artifact_spec: Optional[ArtifactSpec]
    artifact_state: Optional[Dict[str, Any]]
    control_facts: Dict[str, Any] = field(default_factory=dict)
    params: Dict[str, Any] = field(default_factory=dict)
    intent_type: Optional[str] = None
    has_draft_answer: bool = False
    has_final_answer: bool = False


@dataclass
class TargetGoal:
    goal_id: str
    spec: GoalSpec
    params: Dict[str, Any]
    root_goal_uri: Optional[str] = None
    root_goal_id: Optional[str] = None
    is_root: bool = False
