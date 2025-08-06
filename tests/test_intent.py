import pytest
from unittest.mock import MagicMock
from app.services.agents.intent.simplified_intent import IntentDetector, IntentResult
from app.services.agents.agent_state import AgentState


class MockLLMClient:
    def __init__(self, responses):
        self.responses = responses
        self.call_count = 0

    def chat(self, messages, response_format="json"):
        if self.call_count < len(self.responses):
            resp = self.responses[self.call_count]
        else:
            raise Exception("LLM failed all attempts")
        self.call_count += 1
        return {"message": MagicMock(content=resp)}


def test_detect_intent_success():
    llm_response = '{"primary_intent": "compare_stocks", "slots": {"tickers": ["AAPL", "MSFT"]}, "confidence": 0.9}'
    detector = IntentDetector(llm=MockLLMClient([llm_response]))
    state = AgentState()
    result = detector.detect("Compara Apple y Microsoft", state)

    assert isinstance(result, IntentResult)
    assert result.primary_intent == "compare_stocks"
    assert result.slots["tickers"] == ["AAPL", "MSFT"]
    assert result.confidence == 0.9


def test_detect_intent_fallback():
    # LLM throws twice, fallback returns default intent
    fallback_response = '{"primary_intent": "fallback_intent", "slots": {}, "confidence": 0.0}'

    class FailingClient:
        def chat(self, messages, response_format="json"):
            raise ValueError("Simulated error")

    detector = IntentDetector(llm=FailingClient())
    state = AgentState()
    result = detector.detect("texto irreconocible", state)
    assert result is None


# You can run with: pytest tests/test_intent_detection.py
