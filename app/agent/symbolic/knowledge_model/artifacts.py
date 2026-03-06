from app.agent.symbolic.knowledge_model.schema import ArtifactSpec, ArtifactSectionSpec

ARTIFACT_SPECS = {
    "WebGroundedAnswer": ArtifactSpec(
        id="WebGroundedAnswer",
        description="Answer the user grounded on retrieved data from web and/or internal DB.",
        sections=[
            ArtifactSectionSpec(
                id="retrieval",
                label="Data retrieval",
                required=True,
                completion_condition="""
                    PREFIX fin: <http://fin-agent.org/ontology/>
                    PREFIX ex:  <http://fin-agent.org/memory/>
                    ASK {
                      ?ctx a fin:DeliberativeContext ;
                           ex:retrievalReady true .
                    }
                """,
            ),
            ArtifactSectionSpec(
                id="income_data",
                label="Income statement data",
                required=False,
                completion_condition="""
                    PREFIX ex: <http://fin-agent.org/memory/>
                    ASK {
                      ?ctx a <http://fin-agent.org/ontology/DeliberativeContext> ;
                           ex:incomeStatementReady true .
                    }
                """,
            ),
            ArtifactSectionSpec(
                id="balance_data",
                label="Balance sheet data",
                required=False,
                completion_condition="""
                    PREFIX ex: <http://fin-agent.org/memory/>
                    ASK {
                      ?ctx a <http://fin-agent.org/ontology/DeliberativeContext> ;
                           ex:balanceSheetReady true .
                    }
                """,
            ),
            ArtifactSectionSpec(
                id="final",
                label="Final answer",
                required=True,
                completion_condition="""
                    PREFIX fin: <http://fin-agent.org/ontology/>
                    PREFIX ex:  <http://fin-agent.org/memory/>
                    ASK {
                      ?s a ex:Session ; ex:hasAnswer ?a .
                      ?a a fin:AgentResponse ;
                         fin:answerStatus ?status .
                      FILTER(STR(?status) = "Delivered")
                    }
                """,
            ),
        ],
        completion_condition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex:  <http://fin-agent.org/memory/>
            ASK {
              ?s a ex:Session ; ex:hasAnswer ?a .
              ?a a fin:AgentResponse ;
                 fin:answerStatus ?status .
              FILTER(STR(?status) = "Delivered")
            }
        """,
        result_query="""
            PREFIX ex:  <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?answer WHERE {
              ?s a ex:Session ; ex:hasAnswer ?a .
              ?a a fin:AgentResponse ;
                 fin:answerContent ?answer .
            } LIMIT 1
        """,
        metadata={"max_depth_hint": 6, "response_type": "DirectAnswer"},
    )
}
