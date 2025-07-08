from fastapi import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from .logger import get_logger

logger = get_logger("request")


class LoggingMiddleware:
    """
    ASGI middleware for logging requests and responses.
    This implementation is compatible with streaming responses.
    """

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        logger.info("request", method=request.method, path=request.url.path)

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                logger.info("response", status_code=message["status"])
            await send(message)

        await self.app(scope, receive, send_wrapper)
