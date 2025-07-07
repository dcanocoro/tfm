from fastapi import FastAPI
from app.utils.config import settings
from app.routes import workflows, auth
from app.user_management.routes import user

# Import database-related components
from app.db.base import Base  # Your declarative base
from app.db.session import engine  # Your database engine

# Import all models here so that Base has them registered
from app.user_management.models.user import User  # noqa
from app.user_management.models.interaction import InteractionLog  # noqa


def create_db_and_tables():
    Base.metadata.create_all(bind=engine)


app = FastAPI(
    title="AI Orchestrator",
    version="0.1.0",
    description="Microservicio para orquestar workflows de IA",
)

app.include_router(workflows.router, tags=["Workflows"])
app.include_router(auth.router, tags=["Authentication"])
app.include_router(user.router, tags=["Users"])

@app.on_event("startup")
def on_startup():
    create_db_and_tables()

@app.get("/health")
def healthcheck():
    return {"status": "ok"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=settings.PORT, reload=True)
