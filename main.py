from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from baseline_b1.endpoint import router as baseline_b1_router
from app.routes.endpoint import router as agent_router
from app.utils.config import settings
from app.utils.logging import LoggingMiddleware, get_logger, init_logging

init_logging()
logger = get_logger(__name__)

app = FastAPI(
    title="Neuro-Symbolic Deliberative Engine",
    version="0.1.0",
    description="API mínima para el flujo deliberativo neuro-simbólico del TFM.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(LoggingMiddleware)
app.include_router(agent_router)
app.include_router(baseline_b1_router)


@app.on_event("startup")
def on_startup():
    logger.info("application_startup")


@app.get("/health")
def healthcheck():
    logger.info("health_check")
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=settings.PORT, reload=True)
