from dataclasses import dataclass
from typing import Dict, List, Any

@dataclass
class IntentSpec:
    name: str
    description: str
    slot_schema: Dict[str, Dict[str, Any]]
    priority: int
    examples: List[str]

INTENT_SPECS: Dict[str, IntentSpec] = {}

def register(spec: IntentSpec):
    INTENT_SPECS[spec.name] = spec

register(IntentSpec(
    name="compare_stocks",
    description="Comparar métricas financieras clave entre varios tickers.",
    slot_schema={
        "tickers": {"type": "list[str]", "required": True, "pattern": r"^[A-Z.\-]{1,8}$", "min_items": 2}
    },
    priority=10,
    examples=[
        "Compara AAPL y TSLA",
        "¿Cuál está mejor, MSFT o AMZN?",
        "Diferencias entre Google y Microsoft"
    ]
))

