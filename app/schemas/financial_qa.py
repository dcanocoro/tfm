from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter()

class QARequest(BaseModel):
    symbol: str = Field(..., example="TEF")
    question: str = Field(..., example="¿Cómo le fue a Telefónica el año pasado?")
    user_id: str | None = None

class QAResponse(BaseModel):
    answer: str
