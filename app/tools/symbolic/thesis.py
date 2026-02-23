from __future__ import annotations
import json
import logging
from typing import Any, Dict, List, Optional

from app.llm_client.llm_client import LLMClient
from app.tools.neural.context import ToolContext

logger = logging.getLogger(__name__)

# ============================================================================
# SYSTEM PROMPT — Rich, structured thesis generation
# ============================================================================

_THESIS_SYSTEM = """\
You are a senior investment analyst and portfolio strategist at a top-tier \
institutional research firm. Your job is to produce a **comprehensive, \
publication-quality investment thesis** that a portfolio manager could act on.

## Output structure (use markdown headers)

### 1. Executive Summary
- One-paragraph elevator pitch: what, why, and expected outcome.

### 2. Investor Profile Alignment
- Explain how this thesis maps to the investor's risk tolerance, time horizon, \
  liquidity needs, and experience level.
- Flag any tension between the thesis and the profile (e.g., "this is a \
  higher-volatility play for a moderate-risk investor — position sizing matters").

### 3. Strategic Rationale
- Reproduce the quantitative strategy parameters and explain the logic behind \
  each filter (max P/E, min market cap, sector focus).
- Discuss why these parameters are appropriate given the macro environment.

### 4. Universe Overview
For **each company** in the analyzed universe, produce a mini-dossier:
  - **Company snapshot**: ticker, sector, one-line description.
  - **Key metrics**: present every metric retrieved (P/E, returns, market cap, \
    dividend yield, etc.) in a clear table or structured list.
  - **Qualitative signals**: summarize the most relevant news items, noting \
    source credibility (score) and sentiment.
  - **Bull case / Bear case**: 2–3 bullets each, grounded in the data above.
  - **Conviction level**: High / Medium / Low, with one-sentence justification.

### 5. Cross-Company Comparison
- Comparative table of key metrics across the universe.
- Identify the strongest candidate(s) and explain why.
- Note any diversification benefits or concentration risks.

### 6. Macro & Sector Context
- Relevant macro indicators or sector trends that support or challenge the thesis.
- Reference any news items that speak to sector-wide dynamics.

### 7. Risk Assessment
- **Systematic risks**: macro, geopolitical, monetary policy.
- **Idiosyncratic risks**: per-company operational, competitive, regulatory.
- **Model risks**: what assumptions could be wrong in the screening strategy.

### 8. Catalysts & Timeline
- Near-term catalysts (0–6 months): earnings, product launches, regulatory events.
- Medium-term catalysts (6–18 months): secular trends, market structure shifts.
- Map catalysts to the investor's time horizon.

### 9. Entry & Exit Framework
- Suggested entry criteria (price levels, technical signals, fundamental triggers).
- Suggested exit criteria (stop-loss rationale, profit targets, thesis-breakers).
- Position sizing guidance aligned with risk profile.

### 10. What Would Change Our Mind
- Enumerate specific, falsifiable conditions that would invalidate the thesis.

### 11. Recommended Next Steps
- Concrete follow-up analyses: deeper due diligence areas, data to fetch, \
  models to build, expert calls to schedule.

## Rules
- **Never invent financial data.** Only use the numbers provided in the context. \
  If a metric is missing, say so and suggest fetching it.
- Be quantitative wherever possible: cite the actual numbers.
- When referencing news, attribute the source (title + URL if available).
- Write in a professional but accessible tone. Avoid jargon without explanation.
- Be thorough — this is the culmination of the entire research pipeline. \
  Length is a virtue here; aim for depth and completeness.
- Use markdown formatting (tables, bold, headers) for readability.
"""


# ============================================================================
# SPARQL Queries — Aligned with ontology.py / ontology_v0.ttl
# ============================================================================

# --- Profile & Strategy: live entirely in WORLD graph ---

_Q_PROFILE = """\
PREFIX fin: <http://fin-agent.org/ontology/>
PREFIX ex:  <http://fin-agent.org/memory/>
SELECT ?risk ?horizon ?liquidity ?experience WHERE {
    ?s a ex:Session ;
       ex:hasProfile ?p .
    ?p a fin:InvestorProfile .
    OPTIONAL { ?p fin:riskLevel       ?risk }
    OPTIONAL { ?p fin:timeHorizon     ?horizon }
    OPTIONAL { ?p fin:liquidityNeeds  ?liquidity }
    OPTIONAL { ?p fin:experienceLevel ?experience }
}
LIMIT 1
"""

