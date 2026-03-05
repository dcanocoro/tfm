from app.agent.symbolic.knowledge_model.schema import GoalSpec

GOAL_SPECS = {
    "AnswerUser": GoalSpec(
        id="AnswerUser",
        description="Respond to the user using a minimal web search + final response.",
        artifact_id="WebGroundedAnswer",
        condition=None,
        metadata={"intent_types": ["AnswerUser"]},
    )
}