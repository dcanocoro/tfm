from app.agent.core.workflow_registry import Workflow, ActionTemplate, register_workflow

tech_fund_check = Workflow(
    id="technical_fundamental_check",
    description="Cross-references price volatility metrics with Balance Sheet health.",
    steps=[
        # Step 0: Get Quantitative Metrics (Vol, Drawdown, Return)
        ActionTemplate(
            tool_name="compute_price_metrics",
            tool_args={"symbol": "{symbol}", "limit": 252} # 1 year trading
        ),
        # Step 1: Get Balance Sheet Data (Solvency check)
        ActionTemplate(
            tool_name="get_financial_data",
            tool_args={
                "entity": "balance_sheets", 
                "symbol": "{symbol}", 
                "limit": 2
            }
        ),
        # Step 2: Get Income Statement Data (Profitability check)
        ActionTemplate(
            tool_name="get_financial_data",
            tool_args={
                "entity": "income_statements", 
                "symbol": "{symbol}", 
                "limit": 2
            }
        ),
        # Step 3: Comparative Analysis
        ActionTemplate(
            tool_name="generate_answer",
            tool_args={
                "user_query": "Is the stock price performance supported by the fundamentals? Look for divergences between volatility/returns and the financial health.",
                "context": "Price Metrics: {step_0}\nBalance Sheets: {step_1}\nIncome Statements: {step_2}"
            }
        )
    ]
)

register_workflow(tech_fund_check)