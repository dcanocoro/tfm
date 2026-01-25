from app.agent.core.workflow_registry import Workflow, ActionTemplate, register_workflow

concept_tutor = Workflow(
    id="financial_concept_tutor",
    description="Explains a financial concept and queries the database for real examples.",
    steps=[
        # Step 0: Academic Explanation
        ActionTemplate(
            tool_name="explain_financial_concept",
            tool_args={
                "concept": "{concept}", 
                "level": "intermediate"
            }
        ),
        # Step 1: Real-world Database Query (NL to SQL)
        # Example input for 'query_example': "Show me the top 3 companies by PE ratio"
        ActionTemplate(
            tool_name="ask_database",
            tool_args={"question": "{query_example}"}
        ),
        # Step 2: Synthesis
        ActionTemplate(
            tool_name="generate_answer",
            tool_args={
                "user_query": "Combine the definition with the data examples to provide a practical lesson.",
                "context": "Definition: {step_0}\nReal Data Examples: {step_1}"
            }
        )
    ]
)

register_workflow(concept_tutor)