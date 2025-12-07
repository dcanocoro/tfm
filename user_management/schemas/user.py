from typing import Any, Dict, Optional
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field

# ---------- Shared ----------
class UserBase(BaseModel):
    username: str
    email:    EmailStr
    language: str = "en"

class UserPreferences(BaseModel):
    preferences: Dict[str, Any] = Field(default_factory=dict)

class UserState(BaseModel):
    state: Dict[str, Any] = Field(default_factory=dict)

# ---------- Login ----------
class UserLogin(BaseModel):
    username: str
    password: str = Field(min_length=8)

# ---------- Read ----------
class UserOut(UserBase, UserPreferences, UserState):
    id: int
    created_at: datetime
    updated_at: datetime

    class Config:
        orm_mode = True

# ---------- Create ----------
class UserCreate(UserBase):
    password: str = Field(min_length=8)

# ---------- Update ----------
class UserUpdate(UserPreferences, UserState):
    language: Optional[str] = None
    password: Optional[str] = Field(default=None, min_length=8)