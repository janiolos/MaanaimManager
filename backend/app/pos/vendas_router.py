"""Sub-router de vendas, entradas e transferências do módulo POS."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.exc import NoResultFound
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth.dependencies import CurrentUser, EventoAtualId, require_scopes
from app.db.session import get_session
from app.pos.models import EntradaEstoqueLocal, ItemVendaMobile, LocalVenda, ProdutoLocal, VendaMobile
from app.pos.schemas import (
    EntradaEstoqueLocalCreate,
    EntradaEstoqueLocalOut,
    PaginatedVendas,
    TransferenciaEstoqueLocalCreate,
    TransferenciaEstoqueLocalOut,
    VendaCreate,
    VendaOut,
)
from app.pos.services import TransferenciaEstoqueLocalService, VendaService

router = APIRouter()

PosReader = Annotated[CurrentUser, Depends(require_scopes("pos:read"))]
PosWriter = Annotated[CurrentUser, Depends(require_scopes("pos:write"))]
InventoryWriter = Annotated[CurrentUser, Depends(require_scopes("inventory:write"))]


def _require_evento(evento_id: int | None) -> int:
    if evento_id is None:
        raise HTTPException(status_code=400, detail="Header X-Evento-Id obrigatório")
    return evento_id


async def _ensure_local_exists(session: AsyncSession, local_id: int) -> None:
    exists = (
        await session.execute(select(LocalVenda.id).where(LocalVenda.id == local_id))
    ).scalar_one_or_none()
    if exists is None:
        raise HTTPException(404, "Local não encontrado")


@router.get("/locais/{local_id}/entradas", response_model=list[EntradaEstoqueLocalOut])
async def listar_entradas(
    local_id: int,
    user: PosReader,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[EntradaEstoqueLocal]:
    await _ensure_local_exists(session, local_id)
    result = await session.execute(
        select(EntradaEstoqueLocal)
        .join(ProdutoLocal, EntradaEstoqueLocal.produto_local_id == ProdutoLocal.id)
        .where(ProdutoLocal.local_id == local_id)
        .order_by(EntradaEstoqueLocal.criado_em.desc())
        .limit(100)
    )
    return list(result.scalars().all())


@router.post("/entradas", response_model=EntradaEstoqueLocalOut, status_code=201)
async def criar_entrada(
    user: InventoryWriter,
    session: Annotated[AsyncSession, Depends(get_session)],
    payload: EntradaEstoqueLocalCreate,
) -> EntradaEstoqueLocalOut:
    raise HTTPException(
        status_code=410,
        detail="Entrada direta desativada; use /pos/transferencias para preservar o saldo central",
    )


@router.post("/transferencias", response_model=TransferenciaEstoqueLocalOut, status_code=201)
async def criar_transferencia(
    user: InventoryWriter,
    evento_id: EventoAtualId,
    session: Annotated[AsyncSession, Depends(get_session)],
    payload: TransferenciaEstoqueLocalCreate,
) -> TransferenciaEstoqueLocalOut:
    try:
        transf = await TransferenciaEstoqueLocalService.criar(
            session,
            evento_id=_require_evento(evento_id),
            user_id=user.id,
            payload=payload,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return TransferenciaEstoqueLocalOut.model_validate(transf)


@router.get("/vendas", response_model=PaginatedVendas)
async def listar_vendas(
    user: PosReader,
    evento_id: EventoAtualId,
    session: Annotated[AsyncSession, Depends(get_session)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    local_id: int | None = None,
    familia: str | None = Query(default=None),
    produto: str | None = Query(default=None),
) -> PaginatedVendas:
    eid = _require_evento(evento_id)
    base = select(VendaMobile).where(VendaMobile.evento_id == eid)
    count_base = select(func.count()).select_from(VendaMobile).where(VendaMobile.evento_id == eid)
    if local_id is not None:
        base = base.where(VendaMobile.local_id == local_id)
        count_base = count_base.where(VendaMobile.local_id == local_id)

    item_filters = []
    if familia:
        item_filters.append(ItemVendaMobile.familia_produto == familia)
    if produto:
        termo = f"%{produto.strip()}%"
        item_filters.append(
            or_(
                ItemVendaMobile.nome_produto.ilike(termo),
                ItemVendaMobile.codigo_produto.ilike(termo),
            )
        )
    if item_filters:
        base = (
            base.join(ItemVendaMobile, ItemVendaMobile.venda_id == VendaMobile.id)
            .where(*item_filters)
            .distinct()
        )
        count_base = (
            select(func.count(func.distinct(VendaMobile.id)))
            .select_from(VendaMobile)
            .join(ItemVendaMobile, ItemVendaMobile.venda_id == VendaMobile.id)
            .where(VendaMobile.evento_id == eid, *item_filters)
        )
        if local_id is not None:
            count_base = count_base.where(VendaMobile.local_id == local_id)

    total = (await session.execute(count_base)).scalar_one()
    offset = (page - 1) * page_size
    result = await session.execute(
        base.options(selectinload(VendaMobile.itens), selectinload(VendaMobile.pagamentos))
        .order_by(VendaMobile.data_hora.desc())
        .offset(offset)
        .limit(page_size)
    )
    items = [VendaOut.model_validate(v) for v in result.scalars().unique().all()]
    return PaginatedVendas(items=items, total=total, page=page, page_size=page_size)


@router.delete("/vendas/{venda_id}", status_code=204)
async def deletar_venda(
    venda_id: int,
    user: PosWriter,
    evento_id: EventoAtualId,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    try:
        await VendaService.deletar(session, venda_id=venda_id, evento_id=_require_evento(evento_id))
    except NoResultFound as exc:
        raise HTTPException(404, "Venda não encontrada") from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/vendas", response_model=VendaOut, status_code=201)
async def criar_venda(
    user: PosWriter,
    evento_id: EventoAtualId,
    session: Annotated[AsyncSession, Depends(get_session)],
    payload: VendaCreate,
) -> VendaOut:
    eid = _require_evento(evento_id)
    try:
        venda = await VendaService.criar(session, evento_id=eid, vendedor_id=user.id, payload=payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return VendaOut.model_validate(venda)


@router.get("/vendas/{venda_id}", response_model=VendaOut)
async def obter_venda(
    venda_id: int,
    user: PosReader,
    evento_id: EventoAtualId,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> VendaOut:
    eid = _require_evento(evento_id)
    result = await session.execute(
        select(VendaMobile)
        .options(selectinload(VendaMobile.itens), selectinload(VendaMobile.pagamentos))
        .where(VendaMobile.id == venda_id, VendaMobile.evento_id == eid)
    )
    venda = result.scalars().unique().first()
    if venda is None:
        raise HTTPException(404, "Venda não encontrada")
    return VendaOut.model_validate(venda)
