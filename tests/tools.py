#!/usr/bin/env python3
"""
scripts/test_tools.py

Quick smoke-test runner for the most critical investment-flow tools:
- parse_investor_profile (LLM -> JSON)
- persist_investor_profile (KG write)
- generate_investment_thesis (LLM)
- screen_companies (DB deterministic)
- compute_price_metrics (quant metrics from daily_prices)
- explain_financial_concept (LLM)

Usage:
  python scripts/test_tools.py --all
  python scripts/test_tools.py --profile --thesis
  python scripts/test_tools.py --screen --metrics --symbol AAPL
  python scripts/test_tools.py --persist

Notes:
- Requires OPENAI_API_KEY env var for LLM tools.
- persist_investor_profile requires ontology.ttl to exist (will create/extend if missing).
- screen_companies and compute_price_metrics require a working DB configured by DATABASE_URL / app.db.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, Optional


def _pp(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, default=str)


def _require_env(var: str) -> None:
    if not os.getenv(var):
        raise RuntimeError(
            f"Missing env var {var}. Set it before running.\n"
            f"Example (bash): export {var}='...'"
        )

def run_profile(user_text: str) -> Dict[str, Any]:
    from app.agent.tools.profile import parse_investor_profile

    print("\n=== [1] parse_investor_profile ===")
    profile = parse_investor_profile(user_text=user_text)
    print(_pp(profile))
    return profile


def run_persist(profile: Dict[str, Any], ontology_path: str) -> str:
    from app.agent.core.belief import BeliefBase
    from app.agent.tools.context import ToolContext
    from app.agent.tools.kg_ops import persist_investor_profile

    print("\n=== [2] persist_investor_profile ===")
    bb = BeliefBase(rdf_source=ontology_path)
    ctx = ToolContext(belief_base=bb, llm_client=None)

    res = persist_investor_profile(ctx=ctx, profile=profile)
    print(res)

    # quick verification query (optional)
    print("\n--- verifying triples (SPARQL) ---")
    q = """
    PREFIX ex:   <http://fin-agent.org/memory/>
    PREFIX user: <http://fin-agent.org/user/>
    SELECT ?p ?o WHERE {
      user:Alex ?p ?o .
      FILTER (?p IN (ex:preferredRiskLevel, ex:preferredSector, ex:timeHorizonYears, ex:liquidityNeeds, ex:experienceLevel))
    }
    """
    print(bb.execute_sparql(q))
    return res


def run_thesis(profile: Dict[str, Any], objective: str, constraints: str) -> str:
    from app.agent.tools.thesis import generate_investment_thesis

    print("\n=== [3] generate_investment_thesis ===")
    thesis = generate_investment_thesis(
        investor_profile_json=_pp(profile),
        objective=objective,
        constraints=constraints,
        universe="listed equities",
    )
    print(thesis)
    return thesis


def run_screen(sector: Optional[str], min_market_cap: Optional[float], max_pe: Optional[float], limit: int) -> Any:
    from app.agent.tools.screening import screen_companies

    print("\n=== [4] screen_companies ===")
    results = screen_companies(
        sector=sector,
        min_market_cap=min_market_cap,
        max_pe=max_pe,
        limit=limit,
    )
    print(_pp(results))
    return results


def run_metrics(symbol: str, days: int, limit: int) -> Any:
    from app.agent.tools.analytics import compute_price_metrics

    print("\n=== [5] compute_price_metrics ===")
    end = date.today()
    start = end - timedelta(days=days)
    metrics = compute_price_metrics(
        symbol=symbol,
        start_date=str(start),
        end_date=str(end),
        limit=limit,
    )
    print(_pp(metrics))
    return metrics


def run_education(concept: str, level: str) -> str:
    from app.agent.tools.education import explain_financial_concept

    print("\n=== [6] explain_financial_concept ===")
    text = explain_financial_concept(concept=concept, level=level)  # type: ignore[arg-type]
    print(text)
    return text


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test critical Fin-Agent tools.")
    parser.add_argument("--all", action="store_true", help="Run all tests in sequence.")

    parser.add_argument("--profile", action="store_true", help="Run parse_investor_profile.")
    parser.add_argument("--persist", action="store_true", help="Run persist_investor_profile (KG write).")
    parser.add_argument("--thesis", action="store_true", help="Run generate_investment_thesis.")
    parser.add_argument("--screen", action="store_true", help="Run screen_companies.")
    parser.add_argument("--metrics", action="store_true", help="Run compute_price_metrics.")
    parser.add_argument("--education", action="store_true", help="Run explain_financial_concept.")

    parser.add_argument("--user-text", type=str, default=(
        "Tengo 28 años, vivo en España, quiero invertir 20.000€ a 5 años. "
        "Tolero caídas temporales del 10-15%. Prefiero tecnología y salud. "
        "Quiero aprender mientras invierto. No necesito liquidez inmediata."
    ))
    parser.add_argument("--objective", type=str, default="Construir una cartera diversificada para crecimiento a 5 años.")
    parser.add_argument("--constraints", type=str, default="Evitar apalancamiento. Mantener diversificación sectorial.")
    parser.add_argument("--ontology", type=str, default="ontology.ttl")

    parser.add_argument("--sector", type=str, default="Technology")
    parser.add_argument("--min-market-cap", type=float, default=50_000_000_000)  # 50B
    parser.add_argument("--max-pe", type=float, default=40.0)
    parser.add_argument("--limit", type=int, default=10)

    parser.add_argument("--symbol", type=str, default="AAPL")
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--price-limit", type=int, default=260)

    parser.add_argument("--concept", type=str, default="volatilidad")
    parser.add_argument("--level", type=str, choices=["beginner", "intermediate", "advanced"], default="beginner")

    args = parser.parse_args()

    if args.all:
        args.profile = args.persist = args.thesis = args.screen = args.metrics = args.education = True

    # Run selection sanity
    if not any([args.profile, args.persist, args.thesis, args.screen, args.metrics, args.education]):
        print("No tests selected. Use --all or pick flags like --profile --thesis.")
        return 2

    # LLM tools require key
    llm_needed = args.profile or args.thesis or args.education
    if llm_needed:
        _require_env("OPENAI_API_KEY")

    # Ensure script can find project root if run from /scripts
    # (Optional) Add parent to sys.path when running directly
    project_root = Path(__file__).resolve().parents[1]
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

    profile: Optional[Dict[str, Any]] = None

    # PROFILE
    if args.profile:
        profile = run_profile(args.user_text)

    # If user asked persist/thesis but didn't run profile, create a minimal placeholder
    if (args.persist or args.thesis) and profile is None:
        profile = {
            "risk_level": "medium",
            "time_horizon_years": 5,
            "liquidity_needs": "low",
            "objectives": [args.objective],
            "constraints": [args.constraints],
            "preferred_sectors": [args.sector],
            "experience_level": "intermediate",
            "notes": "Placeholder profile (profile tool not run).",
        }

    # PERSIST
    if args.persist:
        run_persist(profile=profile, ontology_path=args.ontology)  # type: ignore[arg-type]

    # THESIS
    if args.thesis:
        run_thesis(profile=profile, objective=args.objective, constraints=args.constraints)  # type: ignore[arg-type]

    # SCREEN
    if args.screen:
        try:
            run_screen(args.sector, args.min_market_cap, args.max_pe, args.limit)
        except Exception as e:
            print("\n[screen_companies] FAILED. Likely DB not configured / missing tables.")
            print(f"Error: {e}")

    # METRICS
    if args.metrics:
        try:
            run_metrics(args.symbol, args.days, args.price_limit)
        except Exception as e:
            print("\n[compute_price_metrics] FAILED. Likely no price data / data_sources missing.")
            print(f"Error: {e}")

    # EDUCATION
    if args.education:
        run_education(args.concept, args.level)

    print("\n✅ Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())



# export OPENAI_API_KEY="..."
# python scripts/test_tools.py --profile --thesis --education


# export OPENAI_API_KEY="..."
# python scripts/test_tools.py --profile --persist --ontology ontology.ttl


# python scripts/test_tools.py --screen --metrics --symbol AAPL
