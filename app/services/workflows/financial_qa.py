"""Implements the LLM↔tool loop with up to 2 attempts."""
import json, asyncio
from typing import Dict, Any
from app.tools.query_financials import TOOL_SPEC
from app.tools.query_financials import FinancialQueryParams, query_financials
from app.services.workflows.openai_client import chat_completion
from app.services.workflows.base import Workflow
from app.utils.logging import get_logger

logger = get_logger(__name__)

class FinancialQAWorkflow(Workflow):
    """Implementación del workflow de preguntas y respuestas financieras."""

    def __init__(self) -> None:
        self.logger = get_logger(self.__class__.__name__)
        self.system_prompt = (
            """You are an experienced financial analyst. Before answering the user, 
            request the necessary data by calling the function `query_financials`.
            The user may refer to general terms like 'revenue' or 'earnings', 
            but you must translate those into one of the available metrics: 
            net_income, ebitda, total_assets, total_liabilities, total_revenue.
            Then explain the results in plain Spanish citing the metrics you used."""
        )

    async def run(self, symbol: str, question: str, user_id: str | None = None) -> str:
        self.logger.info(f"Starting financial_qa workflow for symbol='{symbol}', user_id='{user_id}'")
        # initial chat
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": question},
        ]
        self.logger.info(f"Initial messages: {messages}")
        for attempt in range(2):  # max two tool cycles
            self.logger.info(f"Attempt {attempt + 1}: Calling chat completion.")
            resp = await chat_completion(messages, [TOOL_SPEC])
            self.logger.info(f"Response from model: {resp}")
            msg = resp.choices[0].message
            if msg.tool_calls:
                # ---- Tool invocation path ----
                messages.append(msg)  # Append the assistant's message with tool calls
                tool_call = msg.tool_calls[0]
                function_name = tool_call.function.name
                self.logger.info(f"Model requested tool call: {function_name} with args {tool_call.function.arguments}")
                try:
                    args = json.loads(tool_call.function.arguments)
                    params = FinancialQueryParams(**args)
                    tool_result: Dict[str, Any] = query_financials(params)
                    self.logger.info(f"Tool '{function_name}' executed successfully.")
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "name": function_name,
                        "content": json.dumps(tool_result),
                    })
                    continue  # Re‑enter loop to let LLM craft final answer
                except Exception as exc:
                    self.logger.error(f"Error executing tool '{function_name}': {exc}", exc_info=True)
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "name": function_name,
                        "content": json.dumps({"error": str(exc)}),
                    })
                    continue  # allow model to handle error
            # ---- Final answer path ----
            self.logger.info("Final answer received from model.")
            return msg.content  # type: ignore
        self.logger.warning("Workflow finished after 2 attempts without a final answer.")
        return "Lo siento, no pude obtener información suficiente para responder."
