from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.epistemic.payload import OperatorOutput
from app.agent.symbolic.workbench.api import WorkbenchAPI
from app.tools.neural.context import ToolContext
from app.tools.neural.deliberative.frame import frame_question


@dataclass
class IntakeResult:
    question_uri: str
    hypothesis_uris: list[str] = field(default_factory=list)
    assumption_uris: list[str] = field(default_factory=list)
    narrative_fragment: str | None = None


class IntakeProcessor:
    def __init__(self, llm_client: Any, workbench_api: WorkbenchAPI) -> None:
        self.llm_client = llm_client
        self.workbench_api = workbench_api

    async def process(
        self,
        user_input: str,
        belief_base: BeliefBase,
        recorder=None,
    ) -> IntakeResult:
        payload = OperatorOutput.model_validate_json(
            frame_question(
                user_input,
                ctx=ToolContext(
                    belief_base=belief_base,
                    llm_client=self.llm_client,
                ),
            )
        )

        created: dict[str, str] = {}
        for effect in payload.epistemic.effects:
            if effect.action == "create":
                uri = self.workbench_api.create_concept(effect.concept_type, effect.local_id, effect.attributes)
                created[effect.local_id] = uri
            elif effect.action == "link":
                self.workbench_api.link_concepts(
                    self.workbench_api.resolve_local_ref(effect.source_ref, created),
                    effect.predicate,
                    self.workbench_api.resolve_local_ref(effect.target_ref, created),
                )
            elif effect.action == "transition":
                self.workbench_api.transition_concept(
                    self.workbench_api.resolve_local_ref(effect.concept_ref, created),
                    effect.new_status,
                    effect.metadata,
                )

        question_uri = created.get("q_root", "")
        hypothesis_uris = [uri for key, uri in created.items() if key.startswith("h")]
        assumption_uris = [uri for key, uri in created.items() if key.startswith("a")]
        self.workbench_api.replace_active_goals([("ResolveQuestion", 1.0, {"question_uri": question_uri})])
        return IntakeResult(
            question_uri=question_uri,
            hypothesis_uris=hypothesis_uris,
            assumption_uris=assumption_uris,
            narrative_fragment=payload.narrative,
        )
