from __future__ import annotations
import json
from typing import Any, Dict, Optional

from app.llm_client.llm_client import LLMClient
from app.tools.neural.context import ToolContext

_THESIS_SYSTEM = """
You are an investment copilot.
Produce a structured investment thesis with:
- Summary
- Assumptions
- Catalysts
- Risks
- What would change your mind
- Entry criteria
- Exit criteria
- Suggested analysis next steps (data to fetch, metrics to compute)

Be explicit and avoid making up financial facts.
"""

def generate_investment_thesis(
    investor_profile_json: str,
    objective: str,
    constraints: str = "",
    universe: str = "listed equities",
) -> str:
    """
    LLM tool. Builds an investment thesis aligned with investor profile and goal.
    """
    llm = LLMClient()
    msgs = [
        {"role": "system", "content": _THESIS_SYSTEM},
        {"role": "user", "content": f"Investor profile (json): {investor_profile_json}\nObjective: {objective}\nConstraints: {constraints}\nUniverse: {universe}"},
    ]
    resp = llm.chat(msgs)
    return getattr(resp["message"], "content", "") or ""

def materialize_and_generate_thesis(ctx: ToolContext) -> str:
    """
    Materializes the full context (Profile, Strategy, Universe, Metrics) from the BeliefBase
    and generates a comprehensive investment thesis.
    """
    if not ctx.belief_base:
        return "Error: No BeliefBase available in context."

    # 1. Retrieve Profile
    profile_query = """
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?risk ?horizon ?sector WHERE {
            ?s a ex:Session .
            ?s ex:latestProfileRun ?pr .
            ?pr ex:producedProfile ?p .
            OPTIONAL { ?p ex:preferredRiskLevel ?risk }
            OPTIONAL { ?p ex:timeHorizonYears ?horizon }
            OPTIONAL { ?p ex:preferredSector ?sector }
        }
    """
    profile_res = ctx.belief_base.select(profile_query)
    profile_data = {}
    for row in profile_res:
        profile_data = {
            "risk_level": str(row['risk']) if row.get('risk') else "Unknown",
            "time_horizon": str(row['horizon']) if row.get('horizon') else "Unknown",
            "preferred_sector": str(row['sector']) if row.get('sector') else "None"
        }
        break # Take the first match

    # 2. Retrieve Strategy
    strategy_query = """
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?maxPe ?minCap ?rationale WHERE {
            ?s a ex:Session .
            ?s ex:latestStrategyRun ?sr .
            ?sr ex:producedStrategy ?st .
            OPTIONAL { ?st ex:targetMaxPE ?maxPe }
            OPTIONAL { ?st ex:targetMinCap ?minCap }
            OPTIONAL { ?st ex:strategyRationale ?rationale }
        }
    """
    strategy_res = ctx.belief_base.select(strategy_query)
    strategy_data = {}
    for row in strategy_res:
        strategy_data = {
            "max_pe": str(row['maxPe']) if row.get('maxPe') else "Any",
            "min_cap": str(row['minCap']) if row.get('minCap') else "Any",
            "rationale": str(row['rationale']) if row.get('rationale') else ""
        }
        break

    # 3. Retrieve Universe & Metrics
    # We want to group metrics by company
    metrics_query = """
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?ticker ?metricName ?metricValue WHERE {
            ?s a ex:Session .
            ?s ex:latestMetricsRun ?mr .
            ?mr ex:producedMetrics ?obs . # In v0 metrics are linked via producedMetrics
            ?obs a ex:MetricObservation .
            ?obs ex:metricName ?metricName .
            ?obs ex:metricValue ?metricValue .
            # We need to link observation back to company if possible, or infer from somewhere
            # In the current implementation of ComputeMetrics operator: 
            # item_concept is MetricObservation, but we don't strictly link it to Company in the *output_spec* 
            # unless we add a 'lifting' rule for the company link.
            # However, usually we can infer it if we stored the ticker in the observation or linked it.
            # Let's assume for now the MetricObservation has the 'ticker' or associated company.
            # Wait, the operator spec in ontology.py for ComputeMetrics lifting has:
            # "ticker": "ex:ticker" (if the tool output has it) on the ITEM (MetricObservation).
            ?obs ex:ticker ?ticker .
        }
    """
    metrics_res = ctx.belief_base.select(metrics_query)
    
    universe_data = {}
    for row in metrics_res:
        t = str(row['ticker'])
        if t not in universe_data:
            universe_data[t] = {}
        
        m_name = str(row['metricName'])
        m_val = str(row['metricValue'])
        universe_data[t][m_name] = m_val

    # Construct the rich context
    full_context = {
        "investor_profile": profile_data,
        "strategy_derived": strategy_data,
        "analyzed_universe": universe_data
    }

    context_json = json.dumps(full_context, indent=2)

    # Call the LLM with this rich context
    thesis_content = generate_investment_thesis(
        investor_profile_json=json.dumps(profile_data),
        objective="Generate a comprehensive investment thesis based on the analyzed universe.",
        constraints=f"Strategy Rationale: {strategy_data.get('rationale')}",
        universe=f"Analyzed Companies & Metrics:\n{json.dumps(universe_data, indent=2)}"
    )

    # [FIX] Return structured JSON to support LiftingRule for 'status'
    output = {
        "content": thesis_content,
        "status": "Finalized"
    }
    return json.dumps(output)
