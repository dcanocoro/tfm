from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.knowledge_model import ArtifactSpec


class ArtifactPresenter:
    """Renders the final answer from ArtifactSpec.result_query."""

    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base

    def render(self, artifact_spec: Optional[ArtifactSpec]) -> str:
        if artifact_spec is None:
            return "No active artifact is configured."

        rows = self.belief_base.select(artifact_spec.result_query, target="world")
        if not rows:
            rows = self.belief_base.select(artifact_spec.result_query, preferred_target="union")
        if not rows:
            return "Artifact is complete, but no presentable result was found."

        return self._rows_to_text(rows)

    def _rows_to_text(self, rows: List[Dict[str, Any]]) -> str:
        preferred_keys = ("content", "answer", "text", "result", "value", "thesis")
        for key in preferred_keys:
            values = [str(row.get(key)).strip() for row in rows if row.get(key)]
            if values:
                return "\n\n".join(values)
        if len(rows) == 1:
            return json.dumps(rows[0], ensure_ascii=True)
        return "\n".join(json.dumps(row, ensure_ascii=True) for row in rows)
