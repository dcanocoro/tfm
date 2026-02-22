import os
import json
import argparse
from typing import Optional
from tavily import TavilyClient

def _build_query(
    ticker: Optional[str],
    company_name: Optional[str],
    sector: Optional[str],
    country: Optional[str],
    macro_topic: Optional[str],
) -> str:
    """Construye una query de búsqueda financiera estructurada."""
    target = company_name or ticker
    if not target:
        return ""

    pieces = [f"{target} ({ticker})" if ticker and company_name else target]
    
    if sector: pieces.append(f"sector {sector}")
    if country: pieces.append(f"country {country}")
    if macro_topic: pieces.append(f"macro topic {macro_topic}")
    
    pieces.append("financial news recent developments earnings guidance risks")
    return " | ".join(pieces)


def web_search_company(
    ticker: Optional[str] = None,
    company_name: Optional[str] = None,
    sector: Optional[str] = None,
    country: Optional[str] = None,
    macro_topic: Optional[str] = None,
    max_sources: int = 5,
    **kwargs  # Absorbe argumentos legacy como 'max_claims_per_source' o 'model'
) -> str:
    """Busca inteligencia reciente de la empresa vía Tavily SDK y devuelve JSON."""
    
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return json.dumps([{"error": "TAVILY_API_KEY no configurada."}], ensure_ascii=False)

    query = _build_query(ticker, company_name, sector, country, macro_topic)
    if not query:
        return json.dumps([{"error": "No se proveyó ticker ni company_name."}], ensure_ascii=False)

    try:
        client = TavilyClient(api_key=api_key)
        response = client.search(
            query=query,
            search_depth="advanced",
            max_results=max(1, min(int(max_sources), 10)),
            include_raw_content=False
        )
        
        results = response.get("results", [])
        if not results:
            return json.dumps([{"error": "Tavily devolvió 0 resultados.", "query": query}], ensure_ascii=False)

        # Inyectamos el ticker y la query en los resultados de Tavily para facilitar el lifting posterior
        for item in results:
            item["ticker"] = ticker
            item["query"] = query

        return json.dumps(results, ensure_ascii=False)

    except Exception as exc:
        return json.dumps([{"error": f"Fallo en la petición a Tavily: {str(exc)}"}], ensure_ascii=False)
