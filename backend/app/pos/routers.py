"""Routers do módulo POS - /api/v1/pos/*."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.exc import NoResultFound
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth.dependencies import CurrentUser, EventoAtualId, require_scopes
from app.config import settings
from app.db.session import get_session
from app.pos.dashboard_service import POSDashboardService
from app.pos.finance_integration import POSFinanceIntegration
from app.pos.models import (
    FamiliaVenda,
    LocalVenda,
    ProdutoLocal,
    TurnoCaixa,
    VendaMobile,
)
from app.pos.schemas import (
    FamiliaVendaCreate,
    FamiliaVendaOut,
    LocalVendaCreate,
    LocalVendaOut,
    LocalVendaUpdate,
    PDVDashboard,
    ProdutoLocalCreate,
    ProdutoLocalOut,
    ProdutoLocalUpdate,
)
from app.pos.services import CaixaService
from app.pos.vendas_router import router as vendas_router
from app.shared.security_utils import resolve_media_path

logger = logging.getLogger("maanaim.pos")

router = APIRouter(prefix="/pos", tags=["pos"])

PosReader = Annotated[CurrentUser, Depends(require_scopes("pos:read"))]
PosWriter = Annotated[CurrentUser, Depends(require_scopes("pos:write"))]
InventoryWriter = Annotated[CurrentUser, Depends(require_scopes("inventory:write"))]


def _require_evento(evento_id: int | None) -> int:
    if evento_id is None:
        raise HTTPException(status_code=400, detail="Header X-Evento-Id obrigatório")
    return evento_id


async def _get_local(session: AsyncSession, local_id: int) -> LocalVenda:
    local = (
        await session.execute(select(LocalVenda).where(LocalVenda.id == local_id))
    ).scalar_one_or_none()
    if local is None:
        raise HTTPException(404, "Local não encontrado")
    return local


async def _ensure_nome_local_disponivel(
    session: AsyncSession, nome: str, *, ignore_id: int | None = None
) -> None:
    nome_normalizado = nome.strip().lower()
    stmt = select(LocalVenda).where(func.lower(LocalVenda.nome) == nome_normalizado)
    if ignore_id is not None:
        stmt = stmt.where(LocalVenda.id != ignore_id)
    if (await session.execute(stmt)).scalar_one_or_none() is not None:
        raise HTTPException(400, "Já existe um local de venda com este nome")


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------


@router.get("/dashboard", response_model=PDVDashboard)
async def pos_dashboard(
    user: PosReader,
    evento_id: EventoAtualId,
    session: Annotated[AsyncSession, Depends(get_session)],
    local_id: int | None = Query(default=None),
    mes: str | None = Query(default=None),
    evento_filtro_id: int | None = Query(default=None),
) -> PDVDashboard:
    eid = evento_filtro_id if evento_filtro_id is not None else _require_evento(evento_id)
    try:
        return await POSDashboardService.gerar(session, evento_id=eid, local_id=local_id, mes=mes)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Locais de Venda e Caixa
# ---------------------------------------------------------------------------


@router.get("/locais", response_model=list[LocalVendaOut])
async def listar_locais(
    user: PosReader,
    session: Annotated[AsyncSession, Depends(get_session)],
    apenas_ativos: bool = Query(default=True),
) -> list[LocalVenda]:
    stmt = select(LocalVenda)
    if apenas_ativos:
        stmt = stmt.where(LocalVenda.ativo.is_(True))
    result = await session.execute(stmt.order_by(LocalVenda.nome))
    return list(result.scalars().all())


@router.post("/locais", response_model=LocalVendaOut, status_code=201)
async def criar_local(
    user: PosWriter,
    session: Annotated[AsyncSession, Depends(get_session)],
    payload: LocalVendaCreate,
) -> LocalVenda:
    await _ensure_nome_local_disponivel(session, payload.nome)
    local = LocalVenda(evento_id=None, criado_em=datetime.now(UTC), **payload.model_dump())
    session.add(local)
    await session.flush()
    await session.refresh(local)
    return local


@router.patch("/locais/{local_id}", response_model=LocalVendaOut)
async def atualizar_local(
    local_id: int,
    user: PosWriter,
    session: Annotated[AsyncSession, Depends(get_session)],
    payload: LocalVendaUpdate,
) -> LocalVenda:
    local = await _get_local(session, local_id)
    data = payload.model_dump(exclude_unset=True)
    if "nome" in data:
        await _ensure_nome_local_disponivel(session, data["nome"], ignore_id=local_id)
    for key, value in data.items():
        setattr(local, key, value)
    await session.flush()
    await session.refresh(local)
    return local


@router.post("/locais/{local_id}/abrir-caixa", response_model=LocalVendaOut)
async def abrir_caixa(
    local_id: int,
    user: PosWriter,
    evento_atual_id: EventoAtualId,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> LocalVenda:
    if not evento_atual_id:
        raise HTTPException(400, "É necessário selecionar um evento ativo para abrir o caixa")
    try:
        return await CaixaService.abrir(
            session, local_id=local_id, evento_id=evento_atual_id, user_id=user.id
        )
    except NoResultFound as exc:
        raise HTTPException(404, "Local não encontrado") from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/locais/{local_id}/fechar-caixa", response_model=LocalVendaOut)
async def fechar_caixa(
    local_id: int,
    user: PosWriter,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> LocalVenda:
    try:
        return await POSFinanceIntegration.consolidar_turno_e_fechar(
            session=session,
            local_id=local_id,
            user_id=user.id,
        )
    except ValueError as exc:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        await session.rollback()
        logger.exception("Erro interno ao fechar caixa do local %s", local_id)
        raise HTTPException(status_code=500, detail="Erro interno ao fechar caixa") from exc


@router.get("/turnos/{turno_id}/relatorio-pdf")
async def baixar_relatorio_turno_pdf(
    turno_id: int,
    user: PosReader,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> FileResponse:
    """Download autenticado do relatório PDF de fechamento de caixa."""
    turno = await session.get(TurnoCaixa, turno_id)
    if turno is None or not turno.relatorio_pdf:
        raise HTTPException(status_code=404, detail="Relatório de fechamento não encontrado")
    try:
        file_path = resolve_media_path(settings.resolved_media_dir, turno.relatorio_pdf)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Caminho de relatório inválido") from exc
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo do relatório não encontrado no servidor")
    return FileResponse(
        path=file_path,
        media_type="application/pdf",
        filename=file_path.name,
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.get("/locais/{local_id}/caixa-atual")
async def obter_resumo_caixa_atual(
    local_id: int,
    user: PosReader,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    local = await _get_local(session, local_id)
    if not local.caixa_aberto or not local.caixa_atual_turno_id:
        return {
            "caixa_aberto": False,
            "aberto_em": None,
            "total_vendas": 0,
            "soma_total": 0.0,
            "por_forma": {},
        }

    stmt = (
        select(VendaMobile)
        .options(selectinload(VendaMobile.pagamentos))
        .where(VendaMobile.turno_id == local.caixa_atual_turno_id)
    )
    vendas = (await session.execute(stmt)).scalars().unique().all()

    total_vendas = len(vendas)
    soma_total = float(sum((v.total for v in vendas), Decimal("0.00")))

    por_forma: dict[str, float] = {}
    for venda in vendas:
        for pgto in venda.pagamentos:
            por_forma[pgto.tipo] = por_forma.get(pgto.tipo, 0.0) + float(pgto.valor)

    return {
        "caixa_aberto": True,
        "aberto_em": local.caixa_aberto_em,
        "total_vendas": total_vendas,
        "soma_total": soma_total,
        "por_forma": por_forma,
    }


# ---------------------------------------------------------------------------
# Famílias de Produtos
# ---------------------------------------------------------------------------


@router.get("/locais/{local_id}/familias", response_model=list[FamiliaVendaOut])
async def listar_familias(
    local_id: int,
    user: PosReader,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[FamiliaVenda]:
    await _get_local(session, local_id)
    result = await session.execute(
        select(FamiliaVenda).where(FamiliaVenda.local_id == local_id).order_by(FamiliaVenda.nome)
    )
    return list(result.scalars().all())


@router.post("/locais/{local_id}/familias", response_model=FamiliaVendaOut, status_code=201)
async def criar_familia(
    local_id: int,
    user: PosWriter,
    session: Annotated[AsyncSession, Depends(get_session)],
    payload: FamiliaVendaCreate,
) -> FamiliaVenda:
    await _get_local(session, local_id)
    familia = FamiliaVenda(local_id=local_id, nome=payload.nome)
    session.add(familia)
    await session.flush()
    await session.refresh(familia)
    return familia


@router.delete("/locais/{local_id}/familias/{familia_id}", status_code=204)
async def deletar_familia(
    local_id: int,
    familia_id: int,
    user: PosWriter,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    await _get_local(session, local_id)
    familia = await session.get(FamiliaVenda, familia_id)
    if familia is None or familia.local_id != local_id:
        raise HTTPException(404, "Família não encontrada")
    await session.delete(familia)
    await session.flush()


# ---------------------------------------------------------------------------
# Produtos no Local (Sub-estoque)
# ---------------------------------------------------------------------------


@router.get("/locais/{local_id}/produtos", response_model=list[ProdutoLocalOut])
async def listar_produtos_local(
    local_id: int,
    user: PosReader,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[ProdutoLocalOut]:
    await _get_local(session, local_id)
    result = await session.execute(
        select(ProdutoLocal)
        .options(selectinload(ProdutoLocal.produto), selectinload(ProdutoLocal.familia))
        .where(ProdutoLocal.local_id == local_id)
        .order_by(ProdutoLocal.produto_id)
    )
    out: list[ProdutoLocalOut] = []
    for pl in result.scalars().all():
        dto = ProdutoLocalOut.model_validate(pl)
        dto.produto_nome = pl.produto.nome if pl.produto else ""
        dto.produto_sku = pl.produto.sku if pl.produto else ""
        dto.familia_nome = pl.familia.nome if pl.familia else ""
        out.append(dto)
    return out


@router.post("/locais/{local_id}/produtos", response_model=ProdutoLocalOut, status_code=201)
async def criar_produto_local(
    local_id: int,
    user: PosWriter,
    session: Annotated[AsyncSession, Depends(get_session)],
    payload: ProdutoLocalCreate,
) -> ProdutoLocal:
    await _get_local(session, local_id)
    if payload.estoque_atual != 0:
        raise HTTPException(400, "Saldo inicial deve ser zero; use uma transferência")
    if payload.familia_id is not None:
        familia = await session.get(FamiliaVenda, payload.familia_id)
        if familia is None or familia.local_id != local_id:
            raise HTTPException(400, "Família não pertence ao local")
    pl = ProdutoLocal(local_id=local_id, **payload.model_dump())
    session.add(pl)
    await session.flush()
    await session.refresh(pl)
    return pl


@router.patch("/produtos-locais/{pl_id}", response_model=ProdutoLocalOut)
async def atualizar_produto_local(
    pl_id: int,
    user: PosWriter,
    session: Annotated[AsyncSession, Depends(get_session)],
    payload: ProdutoLocalUpdate,
) -> ProdutoLocal:
    pl = (
        await session.execute(select(ProdutoLocal).where(ProdutoLocal.id == pl_id))
    ).scalar_one_or_none()
    if pl is None:
        raise HTTPException(404, "ProdutoLocal não encontrado")
    if payload.familia_id is not None:
        familia = await session.get(FamiliaVenda, payload.familia_id)
        if familia is None or familia.local_id != pl.local_id:
            raise HTTPException(400, "Família não pertence ao local")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(pl, key, value)
    await session.flush()
    await session.refresh(pl)
    return pl


@router.delete("/produtos-locais/{pl_id}", status_code=204)
async def deletar_produto_local(
    pl_id: int,
    user: PosWriter,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    pl = (
        await session.execute(select(ProdutoLocal).where(ProdutoLocal.id == pl_id))
    ).scalar_one_or_none()
    if pl is None:
        raise HTTPException(404, "ProdutoLocal não encontrado")
    await session.delete(pl)
    await session.flush()


router.include_router(vendas_router)
