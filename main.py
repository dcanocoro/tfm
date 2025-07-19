from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Import routers
from app.routes import workflows
from app.user_management.routes import user
from app.services.agents.endpoint import router as agent_router

# Import util
from app.utils.config import settings
from app.utils.logging import init_logging, get_logger, LoggingMiddleware

# Import database-related components
from app.db.base import Base  # Your declarative base
from app.db.session import engine  # Your database engine

# Import all models here so that Base has them registered
from app.user_management.models.user import User  # noqa
from app.user_management.models.interaction import InteractionLog  # noqa


init_logging()
logger = get_logger(__name__)


def create_db_and_tables():
    Base.metadata.create_all(bind=engine)


app = FastAPI(
    title="AI Orchestrator",
    version="0.1.0",
    description="Microservicio para orquestar workflows de IA",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(LoggingMiddleware)

app.include_router(workflows.router, tags=["Workflows"])
app.include_router(user.router, tags=["Users"])
app.include_router(agent_router)

@app.on_event("startup")
def on_startup():
    create_db_and_tables()
    logger.info("Application startup")

@app.get("/health")
def healthcheck():
    logger.info("Health check")
    return {"status": "ok"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=settings.PORT, reload=True)
