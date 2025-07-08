
"""Implements the LLM↔tool loop with up to 2 attempts."""
import json, asyncio, logging
from typing import Dict, Any
from app.tools.query_financials import FinancialQueryParams, query_financials
from app.services.workflows.openai_client import chat_completion
# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)
# --- Tool schema for OpenAI ---
TOOL_SPEC = {
    "type": "function",
    "function": {
        "name": "query_financials",
        "description": "Fetch financial metrics for a company from the internal database.",
        "parameters": FinancialQueryParams.schema(),
    },
}
SYSTEM_PROMPT = (
    "You are an experienced financial analyst. Before answering the user, "
    "request the necessary data by calling the function `query_financials`. "
    "Then explain the results in plain Spanish citing the metrics you used."
)
async def run(symbol: str, question: str, user_id: str | None = None) -> str:
    logger.info(f"Starting financial_qa workflow for symbol='{symbol}', user_id='{user_id}'")
    # initial chat
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    for attempt in range(2):  # max two tool cycles
        logger.info(f"Attempt {attempt + 1}: Calling chat completion.")
        resp = await chat_completion(messages, [TOOL_SPEC])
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
