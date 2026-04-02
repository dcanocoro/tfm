from app.agent.symbolic.epistemic.registry import EvidenceStatus, HypothesisStatus, QuestionStatus
from app.agent.symbolic.knowledge_model.schema import (
    EpistemicEffectSpec,
    EpistemicPrecondition,
    GraphTemplate,
    InputBinding,
    LiftingRule,
    OperatorSpec,
)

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
