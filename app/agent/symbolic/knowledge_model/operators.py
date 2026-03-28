from app.agent.symbolic.epistemic.registry import EvidenceStatus, HypothesisStatus, QuestionStatus
from app.agent.symbolic.knowledge_model.schema import (
    ControlFact,
    EpistemicEffectSpec,
    EpistemicPrecondition,
    GraphTemplate,
    InputBinding,
    LiftingRule,
    OperatorSpec,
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
        description="Run a focused entity-centric web search when a named entity is identifiable in the user message.",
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
              { ?g ex:focusEntity ?entity . } UNION { ?g ex:focusTicker ?entity . }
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
        description="Query internal database for P&L income statement data for a known ticker.",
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
        inputs=[InputBinding(query_variable="symbol", arg_name="symbol", strategy="UNIQUE")],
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
        expected_effects=["P&L income statement data available in working set"],
        tags=["db", "retrieve", "structured", "income", "financials"],
    ),
    OperatorSpec(
        id="QueryBalanceSheet",
        description="Query internal database for balance sheet data for a known ticker.",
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
        inputs=[InputBinding(query_variable="symbol", arg_name="symbol", strategy="UNIQUE")],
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
        expected_effects=["Balance sheet data available in working set"],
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
            session_link_predicate="ex:hasAnswer",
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


DELIBERATIVE_OPERATORS = [
    OperatorSpec(
        id="FormulateHypothesis",
        description="Create a provisional hypothesis for an open epistemic question.",
        tool_name="formulate_hypothesis_epistemic",
        precondition="",
        precondition_kind="epistemic",
        epistemic_preconditions=[
            EpistemicPrecondition(concept_type="EpistemicQuestion", status=QuestionStatus.OPEN.value),
            EpistemicPrecondition(concept_type="EpistemicQuestion", relation="fin:addressedBy", negated=True),
        ],
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?question_uri ?question_text WHERE {
              ?question_uri a fin:EpistemicQuestion ;
                            fin:status "Open" ;
                            fin:content ?question_text .
              FILTER NOT EXISTS { ?question_uri fin:addressedBy ?h }
            } LIMIT 1
        """,
        argument_query_target="workbench",
        inputs=[
            InputBinding(query_variable="question_uri", arg_name="question_uri", strategy="UNIQUE"),
            InputBinding(query_variable="question_text", arg_name="question_text", strategy="UNIQUE"),
        ],
        output_template=GraphTemplate(root_class="fin:EpistemicHypothesis"),
        epistemic_effects=[
            EpistemicEffectSpec(action="create", concept_type="EpistemicHypothesis", h_contribution=-1.0),
            EpistemicEffectSpec(action="link", predicate="fin:addressedBy", h_contribution=-3.0),
        ],
        expected_h_delta=-4.0,
        output_contract="epistemic",
        tool_binding_source="concept_graph",
        merge_policy="workbench",
    ),
    OperatorSpec(
        id="GatherEvidence",
        description="Acquire external evidence for the current hypothesis.",
        tool_name="gather_evidence_epistemic",
        precondition="",
        precondition_kind="epistemic",
        epistemic_preconditions=[EpistemicPrecondition(concept_type="EpistemicHypothesis", status=HypothesisStatus.OPEN.value)],
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?question_uri ?question_text ?hypothesis_uri ?hypothesis_text WHERE {
              ?question_uri a fin:EpistemicQuestion ;
                            fin:content ?question_text ;
                            fin:addressedBy ?hypothesis_uri .
              ?hypothesis_uri a fin:EpistemicHypothesis ;
                              fin:content ?hypothesis_text ;
                              fin:status "Open" .
              FILTER NOT EXISTS { ?hypothesis_uri fin:supportedBy ?e }
            } LIMIT 1
        """,
        argument_query_target="workbench",
        inputs=[
            InputBinding(query_variable="question_uri", arg_name="question_uri", strategy="UNIQUE"),
            InputBinding(query_variable="question_text", arg_name="question_text", strategy="UNIQUE"),
            InputBinding(query_variable="hypothesis_uri", arg_name="hypothesis_uri", strategy="UNIQUE"),
            InputBinding(query_variable="hypothesis_text", arg_name="hypothesis_text", strategy="UNIQUE"),
        ],
        output_template=GraphTemplate(root_class="fin:EpistemicEvidence"),
        epistemic_effects=[EpistemicEffectSpec(action="create", concept_type="EpistemicEvidence", h_contribution=-1.0)],
        expected_h_delta=-1.0,
        output_contract="epistemic",
        tool_binding_source="concept_graph",
        merge_policy="workbench",
    ),
    OperatorSpec(
        id="EvaluateEvidence",
        description="Assess raw evidence and attach it to a hypothesis.",
        tool_name="evaluate_evidence_epistemic",
        precondition="",
        precondition_kind="epistemic",
        epistemic_preconditions=[EpistemicPrecondition(concept_type="EpistemicEvidence", status=EvidenceStatus.RAW.value)],
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?question_uri ?question_text ?hypothesis_uri ?hypothesis_text ?evidence_uri ?evidence_content ?evidence_source WHERE {
              ?question_uri a fin:EpistemicQuestion ;
                            fin:content ?question_text ;
                            fin:addressedBy ?hypothesis_uri .
              ?hypothesis_uri a fin:EpistemicHypothesis ;
                              fin:content ?hypothesis_text ;
                              fin:status "Open" .
              ?evidence_uri a fin:EpistemicEvidence ;
                            fin:content ?evidence_content ;
                            fin:status "Raw" .
              OPTIONAL { ?evidence_uri fin:sourceUrl ?evidence_source }
            } LIMIT 1
        """,
        argument_query_target="workbench",
        inputs=[
            InputBinding(query_variable="question_uri", arg_name="question_uri", strategy="UNIQUE"),
            InputBinding(query_variable="question_text", arg_name="question_text", strategy="UNIQUE"),
            InputBinding(query_variable="hypothesis_uri", arg_name="hypothesis_uri", strategy="UNIQUE"),
            InputBinding(query_variable="hypothesis_text", arg_name="hypothesis_text", strategy="UNIQUE"),
            InputBinding(query_variable="evidence_uri", arg_name="evidence_uri", strategy="UNIQUE"),
            InputBinding(query_variable="evidence_content", arg_name="evidence_content", strategy="UNIQUE"),
            InputBinding(query_variable="evidence_source", arg_name="evidence_source", strategy="FIRST"),
        ],
        output_template=GraphTemplate(root_class="fin:EpistemicEvidence"),
        epistemic_effects=[
            EpistemicEffectSpec(action="transition", concept_type="EpistemicEvidence", expected_status_change=EvidenceStatus.LINKED.value, h_contribution=-1.0),
            EpistemicEffectSpec(action="transition", concept_type="EpistemicHypothesis", expected_status_change=HypothesisStatus.SUPPORTED.value, h_contribution=-3.0),
        ],
        expected_h_delta=-4.0,
        output_contract="epistemic",
        tool_binding_source="concept_graph",
        merge_policy="workbench",
    ),
    OperatorSpec(
        id="ConstructWarrant",
        description="Make the evidential inference explicit and close the question.",
        tool_name="construct_warrant_epistemic",
        precondition="",
        precondition_kind="epistemic",
        epistemic_preconditions=[
            EpistemicPrecondition(concept_type="EpistemicHypothesis", status=HypothesisStatus.SUPPORTED.value),
            EpistemicPrecondition(concept_type="EpistemicQuestion", status=QuestionStatus.OPEN.value),
        ],
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?question_uri ?question_text ?hypothesis_uri ?hypothesis_text ?evidence_uri ?evidence_content WHERE {
              ?question_uri a fin:EpistemicQuestion ;
                            fin:content ?question_text ;
                            fin:addressedBy ?hypothesis_uri .
              ?hypothesis_uri a fin:EpistemicHypothesis ;
                              fin:content ?hypothesis_text ;
                              fin:status "Supported" ;
                              fin:supportedBy ?evidence_uri .
              ?evidence_uri a fin:EpistemicEvidence ;
                            fin:content ?evidence_content ;
                            fin:status "Linked" .
              FILTER NOT EXISTS {
                ?w a fin:EpistemicWarrant ;
                   fin:connectsEvidence ?evidence_uri ;
                   fin:connectsHypothesis ?hypothesis_uri .
              }
            } LIMIT 1
        """,
        argument_query_target="workbench",
        inputs=[
            InputBinding(query_variable="question_uri", arg_name="question_uri", strategy="UNIQUE"),
            InputBinding(query_variable="question_text", arg_name="question_text", strategy="UNIQUE"),
            InputBinding(query_variable="hypothesis_uri", arg_name="hypothesis_uri", strategy="UNIQUE"),
            InputBinding(query_variable="hypothesis_text", arg_name="hypothesis_text", strategy="UNIQUE"),
            InputBinding(query_variable="evidence_uri", arg_name="evidence_uri", strategy="UNIQUE"),
            InputBinding(query_variable="evidence_content", arg_name="evidence_content", strategy="UNIQUE"),
        ],
        output_template=GraphTemplate(root_class="fin:EpistemicWarrant"),
        epistemic_effects=[
            EpistemicEffectSpec(action="create", concept_type="EpistemicWarrant", h_contribution=-1.0),
            EpistemicEffectSpec(action="transition", concept_type="EpistemicQuestion", expected_status_change=QuestionStatus.ANSWERED.value, h_contribution=-5.0),
        ],
        expected_h_delta=-6.0,
        output_contract="epistemic",
        tool_binding_source="concept_graph",
        merge_policy="workbench",
    ),
    OperatorSpec(
        id="CommitAnswer",
        description="Commit the final answer once epistemic sufficiency holds.",
        tool_name="commit_answer_epistemic",
        precondition="",
        precondition_kind="epistemic",
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?q_text ?h_text ?e_content ?e_source WHERE {
              ?q a fin:EpistemicQuestion ; fin:content ?q_text ; fin:status "Answered" ; fin:answeredBy ?h .
              ?h a fin:EpistemicHypothesis ; fin:content ?h_text ; fin:supportedBy ?e .
              ?e a fin:EpistemicEvidence ; fin:content ?e_content .
              OPTIONAL { ?e fin:sourceUrl ?e_source }
            }
        """,
        argument_query_target="workbench",
        inputs=[
            InputBinding(query_variable="q_text", arg_name="question_texts", strategy="ALL"),
            InputBinding(query_variable="h_text", arg_name="hypothesis_texts", strategy="ALL"),
            InputBinding(query_variable="e_content", arg_name="evidence_contents", strategy="ALL"),
            InputBinding(query_variable="e_source", arg_name="evidence_sources", strategy="ALL"),
        ],
        output_template=GraphTemplate(root_class="fin:AgentResponse"),
        epistemic_effects=[EpistemicEffectSpec(action="create", concept_type="AgentResponse", h_contribution=0.0)],
        expected_h_delta=0.0,
        output_contract="epistemic",
        tool_binding_source="concept_graph",
        merge_policy="world",
        sufficiency_required=True,
    ),
]
