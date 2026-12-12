"""Dependencies FastAPI para auth/scopes/evento atual."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import InvalidTokenError, decode_token
from app.core.models import User
from app.db.session import get_session

bearer_scheme = HTTPBearer(auto_error=False)


async def get_access_token_payload(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> dict[str, Any]:
    """Decodifica o Bearer access token uma única vez por request (cacheado pelo DI do FastAPI)."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token não fornecido",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_token(credentials.credentials)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido ou expirado",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if payload.get("type") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Tipo de token inesperado")

    return payload


async def get_current_user(
    payload: Annotated[dict[str, Any], Depends(get_access_token_payload)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> User:
    sub = payload.get("sub")
    if not sub:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token sem subject")
    try:
        user_id = int(sub)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="subject inválido") from exc

    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuário inexistente ou inativo")

    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_scopes(*required: str) -> Callable[..., Coroutine[Any, Any, User]]:
    """Dependency factory: garante que o usuário possui todos os scopes listados.

    Superuser bypassa. Permite também acesso de leitura (`<mod>:read`) quando o token
    possui `<mod>:write`.
    """

    async def _checker(
        user: CurrentUser,
        payload: Annotated[dict[str, Any], Depends(get_access_token_payload)],
    ) -> User:
        if user.is_superuser:
            return user
        raw_scopes = payload.get("scopes", [])
        scopes: set[str] = {str(s) for s in raw_scopes} if isinstance(raw_scopes, list) else set()
        # Quem tem <mod>:write implicitamente pode <mod>:read
        for scope in list(scopes):
            if scope.endswith(":write"):
                scopes.add(f"{scope.removesuffix(':write')}:read")
        missing = set(required) - scopes
        if missing:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Scopes insuficientes: faltando {sorted(missing)}",
            )
        return user

    return _checker


async def get_evento_atual_id(
    x_evento_id: Annotated[int | None, Header(alias="X-Evento-Id")] = None,
) -> int | None:
    """Lê o header X-Evento-Id enviado pelo frontend a cada request."""
    return x_evento_id


EventoAtualId = Annotated[int | None, Depends(get_evento_atual_id)]


async def require_admin_or_responsavel(
    evento_id: int,
    user: CurrentUser,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> User:
    from app.core.models import Evento
    from app.core.services import UserService

    evento = await session.get(Evento, evento_id)
    if evento is None:
        raise HTTPException(status_code=404, detail="Evento não encontrado")

    if user.is_superuser or evento.responsavel_geral_id == user.id:
        return user

    scopes = await UserService.get_scopes(session, user.id)
    if "admin:write" in scopes or "core:write" in scopes:
        return user

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Acesso negado: requer admin ou responsável pelo evento",
    )
