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
    # O1: PROFILE EXTRACTION (Implicitly done by Grounding, but maybe we need a check?)
    # For v0, let's assume Grounding puts the 'RiskProfile' in.
    # If not, we might fail or request info? 
    # Let's start with identifying the Universe.
    # -------------------------------------------------------------------------

    # -------------------------------------------------------------------------
    # O2: SELECT UNIVERSE
    # Precond: User has a risk profile, but NO Universe selected yet.
    # Action: Call tool 'screen_companies'
    # Effect: Bind companies to the graph.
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
        # Tool to call
        "tool_name": "screen_companies",
        # How to map argument_query vars to tool kwargs
        "tool_args_map": {
            "risk_profile": "profile" 
        },
        # Template to inject the TOOL OUTPUT (converted to RDF)
        # {triples} will be replaced by the SemanticExecutor
        "effect_template": """
            PREFIX ex: <http://fin-agent.org/memory/>
            INSERT DATA {{
                ex:CurrentSession ex:hasUniverse ex:Universe_{run_id} .
                {triples}
            }}
        """
    },

    # -------------------------------------------------------------------------
    # O3: ANALYZE METRICS
    # Precond: Universe exists, but Metrics are missing.
    # Action: Call tool 'get_financial_metrics'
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
        # If the query returns multiple rows (tickers), 
        # the executor must know how to aggregate them.
        # "list" indicates we want a list of values for this arg.
        "tool_args_map": {
            "tickers": ["company_ticker"] 
        },
        "effect_template": """
            PREFIX ex: <http://fin-agent.org/memory/>
            INSERT DATA {{
                ex:CurrentSession ex:hasMetrics ex:Metrics_{run_id} .
                {triples}
            }}
        """
    },

    # -------------------------------------------------------------------------
    # O4: GENERATE THESIS
    # Precond: Metrics exist, Thesis missing.
    # Action: Call tool 'write_investment_thesis'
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
                 # We might want to pass the whole metrics text or a summary
                 # For now assuming metrics are attached to the graph and we extract a summary or ID
                 ?s ex:hasMetrics ?m .
                 BIND(str(?m) AS ?metrics_summary)
            }
        """,
        "tool_name": "generate_thesis",
        "tool_args_map": {
            "risk_profile": "profile",
            "metrics_data": "metrics_summary"
        },
        "effect_template": """
            PREFIX ex: <http://fin-agent.org/memory/>
            INSERT DATA {{
                ex:CurrentSession ex:hasThesis "ThesisGenerated" .
                {triples}
            }}
        """
    }
]
