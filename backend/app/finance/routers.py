"""Routers do módulo finance - /api/v1/finance/*."""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, Response
from sqlalchemy.exc import NoResultFound
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import CurrentUser, EventoAtualId, require_scopes
from app.config import settings
from app.core.models import Evento
from app.db.session import get_session
from app.finance import services
from app.finance.models import AnexoLancamento
from app.finance.reports_router import router as reports_router
from app.finance.schemas import (
    CategoriaFinanceiraCreate,
    CategoriaFinanceiraOut,
    CategoriaFinanceiraUpdate,
    ContaCaixaCreate,
    ContaCaixaOut,
    ContaCaixaUpdate,
    LancamentoCreate,
    LancamentoOut,
    LancamentoUpdate,
    PaginatedLancamentos,
)
from app.shared.security_utils import resolve_media_path, validate_and_save_upload

logger = logging.getLogger("maanaim.finance")

router = APIRouter(prefix="/finance", tags=["finance"])

FinanceReader = Annotated[CurrentUser, Depends(require_scopes("finance:read"))]
FinanceWriter = Annotated[CurrentUser, Depends(require_scopes("finance:write"))]


def _require_evento(evento_id: int | None) -> int:
    if evento_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nenhum evento selecionado (header X-Evento-Id ausente)",
        )
    return evento_id


def _parse_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(val)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Data inválida: {val}") from exc


# --------------------------- Categorias ---------------------------


@router.get("/categorias", response_model=list[CategoriaFinanceiraOut])
async def categorias_lista(
    current: FinanceReader,
    session: Annotated[AsyncSession, Depends(get_session)],
    tipo: str | None = Query(None, description="RECEITA | DESPESA"),
) -> list[CategoriaFinanceiraOut]:
    items = await services.CategoriaService.list(session, tipo=tipo)
    return [CategoriaFinanceiraOut.model_validate(c) for c in items]


