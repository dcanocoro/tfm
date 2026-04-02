from app.agent.symbolic.knowledge_model.schema import GoalSpec

GOAL_SPECS = {
    "ResolveQuestion": GoalSpec(
        id="ResolveQuestion",
        description="Resolve the user question through epistemic deliberation.",
        condition=None,
        metadata={"intent_types": ["ResolveQuestion"]},
    ),
}
