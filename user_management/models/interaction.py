from datetime import datetime
from sqlalchemy import Column, Integer, ForeignKey, DateTime, Text, JSON
from sqlalchemy.orm import relationship

from app.db.base import Base

class InteractionLog(Base):
    __tablename__ = "interactions"

    id        = Column(Integer, primary_key=True, index=True)
    user_id   = Column(Integer, ForeignKey("users.id"), nullable=False)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)

    user_input = Column(Text,  nullable=False)
    output    = Column(Text,  nullable=False)
    meta_data  = Column(JSON,  default=dict)

    user      = relationship("User", back_populates="interactions")