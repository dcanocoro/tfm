from fastapi import FastAPI
from app.utils import auth
from app.utils.config import settings
from app.routes import workflows, auth
from app.user_management.routes import user

app = FastAPI(
    title="AI Orchestrator",
    version="0.1.0",
    description="Microservicio para orquestar workflows de IA",
)

app.include_router(workflows.router, tags=["Workflows"])
app.include_router(auth.router, tags=["Authentication"])
app.include_router(user.router, tags=["Users"])

@app.get("/health")
def healthcheck():
    return {"status": "ok"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.PORT, reload=True)
