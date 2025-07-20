import time
import json
import hashlib
from typing import List, Dict, Any, Optional
from openai import OpenAI
from app.utils.config import settings  # ajusta el path si es necesario


class LLMClient:
    def __init__(self, api_key: Optional[str] = None, model: str = "gpt-4o-mini", temperature: float = 0, timeout: int = 30):
        self.client = OpenAI(api_key=settings.OPENAI_API_KEY, timeout=timeout)

        self.model = model
        self.temperature = temperature

    def chat(self, messages: List[Dict[str, str]], functions: Optional[List[Dict[str, Any]]] = None,
             function_call: str = "auto") -> Dict[str, Any]:
        start = time.time()
        resp = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=self.temperature,
            functions=functions,
            function_call=function_call if functions else None,
        )
        latency = time.time() - start
        choice = resp.choices[0]
        return {
            "raw": resp,
            "message": choice.message,
            "latency": latency,
            "usage": getattr(resp, 'usage', None)
        }

    @staticmethod
    def hash_prompt(messages: List[Dict[str, str]]) -> str:
        return hashlib.md5(json.dumps(messages, ensure_ascii=False).encode()).hexdigest()[:12]