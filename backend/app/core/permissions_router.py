"""Sub-router de permissões RBAC v2 e logs de auditoria do módulo core."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import NoResultFound
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import CurrentUser, require_scopes
from app.core import services
from app.core.models import Permission, Role, RolePermission, UserPermission, UserRole
from app.core.schemas import (
    AuditLogOut,
    PaginatedAuditLogs,
    PermissionOut,
    RoleOut,
    RoleSimpleOut,
    UserPermissionsOut,
)
from app.db.session import get_session

router = APIRouter()

AdminWriter = Annotated[CurrentUser, Depends(require_scopes("admin:write"))]


@router.get("/permissions", response_model=list[PermissionOut])
async def permissions_lista(
    current: AdminWriter,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[PermissionOut]:
    result = await session.execute(select(Permission).order_by(Permission.categoria, Permission.nome))
    return [PermissionOut.model_validate(x) for x in result.scalars().all()]


@router.get("/roles", response_model=list[RoleOut])
async def roles_lista(
    current: AdminWriter,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[RoleOut]:
    result = await session.execute(select(Role).order_by(Role.nome))
    return [RoleOut.model_validate(x) for x in result.scalars().all()]


@router.get("/users/{user_id}/permissions", response_model=UserPermissionsOut)
async def user_permissions_detalhe(
    current: AdminWriter,
    user_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> UserPermissionsOut:
    try:
        user = await services.UserService.get(session, user_id)
    except NoResultFound as exc:
        raise HTTPException(404, "Usuário não encontrado") from exc

    scopes = await services.UserService.get_scopes(session, user.id)

    roles_result = await session.execute(
        select(Role).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)
    )
    roles_out = [RoleSimpleOut.model_validate(r) for r in roles_result.scalars().all()]

    perms_result = await session.execute(
        select(Permission)
        .join(UserPermission, UserPermission.permission_id == Permission.id)
        .where(UserPermission.user_id == user_id, Permission.ativo.is_(True))
    )
    perms_out = [PermissionOut.model_validate(p) for p in perms_result.scalars().all()]

    return UserPermissionsOut(
        id=user.id,
        username=user.username,
        first_name=user.first_name,
        last_name=user.last_name,
        email=user.email,
        is_active=user.is_active,
        is_superuser=user.is_superuser,
        scopes=scopes,
        roles=roles_out,
        permissions=perms_out,
    )


@router.post("/users/{user_id}/permissions", status_code=204)
async def user_permission_adicionar(
    current: AdminWriter,
    user_id: int,
    payload: dict[str, Any],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    perm_id = payload.get("permission_id")
    if not perm_id:
        raise HTTPException(400, "permission_id obrigatório")
    existing = await session.execute(
        select(UserPermission).where(
            UserPermission.user_id == user_id, UserPermission.permission_id == perm_id
        )
    )
    if existing.scalar_one_or_none():
        return
    session.add(UserPermission(user_id=user_id, permission_id=perm_id))
    await session.flush()


@router.delete("/users/{user_id}/permissions/{permission_id}", status_code=204)
async def user_permission_remover(
    current: AdminWriter,
    user_id: int,
    permission_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    result = await session.execute(
        select(UserPermission).where(
            UserPermission.user_id == user_id, UserPermission.permission_id == permission_id
        )
    )
    up = result.scalar_one_or_none()
    if up:
        await session.delete(up)
        await session.flush()


@router.post("/users/{user_id}/roles", status_code=204)
async def user_role_adicionar(
    current: AdminWriter,
    user_id: int,
    payload: dict[str, Any],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    role_id = payload.get("role_id")
    if not role_id:
        raise HTTPException(400, "role_id obrigatório")
    existing = await session.execute(
        select(UserRole).where(UserRole.user_id == user_id, UserRole.role_id == role_id)
    )
    if existing.scalar_one_or_none():
        return
    session.add(UserRole(user_id=user_id, role_id=role_id))
    await session.flush()


@router.delete("/users/{user_id}/roles/{role_id}", status_code=204)
async def user_role_remover(
    current: AdminWriter,
    user_id: int,
    role_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    result = await session.execute(
        select(UserRole).where(UserRole.user_id == user_id, UserRole.role_id == role_id)
    )
    ur = result.scalar_one_or_none()
    if ur:
        await session.delete(ur)
        await session.flush()


@router.patch("/roles/{role_id}/permissions", status_code=204)
async def role_permissions_sync(
    current: AdminWriter,
    role_id: int,
    payload: dict[str, Any],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    role = await session.get(Role, role_id)
    if role is None:
        raise HTTPException(404, "Papel não encontrado")
    permission_ids = payload.get("permission_ids", [])
    existing_rps = (
        await session.execute(select(RolePermission).where(RolePermission.role_id == role_id))
    ).scalars().all()
    for rp in existing_rps:
        await session.delete(rp)
    for pid in permission_ids:
        session.add(RolePermission(role_id=role_id, permission_id=pid))
    await session.flush()


@router.get("/audit-logs", response_model=PaginatedAuditLogs)
async def audit_logs_lista(
    current: AdminWriter,
    session: Annotated[AsyncSession, Depends(get_session)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    user_id: int | None = Query(default=None),
    method: str | None = Query(default=None),
    status_code: int | None = Query(default=None),
    data_inicio: str | None = Query(default=None),
    data_fim: str | None = Query(default=None),
) -> PaginatedAuditLogs:
    try:
        items, total = await services.AuditLogService.list_paginated(
            session,
            page=page,
            page_size=page_size,
            user_id=user_id,
            method=method,
            status_code=status_code,
            data_inicio=data_inicio,
            data_fim=data_fim,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    logs_out = []
    for item in items:
        out = AuditLogOut.model_validate(item)
        out.user_name = item.user.username if item.user else None
        logs_out.append(out)
    return PaginatedAuditLogs(items=logs_out, total=total, page=page, page_size=page_size)
