
"""Implements the LLM↔tool loop with up to 2 attempts."""
import json, asyncio
from typing import Dict, Any
from app.tools.query_financials import FinancialQueryParams, query_financials
from app.services.workflows.openai_client import chat_completion
from app.utils.logging import get_logger

logger = get_logger(__name__)

# --- Tool schema for OpenAI ---

TOOL_SPEC = {
    "type": "function",
    "function": {
        "name": "query_financials",
        "description": "Fetch specific financial metrics from the internal database for a given company.",
        "parameters": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "Stock ticker symbol, e.g., AAPL, MSFT"
                },
                "metric_names": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": [
                            "net_income",
                            "ebitda",
                            "total_assets",
                            "total_liabilities",
                            "total_revenue"
                        ]
                    },
                    "description": (
                        "List of financial metrics to retrieve. "
                        "Must be one or more of: net_income, ebitda, total_assets, "
                        "total_liabilities, total_revenue"
                    )
                },
                "year": {
                    "type": "integer",
                    "description": "Year for which data is requested (e.g., 2023)",
                    "minimum": 2020,
                    "maximum": 2024  # or set dynamically
                }
            },
            "required": ["symbol", "metric_names"]
        }
    }
}

SYSTEM_PROMPT = (
    """You are an experienced financial analyst. Before answering the user, 
    request the necessary data by calling the function `query_financials`.
    The user may refer to general terms like 'revenue' or 'earnings', 
    but you must translate those into one of the available metrics: 
    net_income, ebitda, total_assets, total_liabilities, total_revenue.
    Then explain the results in plain Spanish citing the metrics you used."""
)
async def run(symbol: str, question: str, user_id: str | None = None) -> str:
    logger.info(f"Starting financial_qa workflow for symbol='{symbol}', user_id='{user_id}'")
    # initial chat
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    print(f"Initial messages: {messages}")
    for attempt in range(2):  # max two tool cycles
        logger.info(f"Attempt {attempt + 1}: Calling chat completion.")
        resp = await chat_completion(messages, [TOOL_SPEC])
        print(f"Response from model: {resp}")
        msg = resp.choices[0].message
        if msg.tool_calls:
            # ---- Tool invocation path ----
            messages.append(msg)  # Append the assistant's message with tool calls
            tool_call = msg.tool_calls[0]
            function_name = tool_call.function.name
            logger.info(f"Model requested tool call: {function_name} with args {tool_call.function.arguments}")
            try:
                args = json.loads(tool_call.function.arguments)
                params = FinancialQueryParams(**args)
                tool_result: Dict[str, Any] = query_financials(params)
                logger.info(f"Tool '{function_name}' executed successfully.")
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "name": function_name,
                    "content": json.dumps(tool_result),
                })
                continue  # Re‑enter loop to let LLM craft final answer
            except Exception as exc:
                logger.error(f"Error executing tool '{function_name}': {exc}", exc_info=True)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "name": function_name,
                    "content": json.dumps({"error": str(exc)}),
                })
                continue  # allow model to handle error
        # ---- Final answer path ----
        logger.info("Final answer received from model.")
        return msg.content  # type: ignore
    logger.warning("Workflow finished after 2 attempts without a final answer.")
    return "Lo siento, no pude obtener información suficiente para responder."
