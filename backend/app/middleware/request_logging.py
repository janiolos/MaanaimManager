"""Middleware ASGI puro de logging estruturado e correlação via X-Request-Id."""

from __future__ import annotations

import json
import logging
import time
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger("maanaim.http")


class RequestLoggingMiddleware:
    """Adiciona X-Request-Id na resposta e registra telemetria estruturada em JSON."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path: str = scope.get("path", "")
        method: str = scope.get("method", "")
        request_id = uuid.uuid4().hex[:16]
        start = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            if "health" not in path:
                duration_ms = round((time.perf_counter() - start) * 1000, 2)
                logger.info(
                    json.dumps(
                        {
                            "event": "http_request",
                            "request_id": request_id,
                            "method": method,
                            "path": path,
                            "status": status_code,
                            "duration_ms": duration_ms,
                        },
                        ensure_ascii=False,
                    )
                )
