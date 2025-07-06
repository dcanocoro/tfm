"""Implements the LLM↔tool loop with up to 2 attempts."""
import json, asyncio
from typing import Dict, Any
from app.tools.query_financials import FinancialQueryParams, query_financials
from app.services.workflows.openai_client import chat_completion

# Tool schema for OpenAI -------------------------------------------------------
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
    # initial chat
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]

    for attempt in range(2):  # max two tool cycles
        resp = await chat_completion(messages, [TOOL_SPEC])
        msg = resp.choices[0].message

        if msg.tool_calls:
            # ---- Tool invocation path ----
            call = msg.tool_calls[0]
            args = json.loads(call["arguments"])  # type: ignore
            try:
                params = FinancialQueryParams(**args)
                tool_result: Dict[str, Any] = query_financials(params)
                messages.append(msg)  # model request
                messages.append({
                    "role": "tool",
                    "name": "query_financials",
                    "content": json.dumps(tool_result),
                })
                continue  # Re‑enter loop to let LLM craft final answer
            except Exception as exc:
                messages.append({
                    "role": "tool",
                    "name": "query_financials",
                    "content": json.dumps({"error": str(exc)}),
                })
                continue  # allow model to handle error
        # ---- Final answer path ----
        return msg.content  # type: ignore

    return "Lo siento, no pude obtener información suficiente para responder."