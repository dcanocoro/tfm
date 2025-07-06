from typing import Any, Dict
from datetime import datetime
from pydantic import BaseModel

class InteractionOut(BaseModel):
    id: int
    timestamp: datetime
    input: str
    output: str
    metadata: Dict[str, Any]

    class Config:
        orm_mode = True