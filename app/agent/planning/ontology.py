from rdflib import Namespace

# 1. Namespaces
EX = Namespace("http://fin-agent.org/memory/")
USER = Namespace("http://fin-agent.org/user/")
FIN = Namespace("http://fin-agent.org/ontology/")

# 2. Goals (The "Why")
GOALS = [
    {
        "id": "ThesisReady",
        "description": "Ensure an Investment Thesis exists for the current session.",
        "condition": """
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
              ?s a ex:Session .
              ?s ex:latestThesisRun ?tr .
              ?tr ex:producedThesis ?t .
              ?t a ex:InvestmentThesis .
              ?t ex:thesisText ?txt .
              FILTER(strlen(str(?txt)) > 100)
            }
        """
    }
]

# 3. Operators (The "How" - Detailed Specs)

OPERATORS = [
    {
        "id": "ExtractInvestorProfile",
        "name": "Extract Investor Profile",
        "precondition": """
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
              ?s a ex:Session .
              FILTER NOT EXISTS { ?s ex:latestProfileRun ?pr } .
            }
        """,
        "argument_query": """
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?session_id WHERE { BIND("unused" as ?session_id) }
        """,
        "tool_name": "parse_investor_profile",
        "input_spec": {},
        "output_spec": {
            "normalization": {},
            "lifting": {
                "preferredRiskLevel": "ex:preferredRiskLevel",
                "timeHorizonYears": "ex:timeHorizonYears",
                "liquidityNeeds": "ex:liquidityNeeds",
                "experienceLevel": "ex:experienceLevel",
                "preferredSector": "ex:preferredSector"
            },
            "root_concept": "ex:ProfileRun",
            "domain_concept": "ex:InvestorProfile",
            "session_link_predicate": "ex:latestProfileRun",
            "run_produces_predicate": "ex:producedProfile"
        }
    },

    {
        "id": "FormulateStrategy",
        "name": "Formulate Quantitative Strategy",
        "precondition": """
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
              ?s a ex:Session .
              ?s ex:latestProfileRun ?pr .
              FILTER NOT EXISTS { ?s ex:latestStrategyRun ?sr } .
            }
        """,
        "argument_query": """
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?profile_json WHERE {
                ?s a ex:Session .
                ?s ex:latestProfileRun ?pr .
                ?pr ex:producedProfile ?p .
                OPTIONAL { ?p ex:preferredRiskLevel ?risk }
                OPTIONAL { ?p ex:timeHorizonYears ?horizon }
                OPTIONAL { ?p ex:preferredSector ?sector }
                
                BIND(CONCAT(
                    '{"risk_level": "', COALESCE(?risk, "Unknown"), '", ', 
                    '"time_horizon": "', COALESCE(STR(?horizon), "Unknown"), '", ',
                    '"preferred_sector": "', COALESCE(?sector, "None"), '"}'
                ) as ?profile_json)
            }
        """,
        "tool_name": "create_quant_strategy",
        "input_spec": {
            "profile_json": {"var": "profile_json", "strategy": "FIRST"}
        },
        "output_spec": {
            "normalization": {},
            "lifting": {
                "max_pe": "ex:targetMaxPE",
                "min_market_cap": "ex:targetMinCap",
                "sector": "ex:targetSector",
                "rationale": "ex:strategyRationale"
            },
            "root_concept": "ex:StrategyRun",
            "domain_concept": "ex:QuantitativeStrategy",
            "session_link_predicate": "ex:latestStrategyRun",
            "run_produces_predicate": "ex:producedStrategy"
        }
    },

    {
        "id": "BuildUniverse",
        "name": "Build Investment Universe",
        "precondition": """
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
              ?s a ex:Session .
              ?s ex:latestStrategyRun ?sr .
              FILTER NOT EXISTS { ?s ex:latestUniverseRun ?ur } .
            }
        """,
        "argument_query": """
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?max_pe ?min_cap ?sector WHERE {
              ?s a ex:Session .
              ?s ex:latestStrategyRun ?sr .
              ?sr ex:producedStrategy ?st .
              OPTIONAL { ?st ex:targetMaxPE ?max_pe }
              OPTIONAL { ?st ex:targetMinCap ?min_cap }
              OPTIONAL { ?st ex:targetSector ?sector }
            }
        """,
        "tool_name": "screen_companies",
        "input_spec": {
            "max_pe": { "var": "max_pe", "strategy": "FIRST" },
            "min_market_cap": { "var": "min_cap", "strategy": "FIRST" },
            "sector": { "var": "sector", "strategy": "FIRST" }
        },
        "output_spec": {
            "normalization": {
                "Symbol": "ticker",
                "sym": "ticker",
                "symbol": "ticker"
            },
            "lifting": {
                "ticker": "ex:ticker",
                "sector": "ex:sector"
            },
            "root_concept": "ex:UniverseRun",
            "domain_concept": "ex:Universe",
            "session_link_predicate": "ex:latestUniverseRun",
            "run_produces_predicate": "ex:producedUniverse",
            "item_concept": "ex:Company",
            "root_predicate": "ex:includesCompany"
        }
    },

    {
        "id": "AnalyzeUniverse",
        "name": "Compute Price Metrics",
        "precondition": """
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
              ?s a ex:Session .
              ?s ex:latestUniverseRun ?ur .
              FILTER NOT EXISTS { ?s ex:latestMetricsRun ?mr } .
            }
        """,
        "argument_query": """
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?ticker WHERE {
              ?s a ex:Session .
              ?s ex:latestUniverseRun ?ur .
              ?ur ex:producedUniverse ?u .
              ?u ex:includesCompany ?c .
              ?c ex:ticker ?ticker .
            }
        """,
        "tool_name": "analyze_universe_metrics",
        "input_spec": {
            "tickers": { "var": "ticker", "strategy": "COLLECT" }
        },
        "output_spec": {
            "normalization": {},
            "lifting": {
                "symbol": "ex:ticker",
                "metric_name": "ex:metricName",
                "value": "ex:metricValue"
            },
            "root_concept": "ex:MetricsRun",
            "session_link_predicate": "ex:latestMetricsRun",
            "item_concept": "ex:MetricObservation",
            "root_predicate": "ex:producedMetrics"
        }
    },

    {
        "id": "GenerateThesis",
        "name": "Generate Investment Thesis",
        "precondition": """
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
              ?s a ex:Session .
              ?s ex:latestMetricsRun ?mr .
              FILTER NOT EXISTS { ?s ex:latestThesisRun ?tr } .
            }
        """,
        "argument_query": """
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?session_id WHERE { BIND("unused" as ?session_id) }
        """,
        "tool_name": "materialize_and_generate_thesis",
        "input_spec": {},
        "output_spec": {
            "normalization": {
                "content": "thesisText"
            },
            "lifting": {
                "thesisText": "ex:thesisText"
            },
            "root_concept": "ex:ThesisRun",
            "domain_concept": "ex:InvestmentThesis",
            "session_link_predicate": "ex:latestThesisRun",
            "run_produces_predicate": "ex:producedThesis"
        }
    }
]