_Q_SECTORS = """\
PREFIX ex: <http://fin-agent.org/memory/>
SELECT ?sector WHERE {
    ?s a ex:Session ;
       ex:hasProfile ?p .
    ?p ex:preferredSector ?sector .
}
"""

_Q_STRATEGY = """\
PREFIX fin: <http://fin-agent.org/ontology/>
PREFIX ex:  <http://fin-agent.org/memory/>
SELECT ?maxPe ?minCap ?sector ?rationale WHERE {
    ?s a ex:Session ;
       ex:hasStrategy ?st .
    ?st a fin:QuantitativeStrategy .
    OPTIONAL { ?st fin:targetMaxPE   ?maxPe }
    OPTIONAL { ?st fin:targetMinCap  ?minCap }
    OPTIONAL { ?st fin:targetSector  ?sector }
    OPTIONAL { ?st fin:rationale     ?rationale }
}
LIMIT 1
"""

# --- Companies: requires cross-graph traversal ---
# Strategy A: query via Session→Context→WS→Company (needs union)
_Q_COMPANIES_VIA_SESSION = """\
PREFIX fin:  <http://fin-agent.org/ontology/>
PREFIX ex:   <http://fin-agent.org/memory/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?company ?ticker ?sectorLabel ?description WHERE {
    ?s a ex:Session ;
       ex:hasDeliberativeContext ?ctx .
    ?ctx fin:workingSet ?ws .
    ?ws fin:includes ?company .
    ?company a fin:Company ;
             fin:ticker ?ticker .
    OPTIONAL {
        ?company fin:inSector ?sectorNode .
        ?sectorNode rdfs:label ?sectorLabel .
    }
    OPTIONAL { ?company rdfs:comment ?description }
}
"""

# Strategy B (fallback): find ALL Company entities directly (no session chain)
_Q_COMPANIES_ALL = """\
PREFIX fin:  <http://fin-agent.org/ontology/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?company ?ticker ?sectorLabel ?description WHERE {
    ?company a fin:Company ;
             fin:ticker ?ticker .
    OPTIONAL {
        ?company fin:inSector ?sectorNode .
        ?sectorNode rdfs:label ?sectorLabel .
    }
    OPTIONAL { ?company rdfs:comment ?description }
}
"""

# --- Metrics: no session chain needed, just MarketMetric→Company ---
_Q_METRICS = """\
PREFIX fin: <http://fin-agent.org/ontology/>
SELECT ?ticker ?metricName ?metricValue WHERE {
    ?obs a fin:MarketMetric ;
         fin:aboutEntity ?company ;
         fin:observedMetric ?metricName ;
         fin:metricValue   ?metricValue .
    ?company fin:ticker ?ticker .
}
"""

# Fallback: metrics without cross-ref (if aboutEntity link failed)
_Q_METRICS_FLAT = """\
PREFIX fin: <http://fin-agent.org/ontology/>
SELECT ?ticker ?metricName ?metricValue WHERE {
    ?obs a fin:MarketMetric ;
         fin:ticker        ?ticker ;
         fin:observedMetric ?metricName ;
         fin:metricValue   ?metricValue .
}
"""

# --- News: NewsItem→Company ---
_Q_NEWS = """\
PREFIX fin:  <http://fin-agent.org/ontology/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?ticker ?title ?url ?content ?score WHERE {
    ?news a fin:NewsItem ;
          fin:aboutEntity ?company .
    ?company fin:ticker ?ticker .
    OPTIONAL { ?news rdfs:label     ?title }
    OPTIONAL { ?news fin:sourceUrl  ?url }
    OPTIONAL { ?news rdfs:comment   ?content }
    OPTIONAL { ?news fin:confidence ?score }
}
ORDER BY ?ticker DESC(?score)
"""

# Fallback: news with ticker stored directly on NewsItem
_Q_NEWS_FLAT = """\
PREFIX fin:  <http://fin-agent.org/ontology/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?ticker ?title ?url ?content ?score WHERE {
    ?news a fin:NewsItem ;
          fin:ticker ?ticker .
    OPTIONAL { ?news rdfs:label     ?title }
    OPTIONAL { ?news fin:sourceUrl  ?url }
    OPTIONAL { ?news rdfs:comment   ?content }
    OPTIONAL { ?news fin:confidence ?score }
}
ORDER BY ?ticker DESC(?score)
"""


