from app.agent.core.workflow_registry import Workflow, ActionTemplate, register_workflow

@register_workflow
class Stock360Workflow(Workflow):
    # Definimos el workflow instanciando la clase padre o devolviendo el objeto
    # Aquí usamos una instanciación directa que se registra al importar el archivo.
    pass

# O más simple, instanciamos directamente:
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
                "user_query": "Write a short investment memo for {symbol} analyzing the technicals, fundamentals, and recent news provided in the context.",
                "context": "Analyze the data collected in the previous steps." 
            }
        )
    ]
)

# Al llamar a esta función, se registra
register_workflow(stock_360)