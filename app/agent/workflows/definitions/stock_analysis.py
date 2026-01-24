from app.agent.core.workflow_registry import Workflow, ActionTemplate, register_workflow


stock_360 = Workflow(
    id="stock_360_analysis",
    description="Comprehensive analysis: Price Metrics + Financials + News.",
    steps=[
        ActionTemplate(
            tool_name="compute_price_metrics",
            tool_args={"symbol": "{symbol}", "limit": 100}
        ),
        ActionTemplate(
            tool_name="get_financial_data",
            tool_args={"entity": "income_statements", "symbol": "{symbol}", "limit": 4}
        ),
        ActionTemplate(
            tool_name="search_market_news",
            tool_args={"query": "{symbol} stock news", "max_results": 3}
        ),
        ActionTemplate(
            tool_name="generate_answer",
            tool_args={
                # Nota: asegúrate que tu prompt use los placeholders correctos como {step_0}, etc.
                # Si 'compute_price_metrics' es el paso 0, 'get_financial_data' es el paso 1, etc.
                # Puedes usar "PREV_STEP_OUTPUT" o referenciar explícitamente si tu sistema lo soporta.
                "user_query": "Write a short investment memo for {symbol} analyzing the provided context.",
                "context": "Financials: {step_1}. News: {step_2}. Metrics: {step_0}" 
            }
        )
    ]
)

# 3. Registra la instancia
register_workflow(stock_360)