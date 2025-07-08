from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy import create_engine

from app.utils.config import settings

engine = create_engine(settings.LOG_DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()