@router.post("/categorias", response_model=CategoriaFinanceiraOut, status_code=201)
async def categoria_criar(
    current: FinanceWriter,
    payload: CategoriaFinanceiraCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CategoriaFinanceiraOut:
    cat = await services.CategoriaService.create(session, payload.nome, payload.tipo)
    return CategoriaFinanceiraOut.model_validate(cat)


@router.patch("/categorias/{cat_id}", response_model=CategoriaFinanceiraOut)
async def categoria_editar(
    current: FinanceWriter,
    cat_id: int,
    payload: CategoriaFinanceiraUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CategoriaFinanceiraOut:
    try:
        cat = await services.CategoriaService.get(session, cat_id)
    except NoResultFound as exc:
        raise HTTPException(404, "Categoria não encontrada") from exc
    try:
        cat = await services.CategoriaService.update(session, cat, payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    return CategoriaFinanceiraOut.model_validate(cat)


@router.delete("/categorias/{cat_id}", status_code=204)
async def categoria_deletar(
    current: FinanceWriter,
    cat_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    try:
        cat = await services.CategoriaService.get(session, cat_id)
    except NoResultFound as exc:
        raise HTTPException(404, "Categoria não encontrada") from exc
    await services.CategoriaService.delete(session, cat)


# --------------------------- Contas ---------------------------


@router.get("/contas", response_model=list[ContaCaixaOut])
async def contas_lista(
    current: FinanceReader,
    session: Annotated[AsyncSession, Depends(get_session)],
    apenas_ativos: bool = True,
) -> list[ContaCaixaOut]:
    items = await services.ContaService.list(session, apenas_ativos=apenas_ativos)
    return [ContaCaixaOut.model_validate(c) for c in items]


@router.post("/contas", response_model=ContaCaixaOut, status_code=201)
async def conta_criar(
    current: FinanceWriter,
    payload: ContaCaixaCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ContaCaixaOut:
    conta = await services.ContaService.create(session, payload.nome, payload.ativo)
    return ContaCaixaOut.model_validate(conta)


@router.patch("/contas/{conta_id}", response_model=ContaCaixaOut)
async def conta_editar(
    current: FinanceWriter,
    conta_id: int,
    payload: ContaCaixaUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ContaCaixaOut:
    try:
        conta = await services.ContaService.get(session, conta_id)
    except NoResultFound as exc:
        raise HTTPException(404, "Conta não encontrada") from exc
    conta = await services.ContaService.update(session, conta, payload.model_dump(exclude_unset=True))
    return ContaCaixaOut.model_validate(conta)


@router.delete("/contas/{conta_id}", status_code=204)
async def conta_deletar(
    current: FinanceWriter,
    conta_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    try:
        conta = await services.ContaService.get(session, conta_id)
    except NoResultFound as exc:
        raise HTTPException(404, "Conta não encontrada") from exc
    await services.ContaService.delete(session, conta)


# --------------------------- Lancamentos ---------------------------


@router.get("/lancamentos", response_model=PaginatedLancamentos)
async def lancamentos_lista(
    current: FinanceReader,
    session: Annotated[AsyncSession, Depends(get_session)],
    evento_id: EventoAtualId,
    tipo: str | None = Query(None),
    categoria_id: int | None = Query(None),
    conta_id: int | None = Query(None),
    data_inicio: str | None = Query(None),
    data_fim: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> PaginatedLancamentos:
    ev_id = _require_evento(evento_id)
    di = _parse_date(data_inicio)
    df = _parse_date(data_fim)

    items, total = await services.LancamentoService.list(
        session,
        ev_id,
        tipo=tipo,
        categoria_id=categoria_id,
        conta_id=conta_id,
        data_inicio=di,
        data_fim=df,
        page=page,
        page_size=page_size,
    )
    return PaginatedLancamentos(
        items=[LancamentoOut.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/lancamentos", response_model=LancamentoOut, status_code=201)
async def lancamento_criar(
    current: FinanceWriter,
    payload: LancamentoCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
    evento_id: EventoAtualId,
) -> LancamentoOut:
    ev_id = _require_evento(evento_id)
    try:
        lanc = await services.LancamentoService.create(session, ev_id, payload, current.id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return LancamentoOut.model_validate(lanc)


@router.get("/lancamentos/{lancamento_id}", response_model=LancamentoOut)
async def lancamento_detalhe(
    current: FinanceReader,
    lancamento_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> LancamentoOut:
    try:
        lanc = await services.LancamentoService.get(session, lancamento_id)
    except NoResultFound as exc:
        raise HTTPException(status_code=404, detail="Lançamento não encontrado") from exc
    return LancamentoOut.model_validate(lanc)


@router.patch("/lancamentos/{lancamento_id}", response_model=LancamentoOut)
async def lancamento_editar(
    current: FinanceWriter,
    lancamento_id: int,
    payload: LancamentoUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> LancamentoOut:
    try:
        lanc = await services.LancamentoService.get(session, lancamento_id)
    except NoResultFound as exc:
        raise HTTPException(status_code=404, detail="Lançamento não encontrado") from exc
    try:
        await services.LancamentoService.update(session, lanc, payload, current.id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return LancamentoOut.model_validate(lanc)


@router.delete("/lancamentos/{lancamento_id}", status_code=204)
async def lancamento_excluir(
    current: FinanceWriter,
    lancamento_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    try:
        lanc = await services.LancamentoService.get(session, lancamento_id)
    except NoResultFound as exc:
        raise HTTPException(status_code=404, detail="Lançamento não encontrado") from exc
    try:
        await services.LancamentoService.delete(session, lanc)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# --------------------------- Anexos ---------------------------


@router.post("/lancamentos/{lancamento_id}/anexos", status_code=201)
async def lancamento_adicionar_anexo(
    current: FinanceWriter,
    lancamento_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    file: Annotated[UploadFile, File(...)],
    descricao: str = Query(""),
) -> dict[str, object]:
    try:
        lanc = await services.LancamentoService.get(session, lancamento_id)
    except NoResultFound as exc:
        raise HTTPException(status_code=404, detail="Lançamento não encontrado") from exc

    evento = await session.get(Evento, lanc.evento_id)
    if evento is not None and (evento.fechado or evento.status == Evento.ENCERRADO):
        raise HTTPException(status_code=422, detail="Evento encerrado - não é permitido adicionar anexos")

    unique_filename = await validate_and_save_upload(
        file,
        settings.resolved_media_dir,
        settings.MAX_UPLOAD_SIZE_BYTES,
        prefix="anexo",
    )

    anexo = AnexoLancamento(
        lancamento_id=lanc.id,
        arquivo=unique_filename,
        descricao=descricao or Path(file.filename or "").name or "Anexo",
        enviado_por_id=current.id,
    )
    session.add(anexo)
    await session.flush()
    await session.refresh(anexo)
    return {"id": anexo.id, "arquivo": anexo.arquivo, "descricao": anexo.descricao}


@router.get("/anexos/{anexo_id}/download")
async def anexo_download(
    current: FinanceReader,
    anexo_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> FileResponse:
    """Download autenticado de anexo financeiro (substitui exposição pública em /media/*)."""
    anexo = await session.get(AnexoLancamento, anexo_id)
    if anexo is None:
        raise HTTPException(status_code=404, detail="Anexo não encontrado")

    try:
        file_path = resolve_media_path(settings.resolved_media_dir, anexo.arquivo)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Caminho de anexo inválido") from exc

    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo do anexo não encontrado no servidor")

    return FileResponse(
        path=file_path,
        filename=file_path.name,
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.delete("/lancamentos/{lancamento_id}/anexos/{anexo_id}", status_code=204)
async def lancamento_remover_anexo(
    current: FinanceWriter,
    lancamento_id: int,
    anexo_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    try:
        lanc = await services.LancamentoService.get(session, lancamento_id)
    except NoResultFound as exc:
        raise HTTPException(status_code=404, detail="Lançamento não encontrado") from exc

    evento = await session.get(Evento, lanc.evento_id)
    if evento is not None and (evento.fechado or evento.status == Evento.ENCERRADO):
        raise HTTPException(status_code=422, detail="Evento encerrado - não é permitido remover anexos")

    anexo = await session.get(AnexoLancamento, anexo_id)
    if anexo is None or anexo.lancamento_id != lancamento_id:
        raise HTTPException(status_code=404, detail="Anexo não encontrado")

    try:
        file_path = resolve_media_path(settings.resolved_media_dir, anexo.arquivo)
    except ValueError:
        file_path = None

    if file_path is not None and file_path.is_file():
        try:
            await asyncio.to_thread(file_path.unlink, True)
        except OSError:
            logger.warning("Falha ao remover arquivo físico de anexo %s", anexo.arquivo, exc_info=True)

    await session.delete(anexo)
    await session.flush()
    return Response(status_code=204)


router.include_router(reports_router)
