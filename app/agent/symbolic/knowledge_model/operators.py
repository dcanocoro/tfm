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

              OPTIONAL { ?ctx ex:searchResultsReady ?ready }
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

        control_effect=ControlFact(predicate="ex:searchResultsReady", value=True),
        expected_effects=["Web results available in working set"],
        tags=["web", "retrieve"],
    ),

        OperatorSpec(
        id="DraftAnswer",
        description="Create a draft answer using the user question (and optionally the top web source).",
        tool_name="answer_directly",

        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex:  <http://fin-agent.org/memory/>
            ASK {
              ?ctx a fin:DeliberativeContext ;
                   ex:searchResultsReady true ;
                   ex:latestUserMessage ?m .
              ?m ex:text ?t .
              FILTER(STRLEN(STR(?t)) > 0)

              OPTIONAL { ?ctx ex:draftReady ?d }
              FILTER(COALESCE(?d, false) = false)
            }
        """,

        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex:  <http://fin-agent.org/memory/>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

            SELECT ?user_text ?activation_summary ?artifact_type WHERE {
              ?ctx a fin:DeliberativeContext ;
                   ex:latestUserMessage ?m .
              ?m ex:text ?user_text .

              OPTIONAL { ?ctx ex:activationSummary ?base_summary }
              OPTIONAL { ?ctx ex:activationArtifactType ?artifact_type }

              # opcional: añade 1 fuente (sin agregaciones)
              OPTIONAL {
                ?ws a fin:WorkingSet ; fin:includes ?n .
                ?n a fin:NewsItem ; fin:sourceUrl ?url .
                OPTIONAL { ?n rdfs:label ?title }
              }

              BIND(
                CONCAT(
                  COALESCE(?base_summary, ""),
                  "\\nFuente web (si aplica): ",
                  COALESCE(STR(?title), ""),
                  " ",
                  COALESCE(STR(?url), "")
                ) AS ?activation_summary
              )
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="user_text", arg_name="user_text", strategy="UNIQUE"),
            InputBinding(query_variable="activation_summary", arg_name="activation_summary", strategy="FIRST"),
            InputBinding(query_variable="artifact_type", arg_name="artifact_type", strategy="FIRST"),
        ],

        output_template=GraphTemplate(
            root_class="fin:AgentResponse",
            workingset_link=True,
            required_fields=["content"],
            attributes=[
                LiftingRule(json_path="content", ontology_predicate="fin:answerContent", data_type="string"),
                LiftingRule(json_path="status", ontology_predicate="fin:answerStatus", data_type="string"),
                LiftingRule(json_path="response_type", ontology_predicate="fin:responseType", data_type="string"),
            ],
        ),

        extraction_mode="none",
        merge_policy="workbench",
        staging_on_fail=True,

        control_effect=ControlFact(predicate="ex:draftReady", value=True),
        expected_effects=["Draft answer exists in workbench"],
        tags=["draft", "answer"],
    ),

        OperatorSpec(
        id="FinalizeAnswer",
        description="Write the final answer to World and link it to the session as Delivered.",
        tool_name="answer_directly",

        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex:  <http://fin-agent.org/memory/>
            ASK {
              ?ctx a fin:DeliberativeContext ;
                   ex:searchResultsReady true ;
                   ex:draftReady true ;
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
            SELECT ?user_text ?activation_summary ?artifact_type ?status_override WHERE {
              ?ctx a fin:DeliberativeContext ;
                   ex:latestUserMessage ?m .
              ?m ex:text ?user_text .
              OPTIONAL { ?ctx ex:activationSummary ?activation_summary }
              OPTIONAL { ?ctx ex:activationArtifactType ?artifact_type }
              BIND("Delivered" AS ?status_override)
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="user_text", arg_name="user_text", strategy="UNIQUE"),
            InputBinding(query_variable="activation_summary", arg_name="activation_summary", strategy="FIRST"),
            InputBinding(query_variable="artifact_type", arg_name="artifact_type", strategy="FIRST"),
            # requiere el pequeño cambio en la tool
            InputBinding(query_variable="status_override", arg_name="status_override", strategy="UNIQUE"),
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
        expected_effects=["Delivered answer exists in world and is linked to the session"],
        tags=["final", "deliver"],
    ),
]
