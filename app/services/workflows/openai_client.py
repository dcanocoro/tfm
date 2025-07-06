import openai, os
from app.utils.config import settings

openai.api_key = settings.OPENAI_API_KEY

async def chat_completion(messages: list, tools: list):
    return await openai.ChatCompletion.acreate(
        model="gpt-4o-mini",  # or gpt-4o
        messages=messages,
        tools=tools,
        tool_choice="auto",
        temperature=0.3,
    )
