from app.agent.core.workflow_registry import Workflow, ActionTemplate, register_workflow

sector_scout = Workflow(
    id="sector_opportunity_scout",
    description="Screens for companies in a sector and analyzes relevant news trends.",
    steps=[
        # Step 0: Screen for companies (e.g., Tech companies > 10B Cap)
        ActionTemplate(
            tool_name="screen_companies",
            tool_args={
                "sector": "{sector}", 
                "min_market_cap": "{min_cap}", 
                "limit": 5
            }
        ),
        # Step 1: Get broad market news for the sector
        ActionTemplate(
            tool_name="search_market_news",
            tool_args={
                "query": "{sector} industry market trends analysis", 
                "max_results": 3
            }
        ),
        # Step 2: Analyst Summary
        ActionTemplate(
            tool_name="generate_answer",
            tool_args={
                "user_query": "Analyze the screened companies in the context of the sector news. Highlight the strongest candidate.",
                "context": "Screened Companies: {step_0}\nSector News: {step_1}"
            }
        )
    ]
)

register_workflow(sector_scout)