from pydantic import BaseModel


class TokenData(BaseModel):
    """Represents the data encoded within a JWT."""
    username: str | None = None
    id: int