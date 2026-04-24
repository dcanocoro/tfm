from typing import Optional

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=500)
    session_id: Optional[str] = Field(
        None,
        description="Identificador opcional para aislar la memoria TTL de la sesión.",
    )