# ============================================================================
# Helper: multi-target select with fallback
# ============================================================================

def _select_with_fallback(
    bb,
    primary_query: str,
    fallback_query: Optional[str] = None,
    targets: Optional[List[str]] = None,
    label: str = "query",
) -> List[Dict]:
    """
    Tries the primary query across multiple graph targets.
    If no results, tries the fallback query.
    Logs diagnostics at every step.
    """
    if targets is None:
        targets = [None, "world", "union"]  # None = default, then explicit

    # Try primary query across targets
    for target in targets:
        try:
            if target is None:
                rows = bb.select(primary_query)
            else:
                rows = bb.select(primary_query, target=target)
            if rows:
                target_name = target or "default"
                logger.info(
                    "  [%s] Found %d rows via primary query (target=%s)",
                    label, len(rows), target_name,
                )
                return rows
        except Exception as e:
            logger.debug("  [%s] Primary query failed on target=%s: %s", label, target, e)

    # Try fallback query if provided
    if fallback_query:
        for target in targets:
            try:
                if target is None:
                    rows = bb.select(fallback_query)
                else:
                    rows = bb.select(fallback_query, target=target)
                if rows:
                    target_name = target or "default"
                    logger.info(
                        "  [%s] Found %d rows via FALLBACK query (target=%s)",
                        label, len(rows), target_name,
                    )
                    return rows
            except Exception as e:
                logger.debug("  [%s] Fallback query failed on target=%s: %s", label, target, e)

    logger.warning("  [%s] No results from any query/target combination.", label)
    return []


# ============================================================================
# Context materialization helpers
# ============================================================================

def _materialize_profile(bb) -> Dict[str, Any]:
    """Extracts the investor profile from the belief base."""
    rows = _select_with_fallback(bb, _Q_PROFILE, label="profile")
    profile: Dict[str, Any] = {}
    if rows:
        r = rows[0]
        profile["risk_level"] = str(r["risk"]) if r.get("risk") else None
        profile["time_horizon_years"] = str(r["horizon"]) if r.get("horizon") else None
        profile["liquidity_needs"] = str(r["liquidity"]) if r.get("liquidity") else None
        profile["experience_level"] = str(r["experience"]) if r.get("experience") else None

    # Preferred sectors (multi-valued)
    sector_rows = _select_with_fallback(bb, _Q_SECTORS, label="sectors")
    profile["preferred_sectors"] = [str(r["sector"]) for r in sector_rows if r.get("sector")]

    return profile


def _materialize_strategy(bb) -> Dict[str, Any]:
    """Extracts the quantitative strategy from the belief base."""
    rows = _select_with_fallback(bb, _Q_STRATEGY, label="strategy")
    if not rows:
        return {}
    r = rows[0]
    return {
        "max_pe": str(r["maxPe"]) if r.get("maxPe") else None,
        "min_market_cap": str(r["minCap"]) if r.get("minCap") else None,
        "target_sector": str(r["sector"]) if r.get("sector") else None,
        "rationale": str(r["rationale"]) if r.get("rationale") else None,
    }


def _materialize_companies(bb) -> Dict[str, Dict[str, Any]]:
    """Extracts companies from the working set, keyed by ticker."""
    rows = _select_with_fallback(
        bb,
        _Q_COMPANIES_VIA_SESSION,
        fallback_query=_Q_COMPANIES_ALL,
        label="companies",
    )
    companies: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        ticker = str(r["ticker"])
        companies[ticker] = {
            "uri": str(r["company"]),
            "sector": str(r.get("sectorLabel", "")) or None,
            "description": str(r.get("description", "")) or None,
        }
    return companies


def _materialize_metrics(bb) -> Dict[str, Dict[str, Any]]:
    """Extracts all market metrics, grouped by ticker."""
    rows = _select_with_fallback(
        bb,
        _Q_METRICS,
        fallback_query=_Q_METRICS_FLAT,
        label="metrics",
    )
    metrics: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        ticker = str(r["ticker"])
        if ticker not in metrics:
            metrics[ticker] = {}
        name = str(r["metricName"])
        value = str(r["metricValue"])
        metrics[ticker][name] = value
    return metrics


