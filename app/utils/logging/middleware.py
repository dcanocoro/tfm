from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from .logger import get_logger

logger = get_logger("request")

class LoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        logger.info("request", method=request.method, path=request.url.path)
        response = await call_next(request)
        logger.info("response", status_code=response.status_code)
        return response
