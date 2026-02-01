from rdflib import Namespace

# 1. Namespaces
EX = Namespace("http://fin-agent.org/memory/")
USER = Namespace("http://fin-agent.org/user/")
FIN = Namespace("http://fin-agent.org/ontology/")

# 2. Goals (The "Why")
# The Symbolic Planner will try to satisfy these in order.
# Just one main goal for v0: "Investment Thesis Generated"
GOALS = [
    {
        "id": "ThesisReady",
        "description": "Ensure an Investment Thesis exists for the active profile.",
        # SPARQL to check if goal is met
        "condition": """
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasThesis ?thesis .
            }
        """
    }
]

# 3. Operators (The "How" - Detailed Specs)
# Ordered list for Greedy Planner. 
# It checks O1, then O2... until one is executable (Precondition == True).

OPERATORS = [
    # -------------------------------------------------------------------------
    # O2: SELECT UNIVERSE
    # -------------------------------------------------------------------------
    {
        "id": "SelectUniverse",
        "name": "Select Investment Universe",
        "precondition": """
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?user ex:hasRiskProfile ?profile .
                FILTER NOT EXISTS { ?u ex:hasUniverse ?univ } .
            }
        """,
        "argument_query": """
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?profile WHERE {
                ?user ex:hasRiskProfile ?profile .
            }
        """,
        "tool_name": "screen_companies",
        # New Input Specification with Binding Strategies
        "input_spec": {
            "risk_profile": { "var": "profile", "strategy": "UNIQUE" }
        },
        # New Output Pipeline Configuration
        "output_spec": {
            # Phase A: Normalizer (Raw -> Canonical)
            "normalization": {
                # Map external keys to internal canonical keys
                "Symbol": "ticker",
                "sym": "ticker",
                # "price" is already "price", no mapping needed
            },
            # Phase B: Lifter (Canonical -> RDF)
            "lifting": {
                # Map canonical keys to Ontology Predicates
                "ticker": "ex:ticker",
                "price": "ex:hasPrice"
            },
            # Graph Linking Strategy (Concepts)
            "root_concept": "ex:Universe",
            "item_concept": "ex:Company",
            "root_predicate": "ex:includesCompany",
            "relationship": "1:N" # One Universe includes Many Companies
        }
    },

    # -------------------------------------------------------------------------
    # O3: ANALYZE METRICS
    # -------------------------------------------------------------------------
    {
        "id": "AnalyzeMetrics",
        "name": "Analyze Financial Metrics",
        "precondition": """
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasUniverse ?univ .
                FILTER NOT EXISTS { ?univ ex:hasMetrics ?m } .
            }
        """,
        "argument_query": """
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?company_ticker WHERE {
                ?s ex:hasUniverse ?univ .
                ?univ ex:includesCompany ?c .
                ?c ex:ticker ?company_ticker .
            }
        """,
        "tool_name": "get_financial_metrics",
        "input_spec": {
            # We need all tickers. Strategy 'COLLECT' gathers all values into a list.
            "tickers": { "var": "company_ticker", "strategy": "COLLECT" }
        },
        "output_spec": {
            "normalization": {}, # Assume output is clean or we iterate
            "lifting": {
                 "pe_ratio": "ex:peRatio",
                 "revenue": "ex:revenue",
                 "ticker": "ex:ticker"
            },
            "root_concept": "ex:MetricsReport",
            "item_concept": "ex:CompanyMetric",
            "root_predicate": "ex:hasMetric",
            "relationship": "1:N"
        }
    },

    # -------------------------------------------------------------------------
    # O4: GENERATE THESIS
    # -------------------------------------------------------------------------
    {
        "id": "GenerateThesis",
        "name": "Generate Investment Thesis",
        "precondition": """
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasMetrics ?m .
                FILTER NOT EXISTS { ?s ex:hasThesis ?t } .
            }
        """,
        "argument_query": """
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?profile ?metrics_summary WHERE {
                 ?user ex:hasRiskProfile ?profile .
                 ?s ex:hasMetrics ?m .
                 BIND(str(?m) AS ?metrics_summary)
            }
        """,
        "tool_name": "generate_thesis",
        "input_spec": {
            "risk_profile": { "var": "profile", "strategy": "UNIQUE" },
            "metrics_data": { "var": "metrics_summary", "strategy": "FIRST" } # Just take one if multiple?
        },
        "output_spec": {
            "normalization": {},
            "lifting": {
                "content": "ex:hasContent",
                "author": "ex:hasAuthor"
            },
            "root_concept": "ex:InvestmentThesis",
            "relationship": "1:1"
        }
    }
]
