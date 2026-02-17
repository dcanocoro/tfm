from __future__ import annotations
from typing import Any, Dict, List
import logging

from app.tools.neural.compute_metrics import compute_price_metrics

logger = logging.getLogger(__name__)

def analyze_universe_metrics(tickers: List[str]) -> List[Dict[str, Any]]:
    """
    Batch tool. Computes price metrics for a list of tickers.
    Returns flattened list of observations for Graph compatibility.
    
    Output format:
    [
      {"symbol": "AAPL", "metric_name": "total_return", "value": 0.15},
      {"symbol": "AAPL", "metric_name": "max_drawdown", "value": -0.05},
      ...
    ]
    """
    observations = []
    
    for ticker in tickers:
        try:
            metrics = compute_price_metrics(symbol=ticker)
            
            if "error" in metrics:
                logger.warning(f"Metrics computation failed for {ticker}: {metrics['error']}")
                observations.append({
                    "symbol": ticker, 
                    "metric_name": "error", 
                    "value": str(metrics['error'])
                })
                continue
            
            # Explode metrics into observations
            # Keys to capture
            keys_of_interest = ["total_return", "annualized_volatility", "max_drawdown", "last_close"]
            
            for k in keys_of_interest:
                if k in metrics:
                    val = metrics[k]
                    # Ensure decimal/string for RDF
                    observations.append({
                        "symbol": ticker,
                        "metric_name": k,
                        "value": val
                    })
            
        except Exception as e:
            logger.error(f"Unexpected error analyzing {ticker}: {e}")
            observations.append({
                    "symbol": ticker, 
                    "metric_name": "execution_error", 
                    "value": str(e)
            })
            
    return observations
