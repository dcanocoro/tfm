from sqlalchemy.orm import sessionmaker
from sqlalchemy import create_engine
from app.utils.config import settings
from app.db.session import SessionLocal

engine = create_engine(settings.DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
