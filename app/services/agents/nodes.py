# app/services/agents/nodes.py
from __future__ import annotations
from typing import Dict, Any, List
import random
import math
from .agent_state import AgentState

# Registro de pasos y subworkflows
STEP_REGISTRY: Dict[str, Any] = {}
SUBWORKFLOWS: Dict[str, List[str]] = {
    "compare_stocks": ["fetch_financials", "normalize_metrics", "llm_explain"],
}

# Base de métricas mock
FAKE_METRICS_DB = {
    "AAPL": {"pe": 28.3, "ebitda_margin": 0.31, "roe": 0.55, "de_ratio": 1.5, "growth_rev": 0.07},
    "TSLA": {"pe": 65.1, "ebitda_margin": 0.17, "roe": 0.28, "de_ratio": 0.9, "growth_rev": 0.25},
    "AMZN": {"pe": 52.7, "ebitda_margin": 0.15, "roe": 0.21, "de_ratio": 2.2, "growth_rev": 0.12},
    "MSFT": {"pe": 35.4, "ebitda_margin": 0.42, "roe": 0.47, "de_ratio": 1.1, "growth_rev": 0.10},
    "GOOGL": {"pe": 24.9, "ebitda_margin": 0.34, "roe": 0.30, "de_ratio": 0.6, "growth_rev": 0.09},
}
KEY_METRICS = ["pe", "ebitda_margin", "roe", "de_ratio", "growth_rev"]


def step_fetch_financials(state: AgentState) -> Dict[str, Any]:
    tickers = state.get("slots", {}).get("tickers", [])
    data = {}
    for t in tickers:
        metrics = FAKE_METRICS_DB.get(t, {
            "pe": random.uniform(10, 80),
            "ebitda_margin": random.uniform(0.05, 0.5),
            "roe": random.uniform(0.05, 0.6),
            "de_ratio": random.uniform(0.1, 3.0),
            "growth_rev": random.uniform(-0.05, 0.3)
        })
        data[t] = metrics
    state["working_memory"]["raw_financials"] = data
    state['meta']['cost_tokens'] += 50
    return {"financials": data}


def zscore(values: List[float]) -> List[float]:
    if len(values) < 2:
        return [0.0 for _ in values]
    m = sum(values) / len(values)
    var = sum((v - m)**2 for v in values) / (len(values) - 1)
    sd = math.sqrt(var) if var > 0 else 1.0
    return [(v - m)/sd for v in values]


def step_normalize_metrics(state: AgentState) -> Dict[str, Any]:
    raw = state['working_memory'].get('raw_financials', {})
    if not raw:
        return {"error": "No financials"}
    normalized: Dict[str, Dict[str, float]] = {}
    invert = {"pe", "de_ratio"}  # menor es mejor => invertir
    # Aseguramos orden determinista
    tickers = list(raw.keys())
    for metric in KEY_METRICS:
        values = [raw[t][metric] for t in tickers]
        zs = zscore(values)
        for i, t in enumerate(tickers):
            score = -zs[i] if metric in invert else zs[i]
            normalized.setdefault(t, {})[metric] = score
    for t in normalized:
        metric_scores = [normalized[t][m] for m in KEY_METRICS]
        normalized[t]['aggregate_score'] = sum(metric_scores)/len(metric_scores)
    state['working_memory']['normalized'] = normalized
    state['meta']['cost_tokens'] += 30
    return {"normalized": normalized}


def step_llm_explain(state: AgentState) -> Dict[str, Any]:
    normalized = state['working_memory'].get('normalized')
    raw = state['working_memory'].get('raw_financials')
    if not normalized or not raw:
        return {"error": "No normalized metrics"}
    lines = ["Comparación sintetizada de acciones:"]
    ranked = sorted(normalized.items(), key=lambda kv: kv[1]['aggregate_score'], reverse=True)
    for rank, (t, metrics) in enumerate(ranked, 1):
        lines.append(
            f"{rank}. {t} (score={metrics['aggregate_score']:.2f}) -> "
            f"PE {raw[t]['pe']:.1f}, EBITDA% {raw[t]['ebitda_margin']*100:.1f}, "
            f"ROE {raw[t]['roe']*100:.1f}%, Deuda/Equity {raw[t]['de_ratio']:.2f}, "
            f"Crec. Rev {raw[t]['growth_rev']*100:.1f}%"
        )
    best = ranked[0][0]
    lines.append(
        f"Conclusión preliminar: {best} presenta la mejor combinación relativa de métricas en esta muestra (mock)."
    )
    explanation = "\n".join(lines)
    state['last_answer'] = explanation
    state['meta']['cost_tokens'] += 120
    return {"explanation": explanation}

# Registro
STEP_REGISTRY['fetch_financials'] = step_fetch_financials
STEP_REGISTRY['normalize_metrics'] = step_normalize_metrics
STEP_REGISTRY['llm_explain'] = step_llm_explain