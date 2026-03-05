from app.agent.symbolic.knowledge_model.schema import ArtifactSpec, ArtifactSectionSpec

ARTIFACT_SPECS = {
    "WebGroundedAnswer": ArtifactSpec(
        id="WebGroundedAnswer",
        description="Answer the user after a minimal web search.",
        sections=[
            ArtifactSectionSpec(
                id="search",
                label="Web search",
                required=True,
                completion_condition="""
                    PREFIX fin: <http://fin-agent.org/ontology/>
                    PREFIX ex:  <http://fin-agent.org/memory/>
                    ASK {
                      ?ctx a fin:DeliberativeContext ;
                           ex:searchResultsReady true .
                    }
                """,
            ),
            ArtifactSectionSpec(
                id="draft",
                label="Draft answer",
                required=True,
                completion_condition="""
                    PREFIX fin: <http://fin-agent.org/ontology/>
                    PREFIX ex:  <http://fin-agent.org/memory/>
                    ASK {
                      ?ctx a fin:DeliberativeContext ;
                           ex:draftReady true .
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
