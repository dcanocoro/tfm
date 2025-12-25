import sys
import os

# Add project root to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.agent.core.belief import BeliefBase
from app.agent.core.retriever import SemanticRetriever
from app.agent.llm_client.llm_client import LLMClient
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Mock LLM Client for testing
class MockLLMClient:
    def chat(self, messages):
        # Simple mock that returns a SPARQL query based on keywords
        return {
            "content": "SELECT ?p ?n WHERE { user:Alex ex:ownsPortfolio ?p . ?p ex:name ?n }"
        }

def test_retrieval():
    logger.info("Initializing BeliefBase...")
    # Use ontology.ttl
    belief_base = BeliefBase(rdf_source="ontology.ttl")
    
    logger.info("Initializing MockLLMClient...")
    llm_client = MockLLMClient()
    
    logger.info("Initializing SemanticRetriever...")
    retriever = SemanticRetriever(belief_base=belief_base, llm_client=llm_client)
    
    query = "What portfolios does Alex own?"
    logger.info(f"Querying: {query}")
    
    result = retriever.retrieve(query)
    
    logger.info("Result:")
    print(result)

    if "Alex" in result and ("RetirementPortfolio" in result or "GrowthPortfolio" in result):
        logger.info("SUCCESS: Retrieved expected portfolios.")
    else:
        logger.warning("WARNING: Result might not contain expected data, check output.")

if __name__ == "__main__":
    test_retrieval()
