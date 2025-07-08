from openai import AsyncOpenAI
from app.utils.config import settings
from app.utils.logging import get_logger

client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
logger = get_logger(__name__)

async def chat_completion(messages: list, tools: list):
    logger.info("Calling OpenAI chat completion")
    resp = await client.chat.completions.create(
        model="gpt-4o-mini",  # or gpt-4o
        messages=messages,
        tools=tools,
        tool_choice="auto",
        temperature=0.3,
    )
    logger.info("OpenAI chat completion finished")
    return resp
