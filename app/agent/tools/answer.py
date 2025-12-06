from app.agent.llm_client.llm_client import LLMClient

def generate_answer(user_query: str, context: str = "") -> str:
    """
    Generates a final answer for the user based on the context.
    """
    llm = LLMClient()
    messages = [
        {"role": "system", "content": "You are a helpful assistant. Use the provided context to answer the user's query. If the context is empty, try to answer with your own knowledge but mention you checked the context."},
        {"role": "user", "content": f"Context: {context}\n\nQuery: {user_query}"}
    ]
    resp = llm.chat(messages)
    return getattr(resp.get("message"), "content", "") or ""