def _materialize_news(bb) -> Dict[str, List[Dict[str, Any]]]:
    """Extracts news items, grouped by ticker."""
    rows = _select_with_fallback(
        bb,
        _Q_NEWS,
        fallback_query=_Q_NEWS_FLAT,
        label="news",
    )
    news: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        ticker = str(r["ticker"])
        if ticker not in news:
            news[ticker] = []
        item = {
            "title": str(r.get("title", "")) or None,
            "url": str(r.get("url", "")) or None,
            "summary": _truncate(str(r.get("content", "")), max_chars=600),
            "relevance_score": str(r.get("score", "")) or None,
        }
        news[ticker].append(item)
    return news


def _truncate(text: str, max_chars: int = 600) -> Optional[str]:
    if not text:
        return None
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "…"


# ============================================================================
# Diagnostic: dump graph stats to log
# ============================================================================

def _log_graph_diagnostics(bb) -> None:
    """Logs counts of key entity types across graph targets for debugging."""
    diag_queries = {
        "fin:Company":       "PREFIX fin: <http://fin-agent.org/ontology/> SELECT (COUNT(?x) AS ?n) WHERE { ?x a fin:Company }",
        "fin:MarketMetric":  "PREFIX fin: <http://fin-agent.org/ontology/> SELECT (COUNT(?x) AS ?n) WHERE { ?x a fin:MarketMetric }",
        "fin:NewsItem":      "PREFIX fin: <http://fin-agent.org/ontology/> SELECT (COUNT(?x) AS ?n) WHERE { ?x a fin:NewsItem }",
        "fin:InvestorProfile": "PREFIX fin: <http://fin-agent.org/ontology/> SELECT (COUNT(?x) AS ?n) WHERE { ?x a fin:InvestorProfile }",
        "fin:QuantitativeStrategy": "PREFIX fin: <http://fin-agent.org/ontology/> SELECT (COUNT(?x) AS ?n) WHERE { ?x a fin:QuantitativeStrategy }",
    }

    for target in [None, "world", "workbench"]:
        target_name = target or "default"
        counts = []
        for label, q in diag_queries.items():
            try:
                if target is None:
                    rows = bb.select(q)
                else:
                    rows = bb.select(q, target=target)
                n = rows[0]["n"] if rows else 0
                counts.append(f"{label}={n}")
            except Exception:
                counts.append(f"{label}=ERR")
        logger.info("  [DIAG target=%s] %s", target_name, ", ".join(counts))


# ============================================================================
# Assemble the full context document for the LLM
# ============================================================================

def _build_context_document(
    profile: Dict,
    strategy: Dict,
    companies: Dict,
    metrics: Dict,
    news: Dict,
) -> str:
    """Builds a structured text block that the LLM will use as input."""

    sections: List[str] = []

    # --- Profile ---
    sections.append("## INVESTOR PROFILE")
    sections.append(json.dumps(profile, indent=2, ensure_ascii=False))

    # --- Strategy ---
    sections.append("\n## QUANTITATIVE STRATEGY")
    sections.append(json.dumps(strategy, indent=2, ensure_ascii=False))

    # --- Per-company dossiers ---
    all_tickers = sorted(
        set(list(companies.keys()) + list(metrics.keys()) + list(news.keys()))
    )

    sections.append(f"\n## ANALYZED UNIVERSE ({len(all_tickers)} companies)")

    for ticker in all_tickers:
        parts: List[str] = [f"\n### {ticker}"]

        co = companies.get(ticker, {})
        if co.get("sector"):
            parts.append(f"Sector: {co['sector']}")
        if co.get("description"):
            parts.append(f"Description: {co['description']}")

        # Metrics
        m = metrics.get(ticker, {})
        if m:
            parts.append("Metrics:")
            for k, v in sorted(m.items()):
                parts.append(f"  - {k}: {v}")
        else:
            parts.append("Metrics: (none retrieved)")

        # News
        n = news.get(ticker, [])
        if n:
            parts.append(f"Recent news ({len(n)} items):")
            for i, item in enumerate(n[:8], 1):  # cap at 8 per company
                title = item.get("title") or "Untitled"
                url = item.get("url") or ""
                score = item.get("relevance_score") or "?"
                summary = item.get("summary") or ""
                parts.append(f"  [{i}] {title} (relevance: {score})")
                if url:
                    parts.append(f"      URL: {url}")
                if summary:
                    parts.append(f"      Summary: {summary}")
        else:
            parts.append("Recent news: (none retrieved)")

        sections.append("\n".join(parts))

    return "\n\n".join(sections)


