from app.services.agents.llm_client import LLMClient

response = LLMClient().chat(messages=[{"user": "¿Quién es el presidente de Estados Unidos?"}])

print(response)