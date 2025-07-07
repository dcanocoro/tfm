from openai import AsyncOpenAI
from app.utils.config import settings

client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)

async def chat_completion(messages: list, tools: list):
    return await client.chat.completions.create(
        model="gpt-4o-mini",  # or gpt-4o
        messages=messages,
        tools=tools,
        tool_choice="auto",
        temperature=0.3,
    )
