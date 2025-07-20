import re
from dataclasses import dataclass
from typing import List, Dict, Any

TICKER_RE = re.compile(r"\b[A-Z]{1,8}\b")

@dataclass
class CandidateIntent:
    name: str
    raw_slots: Dict[str, Any]
    rule_confidence: float
    evidence: str

def generate_rule_candidates(message: str) -> List[CandidateIntent]:
    cands: List[CandidateIntent] = []
    lower = message.lower()
    if any(k in lower for k in ["compara", "comparar", "compare", "comparación"]):
        tickers = list({t for t in TICKER_RE.findall(message)})
        if tickers:
            conf = 0.70 + 0.05 * min(len(tickers), 4)  # heurística simple
            cands.append(CandidateIntent(
                name="compare_stocks",
                raw_slots={"tickers": tickers},
                rule_confidence=min(conf, 0.9),
                evidence="keyword + tickers"
            ))
    print(f"Generated rule candidates: {cands}")
    return cands