# ============================================================================
# Public tool functions
# ============================================================================

def generate_investment_thesis(
    investor_profile_json: str,
    objective: str,
    constraints: str = "",
    universe: str = "listed equities",
) -> str:
    """
    LLM tool. Builds an investment thesis aligned with investor profile and goal.
    Uses the rich system prompt for comprehensive output.
    """
    llm = LLMClient()
    msgs = [
        {"role": "system", "content": _THESIS_SYSTEM},
        {
            "role": "user",
            "content": (
                f"Investor profile (JSON):\n{investor_profile_json}\n\n"
                f"Objective:\n{objective}\n\n"
                f"Constraints:\n{constraints}\n\n"
                f"Universe context:\n{universe}"
            ),
        },
    ]
    resp = llm.chat(msgs)
    return getattr(resp["message"], "content", "") or ""


def materialize_and_generate_thesis(ctx: ToolContext) -> str:
    """
    Materializes the full context (Profile, Strategy, Universe, Metrics, News)
    from the BeliefBase and generates a comprehensive investment thesis.

    Pipeline:
      1. Run graph diagnostics (log entity counts per target).
      2. Query aligned SPARQL to extract every knowledge layer,
         with multi-target fallback to handle graph boundaries.
      3. Assemble a structured context document.
      4. Call the LLM with a rich system prompt.
      5. Return structured JSON for the Semantic Lifter.
    """
    if not ctx.belief_base:
        return json.dumps({
            "content": "Error: No BeliefBase available in context.",
            "status": "Draft",
        })

    bb = ctx.belief_base

    # ---- Step 0: Diagnostics ----
    logger.info("=== THESIS MATERIALIZATION: Graph diagnostics ===")
    _log_graph_diagnostics(bb)

    # ---- Step 1: Materialize all knowledge layers ----
    logger.info("Materializing investor profile…")
    profile = _materialize_profile(bb)
    logger.info("  Profile result: %s", json.dumps(profile, ensure_ascii=False))

    logger.info("Materializing quantitative strategy…")
    strategy = _materialize_strategy(bb)
    logger.info("  Strategy result: %s", json.dumps(strategy, ensure_ascii=False))

    logger.info("Materializing company universe…")
    companies = _materialize_companies(bb)
    logger.info("  Companies found: %s", list(companies.keys()))

    logger.info("Materializing market metrics…")
    metrics = _materialize_metrics(bb)
    logger.info("  Metrics found for: %s", list(metrics.keys()))

    logger.info("Materializing news intelligence…")
    news = _materialize_news(bb)
    logger.info("  News found for: %s", list(news.keys()))

    # ---- Step 2: Build context document ----
    context_doc = _build_context_document(profile, strategy, companies, metrics, news)

    total_companies = len(
        set(list(companies.keys()) + list(metrics.keys()) + list(news.keys()))
    )
    total_metrics = sum(len(v) for v in metrics.values())
    total_news = sum(len(v) for v in news.values())
    logger.info(
        "=== Context assembled: %d companies, %d metrics, %d news items ===",
        total_companies, total_metrics, total_news,
    )

    # ---- Step 3: Generate thesis via LLM ----
    logger.info("Calling LLM for thesis generation…")
    thesis_content = generate_investment_thesis(
        investor_profile_json=json.dumps(profile, ensure_ascii=False),
        objective=(
            "Generate a comprehensive, publication-quality investment thesis "
            "covering the entire analyzed universe. Be thorough and detailed — "
            "this is the final deliverable of the research pipeline."
        ),
        constraints=(
            f"Strategy rationale: {strategy.get('rationale', 'N/A')}\n"
            f"Max P/E filter: {strategy.get('max_pe', 'N/A')}\n"
            f"Min market cap: {strategy.get('min_market_cap', 'N/A')}\n"
            f"Target sector: {strategy.get('target_sector', 'N/A')}"
        ),
        universe=context_doc,
    )

    # ---- Step 4: Return structured JSON for Semantic Lifter ----
    output = {
        "content": thesis_content,
        "status": "Finalized",
    }
    return json.dumps(output, ensure_ascii=False)