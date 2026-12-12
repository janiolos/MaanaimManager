"""Middleware ASGI puro de auditoria - registra requests relevantes em core_auditlog."""

from __future__ import annotations

import logging

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.auth.jwt import InvalidTokenError, decode_token
from app.core.models import AuditLog
from app.db.session import async_session_factory

logger = logging.getLogger("maanaim.audit")

_IGNORED_PREFIXES = ("/docs", "/openapi", "/redoc", "/static", "/media")
_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _header_value(scope: Scope, name: bytes) -> str:
    for key, val in scope.get("headers", []):
        if key.lower() == name:
            return str(val.decode("latin-1"))
    return ""


def _client_ip(scope: Scope) -> str | None:
    fwd = _header_value(scope, b"x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    client = scope.get("client")
    if client:
        return str(client[0])
    return None


class AuditLogMiddleware:
    """Registra operações mutantes e erros HTTP (4xx/5xx) em core_auditlog sem bloquear streaming."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path: str = scope.get("path", "")
        method: str = scope.get("method", "")
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
            await send(message)

        await self.app(scope, receive, send_wrapper)

        if path.startswith(_IGNORED_PREFIXES) or "health" in path:
            return
        if method not in _MUTATING_METHODS and status_code < 400:
            return

        try:
            user_id: int | None = None
            auth = _header_value(scope, b"authorization")
            if auth.lower().startswith("bearer "):
                try:
                    payload = decode_token(auth[7:])
                    if payload.get("type") == "access":
                        user_id = int(payload.get("sub", 0)) or None
                except (InvalidTokenError, ValueError):
                    pass

            route = scope.get("route")
            view_name = getattr(route, "name", "") or ""
            user_agent = _header_value(scope, b"user-agent")[:2048]

            async with async_session_factory() as session:
                record = AuditLog(
                    user_id=user_id,
                    method=method,
                    path=path,
                    view_name=view_name,
                    status_code=status_code,
                    ip_address=_client_ip(scope),
                    user_agent=user_agent,
                )
                session.add(record)
                await session.commit()
        except Exception:
            logger.warning("Falha ao gravar AuditLog para %s %s", method, path, exc_info=True)
