from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional

class Message(BaseModel):
    role: str = Field(..., examples=["user", "assistant", "system"])
    content: str

class WorkflowRequest(BaseModel):
    model: str = Field(default="gpt-3.5-turbo")
    messages: List[Message]
    temperature: float = Field(default=0.7, ge=0, le=2)
    max_tokens: int = Field(default=256, ge=1)
