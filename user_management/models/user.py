from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, JSON
from sqlalchemy.orm import relationship

from app.db.base import Base

class User(Base):
    __tablename__ = "users"

    id           = Column(Integer, primary_key=True, index=True)
    username     = Column(String, unique=True, nullable=False, index=True)
    email        = Column(String, unique=True, nullable=False, index=True)
    hashed_password = Column(String, nullable=False)

    language     = Column(String, default="en")
    preferences  = Column(JSON,  default=dict)   # e.g. {"risk": "low"}
    state        = Column(JSON,  default=dict)   # dynamic working memory

    created_at   = Column(DateTime, default=datetime.utcnow)
    updated_at   = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    interactions = relationship("InteractionLog", back_populates="user")