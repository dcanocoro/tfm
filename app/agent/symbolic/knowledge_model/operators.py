from app.agent.symbolic.epistemic.registry import AssumptionStatus, ConflictStatus
from app.agent.symbolic.knowledge_model.schema import (
    EpistemicEffectSpec,
    EpistemicPrecondition,
    GraphTemplate,
    InputBinding,
    OperatorSpec,
)

DELIBERATIVE_OPERATORS = [
    OperatorSpec(
        id="Frame",
        description="Frame the latest user message into an epistemic question, subquestions, hypotheses, and assumptions.",
        tool_name="frame_question",
        precondition_kind="sparql",
        precondition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {
              ?ctx a fin:DeliberativeContext ; ex:latestUserMessage ?m .
              ?m ex:text ?text .
              FILTER NOT EXISTS {
                ?q a fin:EpistemicQuestion .
                FILTER NOT EXISTS { ?q a fin:EpistemicSubQuestion }
              }
            }
        """,
        argument_query="""
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?user_input WHERE {
              ?m a <http://fin-agent.org/ontology/UserMessage> ;
                 ex:text ?user_input ;
                 <http://fin-agent.org/ontology/createdAt> ?created_at .
            }
            ORDER BY DESC(?created_at)
            LIMIT 1
        """,
        argument_query_target="workbench",
        inputs=[InputBinding(query_variable="user_input", arg_name="user_input", strategy="UNIQUE")],
        output_template=GraphTemplate(root_class="fin:EpistemicQuestion"),
        epistemic_effects=[
            EpistemicEffectSpec(action="create", concept_type="EpistemicQuestion", h_contribution=5.0),
            EpistemicEffectSpec(action="create", concept_type="EpistemicSubQuestion", h_contribution=2.0),
            EpistemicEffectSpec(action="create", concept_type="EpistemicHypothesis", h_contribution=1.0),
        ],
        expected_h_delta=6.0,
        output_contract="epistemic",
        merge_policy="workbench",
    ),
    OperatorSpec(
        id="Probe",
        description="Acquire assessed evidence for the highest-priority open target with insufficient coverage.",
        tool_name="probe_target",
        precondition_kind="sparql",
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            ASK {
              {
                ?target a fin:EpistemicSubQuestion .
              }
              UNION
              {
                ?target a fin:EpistemicHypothesis .
              }
              OPTIONAL { ?target fin:coverageDelta ?coverage }
              OPTIONAL { ?target ex:priority ?priority }
              ?target fin:status ?status .
              FILTER(STR(?status) IN ("Open", "PartiallyAnswered", "Uncertain"))
              FILTER(COALESCE(xsd:decimal(?coverage), 0.0) < 0.7)
            }
        """,
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            SELECT ?target_uri ?target_text ?target_type ?coverage_current WHERE {
              {
                ?target_uri a fin:EpistemicSubQuestion ;
                            fin:content ?target_text ;
                            fin:status ?status .
                BIND("EpistemicSubQuestion" AS ?target_type)
                BIND(0 AS ?target_rank)
              }
              UNION
              {
                ?target_uri a fin:EpistemicHypothesis ;
                            fin:content ?target_text ;
                            fin:status ?status .
                BIND("EpistemicHypothesis" AS ?target_type)
                BIND(1 AS ?target_rank)
              }
              OPTIONAL { ?target_uri fin:coverageDelta ?coverage_current }
              OPTIONAL { ?target_uri ex:priority ?priority }
              FILTER(STR(?status) IN ("Open", "PartiallyAnswered", "Uncertain"))
              FILTER(COALESCE(xsd:decimal(?coverage_current), 0.0) < 0.7)
            }
            ORDER BY ASC(?target_rank) DESC(COALESCE(xsd:decimal(?priority), 0.0)) ASC(COALESCE(xsd:decimal(?coverage_current), 0.0)) ?target_uri
            LIMIT 1
        """,
        argument_query_target="workbench",
        inputs=[
            InputBinding(query_variable="target_uri", arg_name="target_uri", strategy="UNIQUE"),
            InputBinding(query_variable="target_text", arg_name="target_text", strategy="UNIQUE"),
            InputBinding(query_variable="target_type", arg_name="target_type", strategy="UNIQUE"),
            InputBinding(query_variable="coverage_current", arg_name="coverage_current", strategy="FIRST"),
        ],
        output_template=GraphTemplate(root_class="fin:EpistemicEvidence"),
        epistemic_effects=[
            EpistemicEffectSpec(action="create", concept_type="EpistemicEvidence", h_contribution=-1.0),
            EpistemicEffectSpec(action="transition", concept_type="EpistemicSubQuestion", h_contribution=-1.0),
            EpistemicEffectSpec(action="transition", concept_type="EpistemicHypothesis", h_contribution=-1.0),
        ],
        expected_h_delta=-2.0,
        output_contract="epistemic",
        merge_policy="workbench",
    ),
    OperatorSpec(
        id="Synthesize",
        description="Synthesize evidence into confidence updates, warrants, gaps, and conflicts.",
        tool_name="synthesize_state",
        precondition_kind="sparql",
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {
              ?q a fin:EpistemicQuestion ; fin:status ?q_status .
              FILTER(STR(?q_status) IN ("Open", "PartiallyAnswered"))
              FILTER NOT EXISTS { ?q a fin:EpistemicSubQuestion }
              ?h a fin:EpistemicHypothesis .
              {
                ?h fin:supportedBy ?e .
              }
              UNION
              {
                ?h fin:contradictedBy ?e .
              }
            }
        """,
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?question_uri WHERE {
              ?question_uri a fin:EpistemicQuestion ;
                            fin:status ?status .
              FILTER(STR(?status) IN ("Open", "PartiallyAnswered"))
              FILTER NOT EXISTS { ?question_uri a fin:EpistemicSubQuestion }
            }
            LIMIT 1
        """,
        argument_query_target="workbench",
        inputs=[InputBinding(query_variable="question_uri", arg_name="question_uri", strategy="UNIQUE")],
        output_template=GraphTemplate(root_class="fin:EpistemicWarrant"),
        epistemic_effects=[
            EpistemicEffectSpec(action="create", concept_type="EpistemicWarrant", h_contribution=-1.0),
            EpistemicEffectSpec(action="create", concept_type="EpistemicGap", h_contribution=2.0),
            EpistemicEffectSpec(action="create", concept_type="EpistemicConflict", h_contribution=3.0),
            EpistemicEffectSpec(action="transition", concept_type="EpistemicHypothesis", h_contribution=-1.0),
        ],
        expected_h_delta=-1.0,
        output_contract="epistemic",
        merge_policy="workbench",
    ),
    OperatorSpec(
        id="Reconsider",
        description="Retract or challenge unstable claims when conflicts or challenged assumptions demand it.",
        tool_name="reconsider_state",
        precondition="",
        precondition_kind="epistemic",
        precondition_mode="any",
        epistemic_preconditions=[
            EpistemicPrecondition(concept_type="EpistemicConflict", status=ConflictStatus.ACTIVE.value),
            EpistemicPrecondition(concept_type="EpistemicAssumption", status=AssumptionStatus.CHALLENGED.value),
            EpistemicPrecondition(concept_type="EpistemicHypothesis", relation="fin:contradictedBy"),
        ],
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?conflict_uri WHERE {
              {
                ?conflict_uri a fin:EpistemicConflict ; fin:status "Active" .
              }
              UNION
              {
                ?conflict_uri a fin:EpistemicAssumption ; fin:status "Challenged" .
              }
              UNION
              {
                ?conflict_uri a fin:EpistemicHypothesis ; fin:contradictedBy ?e .
              }
            }
            LIMIT 1
        """,
        argument_query_target="workbench",
        inputs=[InputBinding(query_variable="conflict_uri", arg_name="conflict_uri", strategy="UNIQUE")],
        output_template=GraphTemplate(root_class="fin:EpistemicConflict"),
        epistemic_effects=[
            EpistemicEffectSpec(action="transition", concept_type="EpistemicHypothesis", h_contribution=1.0),
            EpistemicEffectSpec(action="transition", concept_type="EpistemicConflict", h_contribution=-2.0),
        ],
        expected_h_delta=-3.0,
        output_contract="epistemic",
        merge_policy="workbench",
    ),
    OperatorSpec(
        id="CommitAnswer",
        description="Commit the final answer once epistemic sufficiency holds.",
        tool_name="commit_answer",
        precondition_kind="sparql",
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {
              ?q a fin:EpistemicQuestion ; fin:status "Answered" .
              FILTER NOT EXISTS { ?q a fin:EpistemicSubQuestion }
            }
        """,
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?question_uri WHERE {
              ?question_uri a fin:EpistemicQuestion ; fin:status "Answered" .
              FILTER NOT EXISTS { ?question_uri a fin:EpistemicSubQuestion }
            }
            LIMIT 1
        """,
        argument_query_target="workbench",
        inputs=[InputBinding(query_variable="question_uri", arg_name="question_uri", strategy="UNIQUE")],
        output_template=GraphTemplate(root_class="fin:AgentResponse"),
        epistemic_effects=[EpistemicEffectSpec(action="create", concept_type="AgentResponse", h_contribution=0.0)],
        expected_h_delta=0.0,
        output_contract="epistemic",
        merge_policy="world",
        sufficiency_required=True,
    ),
]
