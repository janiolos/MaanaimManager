"""Routers do módulo core - eventos, configuração, dashboard."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import NoResultFound
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import CurrentUser, EventoAtualId, require_admin_or_responsavel, require_scopes
from app.core import services
from app.core.models import Evento
from app.core.permissions_router import router as permissions_router
from app.core.schemas import (
    CentroCustoCreate,
    CentroCustoOut,
    CentroCustoUpdate,
    ConfiguracaoEventoOut,
    ConfiguracaoEventoUpdate,
    ConfiguracaoSistemaOut,
    ConfiguracaoSistemaUpdate,
    EventoCreate,
    EventoOut,
    EventoUpdate,
    GroupOut,
    PasswordResetPayload,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.db.session import get_session

router = APIRouter(prefix="/core", tags=["core"])


@router.get("/eventos", response_model=list[EventoOut])
async def eventos_lista(
    current: CurrentUser,
    session: Annotated[AsyncSession, Depends(get_session)],
    apenas_ativos: bool = True,
) -> list[EventoOut]:
    if apenas_ativos:
        events = await services.EventoService.list_ativos(session)
    else:
        from sqlalchemy import select

        from app.core.models import Evento
        stmt = select(Evento).order_by(Evento.data_inicio.desc())
        events = (await session.execute(stmt)).scalars().all()
    return [EventoOut.model_validate(e) for e in events]


@router.post("/eventos", response_model=EventoOut, status_code=201)
async def evento_criar(
    current: Annotated[CurrentUser, Depends(require_scopes("core:write"))],
    payload: EventoCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EventoOut:
    evento = await services.EventoService.create(session, payload)
    return EventoOut.model_validate(evento)


@router.get("/eventos/{evento_id}", response_model=EventoOut)
async def evento_detalhe(
    current: CurrentUser,
    evento_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EventoOut:
    try:
        evento = await services.EventoService.get(session, evento_id)
    except NoResultFound as exc:
        raise HTTPException(status_code=404, detail="Evento não encontrado") from exc
    return EventoOut.model_validate(evento)


@router.patch("/eventos/{evento_id}", response_model=EventoOut)
async def evento_editar(
    current: Annotated[CurrentUser, Depends(require_scopes("core:write"))],
    evento_id: int,
    payload: EventoUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EventoOut:
    try:
        evento = await services.EventoService.get(session, evento_id)
    except NoResultFound as exc:
        raise HTTPException(status_code=404, detail="Evento não encontrado") from exc
    await services.EventoService.update(session, evento, payload)
    return EventoOut.model_validate(evento)


@router.get("/configuracao", response_model=ConfiguracaoSistemaOut)
async def configuracao(
    current: CurrentUser,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ConfiguracaoSistemaOut:
    config = await services.ConfiguracaoService.get_solo(session)
    return ConfiguracaoSistemaOut.model_validate(config)


@router.patch("/configuracao", response_model=ConfiguracaoSistemaOut)
async def configuracao_atualizar(
    current: Annotated[CurrentUser, Depends(require_scopes("admin:write"))],
    payload: ConfiguracaoSistemaUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ConfiguracaoSistemaOut:
    config = await services.ConfiguracaoService.get_solo(session)
    config = await services.ConfiguracaoService.update(session, config, payload.model_dump(exclude_unset=True))
    return ConfiguracaoSistemaOut.model_validate(config)


@router.get("/eventos/{evento_id}/configuracao", response_model=ConfiguracaoEventoOut)
async def evento_configuracao(
    current: CurrentUser,
    evento_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ConfiguracaoEventoOut:
    await require_admin_or_responsavel(evento_id, current, session)
    config = await services.ConfiguracaoEventoService.get_or_create(session, evento_id)
    return ConfiguracaoEventoOut.model_validate(config)


@router.patch("/eventos/{evento_id}/configuracao", response_model=ConfiguracaoEventoOut)
async def evento_configuracao_atualizar(
    current: CurrentUser,
    evento_id: int,
    payload: ConfiguracaoEventoUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ConfiguracaoEventoOut:
    await require_admin_or_responsavel(evento_id, current, session)
    config = await services.ConfiguracaoEventoService.get_or_create(session, evento_id)
    config = await services.ConfiguracaoEventoService.update(session, config, payload.model_dump(exclude_unset=True))
    return ConfiguracaoEventoOut.model_validate(config)


@router.post("/eventos/{evento_id}/encerrar", response_model=EventoOut)
async def evento_encerrar(
    current: CurrentUser,
    evento_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EventoOut:
    await require_admin_or_responsavel(evento_id, current, session)
    try:
        evento = await services.EventoService.get(session, evento_id)
    except NoResultFound as exc:
        raise HTTPException(status_code=404, detail="Evento não encontrado") from exc
    if evento.fechado or evento.status == Evento.ENCERRADO:
        raise HTTPException(status_code=400, detail="Evento já está encerrado")
    try:
        evento = await services.EventoService.encerrar(session, evento, current.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return EventoOut.model_validate(evento)


@router.get("/evento-atual", response_model=EventoOut)
async def evento_atual_header(
    current: CurrentUser,
    evento_id: EventoAtualId,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EventoOut:
    """Valida o evento_id recebido no header X-Evento-Id e devolve o evento completo."""
    if evento_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nenhum evento selecionado (header X-Evento-Id ausente)",
        )
    try:
        evento = await services.EventoService.get(session, evento_id)
    except NoResultFound as exc:
        raise HTTPException(status_code=404, detail="Evento não encontrado") from exc
    return EventoOut.model_validate(evento)


@router.get("/evento-atual/{evento_id}", response_model=EventoOut)
async def evento_atual(
    current: CurrentUser,
    evento_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EventoOut:
    """Valida o evento_id recebido no path e devolve o evento completo."""
    try:
        evento = await services.EventoService.get(session, evento_id)
    except NoResultFound as exc:
        raise HTTPException(status_code=404, detail="Evento não encontrado") from exc
    return EventoOut.model_validate(evento)


@router.get("/centros-custo", response_model=list[CentroCustoOut])
async def centros_custo_lista(
    current: CurrentUser,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[CentroCustoOut]:
    items = await services.CentroCustoService.list_ativos(session)
    return [CentroCustoOut.model_validate(x) for x in items]


@router.post("/centros-custo", response_model=CentroCustoOut, status_code=201)
async def centros_custo_criar(
    current: Annotated[CurrentUser, Depends(require_scopes("admin:write"))],
    payload: CentroCustoCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CentroCustoOut:
    cc = await services.CentroCustoService.create(session, payload.model_dump())
    return CentroCustoOut.model_validate(cc)


@router.patch("/centros-custo/{cc_id}", response_model=CentroCustoOut)
async def centros_custo_editar(
    current: Annotated[CurrentUser, Depends(require_scopes("admin:write"))],
    cc_id: int,
    payload: CentroCustoUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CentroCustoOut:
    try:
        cc = await services.CentroCustoService.get(session, cc_id)
    except NoResultFound as exc:
        raise HTTPException(404, "Centro de custo não encontrado") from exc
    cc = await services.CentroCustoService.update(session, cc, payload.model_dump(exclude_unset=True))
    return CentroCustoOut.model_validate(cc)


@router.delete("/centros-custo/{cc_id}", status_code=204)
async def centros_custo_deletar(
    current: Annotated[CurrentUser, Depends(require_scopes("admin:write"))],
    cc_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    try:
        cc = await services.CentroCustoService.get(session, cc_id)
    except NoResultFound as exc:
        raise HTTPException(404, "Centro de custo não encontrado") from exc
    await services.CentroCustoService.delete(session, cc)
    return None


@router.get("/grupos", response_model=list[GroupOut])
async def grupos_lista(
    current: Annotated[CurrentUser, Depends(require_scopes("admin:write"))],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[GroupOut]:
    from app.core.models import Group
    result = await session.execute(select(Group).order_by(Group.name))
    return [GroupOut.model_validate(x) for x in result.scalars().all()]


@router.get("/users", response_model=list[UserOut])
async def users_lista(
    current: Annotated[CurrentUser, Depends(require_scopes("admin:write"))],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[UserOut]:
    items = await services.UserService.list_all(session)
    return [UserOut.model_validate(x) for x in items]


@router.post("/users", response_model=UserOut, status_code=201)
async def user_criar(
    current: Annotated[CurrentUser, Depends(require_scopes("admin:write"))],
    payload: UserCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> UserOut:

    from app.core.models import User

    if payload.is_superuser and not current.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas superusuários podem criar outro superusuário",
        )
    existing = await session.execute(select(User).where(User.username == payload.username))
    if existing.scalar_one_or_none():
        raise HTTPException(400, "Username já existe")
    user = await services.UserService.create(session, payload.model_dump())
    return UserOut.model_validate(user)


@router.get("/users/{user_id}", response_model=UserOut)
async def user_detalhe(
    current: Annotated[CurrentUser, Depends(require_scopes("admin:write"))],
    user_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> UserOut:
    try:
        user = await services.UserService.get(session, user_id)
    except NoResultFound as exc:
        raise HTTPException(404, "Usuário não encontrado") from exc
    return UserOut.model_validate(user)


@router.patch("/users/{user_id}", response_model=UserOut)
async def user_editar(
    current: Annotated[CurrentUser, Depends(require_scopes("admin:write"))],
    user_id: int,
    payload: UserUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> UserOut:
    try:
        user = await services.UserService.get(session, user_id)
    except NoResultFound as exc:
        raise HTTPException(404, "Usuário não encontrado") from exc

    data = payload.model_dump(exclude_unset=True)
    if (user.is_superuser or data.get("is_superuser") is True) and not current.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas superusuários podem alterar privilégios de superusuário",
        )
    if current.id == user.id and data.get("is_active") is False:
        raise HTTPException(status_code=400, detail="Não é permitido desativar a própria conta")
    if user.is_superuser and (data.get("is_active") is False or data.get("is_superuser") is False):
        remaining = await services.UserService.count_active_superusers(session, exclude_user_id=user.id)
        if remaining == 0:
            raise HTTPException(status_code=400, detail="Não é permitido desativar o último superusuário ativo")

    user = await services.UserService.update(session, user, data)
    return UserOut.model_validate(user)


@router.delete("/users/{user_id}", status_code=204)
async def user_deletar(
    current: Annotated[CurrentUser, Depends(require_scopes("admin:write"))],
    user_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    try:
        user = await services.UserService.get(session, user_id)
    except NoResultFound as exc:
        raise HTTPException(404, "Usuário não encontrado") from exc

    if current.id == user.id:
        raise HTTPException(status_code=400, detail="Não é permitido desativar a própria conta")
    if user.is_superuser:
        if not current.is_superuser:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Apenas superusuários podem desativar outro superusuário",
            )
        remaining = await services.UserService.count_active_superusers(session, exclude_user_id=user.id)
        if remaining == 0:
            raise HTTPException(status_code=400, detail="Não é permitido desativar o último superusuário ativo")

    user.is_active = False
    await session.flush()


@router.post("/users/{user_id}/reset-password", status_code=204)
async def user_reset_password(
    current: Annotated[CurrentUser, Depends(require_scopes("admin:write"))],
    user_id: int,
    payload: PasswordResetPayload,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    try:
        user = await services.UserService.get(session, user_id)
    except NoResultFound as exc:
        raise HTTPException(404, "Usuário não encontrado") from exc
    if user.is_superuser and not current.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas superusuários podem redefinir a senha de um superusuário",
        )
    await services.UserService.reset_password(session, user, payload.password)


router.include_router(permissions_router)
