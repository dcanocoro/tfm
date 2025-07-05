# FastAPI AI Orchestrator Template

Este proyecto contiene un esqueleto minimalista basado en **FastAPI** para construir un microservicio de orquestación de workflows de Inteligencia Artificial.

## Estructura

```
app/
  core/          # Configuración, auth, utilidades
  routes/        # Controladores / routers
  services/      # Lógica de dominio
    workflows/   # Strategy pattern para cada workflow
  repositories/  # Capa de persistencia (placeholder)
  schemas/       # Modelos Pydantic (DTOs)
```

## Puesta en marcha rápida

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```
