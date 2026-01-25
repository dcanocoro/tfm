from app.agent.core.workflow_registry import Workflow, ActionTemplate, register_workflow

onboarding_flow = Workflow(
    id="investor_onboarding",
    description="Parses user bio into a structured profile and generates an initial investment thesis.",
    steps=[
        # Step 0: Extract structured JSON profile from raw text
        ActionTemplate(
            tool_name="parse_investor_profile",
            tool_args={"user_text": "{user_bio}"}
        ),
        # Step 1: Generate a thesis using the JSON from Step 0
        ActionTemplate(
            tool_name="generate_investment_thesis",
            tool_args={
                "investor_profile_json": "{step_0}", 
                "objective": "Capital appreciation with managed risk",
                "universe": "US Equities and ETFs"
            }
        ),
        # Step 2: Synthesize a welcoming response
        ActionTemplate(
            tool_name="generate_answer",
            tool_args={
                "user_query": "Welcome the client and summarize their strategy based on the thesis.",
                "context": "Profile Details: {step_0}\nGenerated Thesis: {step_1}"
            }
        )
    ]
)

register_workflow(onboarding_flow)