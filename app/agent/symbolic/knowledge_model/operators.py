from app.agent.symbolic.knowledge_model.schema import (
    OperatorSpec, InputBinding, GraphTemplate, LiftingRule, ControlFact
)

OPERATORS = [
    OperatorSpec(
        id="WebSearchGeneral",
        description="Run a general web search for the latest user question.",
        tool_name="web_search_general",

        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex:  <http://fin-agent.org/memory/>
            ASK {
              ?ctx a fin:DeliberativeContext ;
                   ex:latestUserMessage ?m .
              ?m ex:text ?t .
              FILTER(STRLEN(STR(?t)) > 0)

              OPTIONAL { ?ctx ex:webSearchReady ?ready }
              FILTER(COALESCE(?ready, false) = false)
            }
        """,

        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex:  <http://fin-agent.org/memory/>
            SELECT ?query ?activation_summary ?goal_params_json WHERE {
              ?ctx a fin:DeliberativeContext ;
                   ex:latestUserMessage ?m .
              ?m ex:text ?query .
              OPTIONAL { ?ctx ex:activationSummary ?activation_summary }

              OPTIONAL {
                ?ctx fin:activeGoals ?g .
                ?g fin:priority ?prio .
                OPTIONAL { ?g ex:paramsJSON ?goal_params_json }
              }
            } LIMIT 1
        """,
        argument_query_target="union",
        inputs=[
            InputBinding(query_variable="query", arg_name="query", strategy="UNIQUE"),
            InputBinding(query_variable="activation_summary", arg_name="activation_summary", strategy="FIRST"),
            InputBinding(query_variable="goal_params_json", arg_name="goal_params_json", strategy="FIRST"),
        ],

        output_template=GraphTemplate(
            root_class="fin:NewsItem",
            workingset_link=True,
            id_fields=["url"],
            id_strategy="stable",
            required_fields=["url", "title"],
            attributes=[
                LiftingRule(json_path="title", ontology_predicate="rdfs:label", data_type="string"),
                LiftingRule(json_path="url", ontology_predicate="fin:sourceUrl", data_type="string"),
                # opcional (si no quieres tocar ontología, puedes dejarlo igual; RDF lo admite)
                LiftingRule(json_path="content", ontology_predicate="fin:sourceExcerpt", data_type="string"),
                LiftingRule(json_path="score", ontology_predicate="fin:credibilityScore", data_type="decimal"),
            ],
        ),

        extraction_mode="none",
        merge_policy="workbench",
        staging_on_fail=True,

        control_effects=[
            ControlFact(predicate="ex:webSearchReady", value=True),
            ControlFact(predicate="ex:retrievalReady", value=True),
        ],
        expected_effects=["Web results available in working set"],
        tags=["web", "retrieve"],
    ),

    OperatorSpec(
        id="WebSearchFocused",
        description="Run a focused entity-centric web search when a named entity "
                    "(ticker, company, person, place) is identifiable in the user message.",
        tool_name="web_search_focused",

        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex:  <http://fin-agent.org/memory/>
            ASK {
              ?ctx a fin:DeliberativeContext ;
                   ex:latestUserMessage ?m .
              ?m ex:text ?t .
              FILTER(STRLEN(STR(?t)) > 0)

              OPTIONAL { ?ctx ex:webSearchReady ?ready }
              FILTER(COALESCE(?ready, false) = false)

              ?ctx fin:activeGoals ?g .
              { ?g ex:focusEntity ?entity . }
              UNION
              { ?g ex:focusTicker ?entity . }
              FILTER(STRLEN(STR(?entity)) > 0)
            }
        """,

        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex:  <http://fin-agent.org/memory/>
            SELECT ?query ?activation_summary ?entity_hint ?goal_params_json WHERE {
              ?ctx a fin:DeliberativeContext ;
                   ex:latestUserMessage ?m .
              ?m ex:text ?query .
              OPTIONAL { ?ctx ex:activationSummary ?activation_summary }
              OPTIONAL {
                ?ctx fin:activeGoals ?g .
                OPTIONAL { ?g ex:focusEntity ?fe }
                OPTIONAL { ?g ex:focusTicker ?ft }
                BIND(COALESCE(?fe, ?ft) AS ?entity_hint)
              }
              OPTIONAL {
                ?ctx fin:activeGoals ?g2 .
                ?g2 ex:paramsJSON ?goal_params_json .
              }
            } LIMIT 1
        """,
        argument_query_target="union",
        inputs=[
            InputBinding(query_variable="query", arg_name="query", strategy="UNIQUE"),
            InputBinding(query_variable="activation_summary", arg_name="activation_summary", strategy="FIRST"),
            InputBinding(query_variable="entity_hint", arg_name="entity_hint", strategy="FIRST"),
            InputBinding(query_variable="goal_params_json", arg_name="goal_params_json", strategy="FIRST"),
        ],

        output_template=GraphTemplate(
            root_class="fin:NewsItem",
            workingset_link=True,
            id_fields=["url"],
            id_strategy="stable",
            required_fields=["url", "title"],
            attributes=[
                LiftingRule(json_path="title", ontology_predicate="rdfs:label", data_type="string"),
                LiftingRule(json_path="url", ontology_predicate="fin:sourceUrl", data_type="string"),
                LiftingRule(json_path="content", ontology_predicate="fin:sourceExcerpt", data_type="string"),
                LiftingRule(json_path="score", ontology_predicate="fin:credibilityScore", data_type="decimal"),
            ],
        ),

        extraction_mode="none",
        merge_policy="workbench",
        staging_on_fail=True,

        control_effects=[
            ControlFact(predicate="ex:webSearchReady", value=True),
            ControlFact(predicate="ex:retrievalReady", value=True),
        ],
        expected_effects=["Entity-focused web results available in working set"],
        tags=["web", "retrieve", "entity-focused"],
    ),

    OperatorSpec(
        id="QueryIncomeStatement",
        description="Query internal database for P&L income statement data for a known ticker. "
                    "Use when the user needs revenue, earnings, profit, margins, or EPS data.",
        tool_name="get_income_statements",

        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex:  <http://fin-agent.org/memory/>
            ASK {
              ?ctx a fin:DeliberativeContext ;
                   fin:activeGoals ?g .
              ?g ex:focusTicker ?ticker .
              FILTER(STRLEN(STR(?ticker)) > 0)

              OPTIONAL { ?ctx ex:incomeStatementReady ?ready }
              FILTER(COALESCE(?ready, false) = false)

              OPTIONAL { ?ctx ex:toolFailed ?tf }
              FILTER(COALESCE(?tf, false) = false)
            }
        """,

        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex:  <http://fin-agent.org/memory/>
            SELECT ?symbol WHERE {
              ?ctx a fin:DeliberativeContext ;
                   fin:activeGoals ?g .
              ?g ex:focusTicker ?symbol .
            } LIMIT 1
        """,
        argument_query_target="union",
        inputs=[
            InputBinding(query_variable="symbol", arg_name="symbol", strategy="UNIQUE"),
        ],

        output_template=GraphTemplate(
            root_class="fin:NewsItem",
            workingset_link=True,
            id_fields=["url"],
            id_strategy="stable",
            required_fields=["title", "content"],
            attributes=[
                LiftingRule(json_path="title", ontology_predicate="rdfs:label", data_type="string"),
                LiftingRule(json_path="url", ontology_predicate="fin:sourceUrl", data_type="string"),
                LiftingRule(json_path="content", ontology_predicate="fin:sourceExcerpt", data_type="string"),
                LiftingRule(json_path="score", ontology_predicate="fin:credibilityScore", data_type="decimal"),
            ],
        ),

        extraction_mode="none",
        merge_policy="workbench",
        staging_on_fail=True,

        control_effects=[
            ControlFact(predicate="ex:incomeStatementReady", value=True),
            ControlFact(predicate="ex:dbQueryReady", value=True),
            ControlFact(predicate="ex:retrievalReady", value=True),
        ],
        expected_effects=[
            "P&L income statement data for the ticker available in working set",
            "retrievalReady=true enables AnswerGrounded to proceed",
        ],
        tags=["db", "retrieve", "structured", "income", "financials"],
    ),

    OperatorSpec(
        id="QueryBalanceSheet",
        description="Query internal database for balance sheet data for a known ticker. "
                    "Use when the user needs assets, liabilities, equity, or debt data.",
        tool_name="get_balance_sheets",

        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex:  <http://fin-agent.org/memory/>
            ASK {
              ?ctx a fin:DeliberativeContext ;
                   fin:activeGoals ?g .
              ?g ex:focusTicker ?ticker .
              FILTER(STRLEN(STR(?ticker)) > 0)

              OPTIONAL { ?ctx ex:balanceSheetReady ?ready }
              FILTER(COALESCE(?ready, false) = false)

              OPTIONAL { ?ctx ex:toolFailed ?tf }
              FILTER(COALESCE(?tf, false) = false)
            }
        """,

        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex:  <http://fin-agent.org/memory/>
            SELECT ?symbol WHERE {
              ?ctx a fin:DeliberativeContext ;
                   fin:activeGoals ?g .
              ?g ex:focusTicker ?symbol .
            } LIMIT 1
        """,
        argument_query_target="union",
        inputs=[
            InputBinding(query_variable="symbol", arg_name="symbol", strategy="UNIQUE"),
        ],

        output_template=GraphTemplate(
            root_class="fin:NewsItem",
            workingset_link=True,
            id_fields=["url"],
            id_strategy="stable",
            required_fields=["title", "content"],
            attributes=[
                LiftingRule(json_path="title", ontology_predicate="rdfs:label", data_type="string"),
                LiftingRule(json_path="url", ontology_predicate="fin:sourceUrl", data_type="string"),
                LiftingRule(json_path="content", ontology_predicate="fin:sourceExcerpt", data_type="string"),
                LiftingRule(json_path="score", ontology_predicate="fin:credibilityScore", data_type="decimal"),
            ],
        ),

        extraction_mode="none",
        merge_policy="workbench",
        staging_on_fail=True,

        control_effects=[
            ControlFact(predicate="ex:balanceSheetReady", value=True),
            ControlFact(predicate="ex:dbQueryReady", value=True),
            ControlFact(predicate="ex:retrievalReady", value=True),
        ],
        expected_effects=[
            "Balance sheet data for the ticker available in working set",
            "retrievalReady=true enables AnswerGrounded to proceed",
        ],
        tags=["db", "retrieve", "structured", "balance", "financials"],
    ),

    OperatorSpec(
        id="AnswerWebGrounded",
        description="Write the final answer grounded on web evidence from the active WorkingSet.",
        tool_name="answer_directly",

        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex:  <http://fin-agent.org/memory/>
            ASK {
              ?ctx a fin:DeliberativeContext ;
                   ex:retrievalReady true ;
                   ex:latestUserMessage ?m .
              ?s a ex:Session ;
                 ex:hasDeliberativeContext ?ctx .
              ?m ex:text ?t .
              FILTER(STRLEN(STR(?t)) > 0)

              FILTER NOT EXISTS {
                ?s ex:hasAnswer ?a .
                ?a a fin:AgentResponse ;
                   fin:answerStatus ?status .
                FILTER(STR(?status) = "Delivered")
              }
              OPTIONAL { ?ctx ex:toolFailed ?tf }
              FILTER(COALESCE(?tf, false) = false)
            }
        """,

        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex:  <http://fin-agent.org/memory/>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
            SELECT ?user_text ?activation_summary ?artifact_type ?status_override ?web_context WHERE {
              ?ctx a fin:DeliberativeContext ;
                   ex:latestUserMessage ?m .
              ?m ex:text ?user_text .
              OPTIONAL { ?ctx ex:activationSummary ?activation_summary }
              OPTIONAL { ?ctx ex:activationArtifactType ?artifact_type }
              BIND("Delivered" AS ?status_override)

              OPTIONAL {
                SELECT ?ctx (GROUP_CONCAT(?line; separator="\\n\\n") AS ?web_context) WHERE {
                  {
                    SELECT ?ctx ?title ?url ?excerpt ?score WHERE {
                      ?ctx a fin:DeliberativeContext ;
                           fin:workingSet ?ws .
                      ?ws a fin:WorkingSet ;
                          fin:includes ?n .
                      ?n a fin:NewsItem ;
                         fin:sourceUrl ?url .
                      OPTIONAL { ?n rdfs:label ?title }
                      OPTIONAL { ?n fin:sourceExcerpt ?excerpt }
                      OPTIONAL { ?n fin:credibilityScore ?score }
                    }
                    ORDER BY DESC(?score)
                    LIMIT 6
                  }
                  BIND(
                    CONCAT(
                      "Fuente: ", COALESCE(STR(?title), "Sin titulo"),
                      "\\nURL: ", COALESCE(STR(?url), "N/A"),
                      "\\nCredibilidad: ", COALESCE(STR(?score), "N/A"),
                      "\\nExtracto: ", COALESCE(STR(?excerpt), "N/A")
                    ) AS ?line
                  )
                } GROUP BY ?ctx
              }
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="user_text", arg_name="user_text", strategy="UNIQUE"),
            InputBinding(query_variable="activation_summary", arg_name="activation_summary", strategy="FIRST"),
            InputBinding(query_variable="artifact_type", arg_name="artifact_type", strategy="FIRST"),
            InputBinding(query_variable="status_override", arg_name="status_override", strategy="UNIQUE"),
            InputBinding(query_variable="web_context", arg_name="web_context", strategy="FIRST"),
        ],

        output_template=GraphTemplate(
            root_class="fin:AgentResponse",
            session_link_predicate="ex:hasAnswer",   # CLAVE para presenter y snapshot final
            replace_session_link_existing=True,
            required_fields=["content"],
            attributes=[
                LiftingRule(json_path="content", ontology_predicate="fin:answerContent", data_type="string"),
                LiftingRule(json_path="status", ontology_predicate="fin:answerStatus", data_type="string"),
                LiftingRule(json_path="response_type", ontology_predicate="fin:responseType", data_type="string"),
            ],
        ),

        extraction_mode="none",
        merge_policy="world",
        staging_on_fail=False,
        expected_effects=["Delivered web-grounded answer exists in world and is linked to the session"],
        tags=["final", "deliver", "web-grounded"],
    ),
]
