from app.agent.symbolic.knowledge_model.schema import GoalSpec

GOAL_SPECS = {
    "ResolveQuestion": GoalSpec(
        id="ResolveQuestion",
        description="Resolve the user question through epistemic deliberation.",
        artifact_id="WebGroundedAnswer",
        condition=None,
        metadata={"intent_types": ["ResolveQuestion"]},
    ),
    "AnswerUser": GoalSpec(
        id="AnswerUser",
        description="Respond to the user using a minimal web search + final response.",
        artifact_id="WebGroundedAnswer",
        condition=None,
        metadata={"intent_types": ["AnswerUser"]},
    )
}
