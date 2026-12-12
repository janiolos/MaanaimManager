"""Sub-router de dashboard e relatórios/exportações do módulo finance."""

from __future__ import annotations

import logging
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import CurrentUser, EventoAtualId, require_scopes
from app.core.models import Evento
from app.db.session import get_session
from app.finance import services
from app.finance.annual_report_export import render_annual_csv, render_annual_pdf_bytes
from app.finance.reports_export import render_dre_csv, render_dre_pdf_bytes
from app.finance.schemas import (
    AnnualReportOut,
    CashFlowOut,
    ConciliacaoOut,
    DashboardKPIs,
    DREOut,
    OfficialReportOut,
)

logger = logging.getLogger("maanaim.finance.reports")

router = APIRouter()

FinanceReader = Annotated[CurrentUser, Depends(require_scopes("finance:read"))]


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


@router.get("/dashboard", response_model=DashboardKPIs)
async def dashboard(
    current: FinanceReader,
    session: Annotated[AsyncSession, Depends(get_session)],
    evento_id: EventoAtualId,
) -> DashboardKPIs:
    ev_id = _require_evento(evento_id)
    data = await services.LancamentoService.dashboard(session, ev_id)
    return DashboardKPIs(**data)


@router.get("/relatorios/dre", response_model=DREOut)
async def relatorio_dre(
    current: FinanceReader,
    session: Annotated[AsyncSession, Depends(get_session)],
    evento_id: EventoAtualId,
    data_inicio: str | None = Query(None),
    data_fim: str | None = Query(None),
) -> DREOut:
    ev_id = _require_evento(evento_id)
    di, df = _parse_date(data_inicio), _parse_date(data_fim)
    data = await services.ReportService.dre(session, ev_id, data_inicio=di, data_fim=df)
    return DREOut(**data)


@router.get("/relatorios/fluxo-caixa", response_model=CashFlowOut)
async def relatorio_fluxo_caixa(
    current: FinanceReader,
    session: Annotated[AsyncSession, Depends(get_session)],
    evento_id: EventoAtualId,
    data_inicio: str | None = Query(None),
    data_fim: str | None = Query(None),
) -> CashFlowOut:
    ev_id = _require_evento(evento_id)
    di, df = _parse_date(data_inicio), _parse_date(data_fim)
    data = await services.ReportService.cash_flow(session, ev_id, data_inicio=di, data_fim=df)
    return CashFlowOut(**data)


@router.get("/relatorios/conciliacao", response_model=ConciliacaoOut)
async def relatorio_conciliacao(
    current: FinanceReader,
    session: Annotated[AsyncSession, Depends(get_session)],
    evento_id: EventoAtualId,
    data_inicio: str | None = Query(None),
    data_fim: str | None = Query(None),
) -> ConciliacaoOut:
    ev_id = _require_evento(evento_id)
    di, df = _parse_date(data_inicio), _parse_date(data_fim)
    data = await services.ReportService.reconciliation(session, ev_id, data_inicio=di, data_fim=df)
    return ConciliacaoOut(**data)


@router.get("/relatorios/oficial", response_model=OfficialReportOut)
async def relatorio_oficial(
    current: FinanceReader,
    session: Annotated[AsyncSession, Depends(get_session)],
    evento_id: EventoAtualId,
    data_inicio: str | None = Query(None),
    data_fim: str | None = Query(None),
) -> OfficialReportOut:
    ev_id = _require_evento(evento_id)
    di, df = _parse_date(data_inicio), _parse_date(data_fim)
    data = await services.ReportService.official_report(session, ev_id, data_inicio=di, data_fim=df)
    return OfficialReportOut(**data)


@router.get("/relatorios/dre/pdf")
async def relatorio_dre_pdf(
    current: FinanceReader,
    session: Annotated[AsyncSession, Depends(get_session)],
    evento_id: EventoAtualId,
    data_inicio: str | None = Query(None),
    data_fim: str | None = Query(None),
) -> Response:
    """Exporta DRE como PDF via WeasyPrint com HTML escapado e url_fetcher restritivo."""
    ev_id = _require_evento(evento_id)
    di, df = _parse_date(data_inicio), _parse_date(data_fim)
    di_str = di.isoformat() if di else ""
    df_str = df.isoformat() if df else ""

    data = await services.ReportService.dre(session, ev_id, data_inicio=di, data_fim=df)
    data["data_inicio"] = di_str
    data["data_fim"] = df_str

    evento = await session.get(Evento, ev_id)
    evento_nome = evento.nome if evento else "Todos"

    try:
        pdf_bytes = await render_dre_pdf_bytes(data, evento_nome)
    except Exception as exc:
        logger.exception("Erro ao gerar PDF do DRE para evento %s", ev_id)
        raise HTTPException(status_code=500, detail="Erro interno ao gerar PDF do DRE") from exc

    filename = f"dre_{ev_id}_{di_str or 'inicio'}_{df_str or 'fim'}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/relatorios/dre/csv")
async def relatorio_dre_csv(
    current: FinanceReader,
    session: Annotated[AsyncSession, Depends(get_session)],
    evento_id: EventoAtualId,
    data_inicio: str | None = Query(None),
    data_fim: str | None = Query(None),
) -> Response:
    """Exporta DRE como CSV seguro."""
    ev_id = _require_evento(evento_id)
    di, df = _parse_date(data_inicio), _parse_date(data_fim)
    di_str = di.isoformat() if di else None
    df_str = df.isoformat() if df else None

    data = await services.ReportService.dre(session, ev_id, data_inicio=di, data_fim=df)
    evento = await session.get(Evento, ev_id)
    evento_nome = evento.nome if evento else "Todos"

    csv_content = render_dre_csv(data, evento_nome, di_str, df_str)
    filename = f"dre_{ev_id}_{di_str or 'inicio'}_{df_str or 'fim'}.csv"
    return Response(
        content=csv_content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/relatorios/anual", response_model=AnnualReportOut)
async def relatorio_anual(
    current: FinanceReader,
    session: Annotated[AsyncSession, Depends(get_session)],
    ano: int | None = Query(None, ge=2000, le=2100),
    incluir_inativos: bool = Query(True),
) -> AnnualReportOut:
    """Relatório anual consolidando resultados de todos os eventos iniciados no ano."""
    data = await services.AnnualReportService.generate(
        session, ano=ano, incluir_inativos=incluir_inativos
    )
    return AnnualReportOut(**data)


@router.get("/relatorios/anual/pdf")
async def relatorio_anual_pdf(
    current: FinanceReader,
    session: Annotated[AsyncSession, Depends(get_session)],
    ano: int | None = Query(None, ge=2000, le=2100),
    incluir_inativos: bool = Query(True),
) -> Response:
    """Exporta o relatório financeiro anual como PDF via WeasyPrint."""
    data = await services.AnnualReportService.generate(
        session, ano=ano, incluir_inativos=incluir_inativos
    )
    try:
        pdf_bytes = await render_annual_pdf_bytes(data)
    except Exception as exc:
        logger.exception("Erro ao gerar PDF do relatório anual (%s)", data["ano"])
        raise HTTPException(status_code=500, detail="Erro interno ao gerar PDF do relatório anual") from exc

    filename = f"relatorio_anual_{data['ano']}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/relatorios/anual/csv")
async def relatorio_anual_csv(
    current: FinanceReader,
    session: Annotated[AsyncSession, Depends(get_session)],
    ano: int | None = Query(None, ge=2000, le=2100),
    incluir_inativos: bool = Query(True),
) -> Response:
    """Exporta o relatório financeiro anual como CSV seguro."""
    data = await services.AnnualReportService.generate(
        session, ano=ano, incluir_inativos=incluir_inativos
    )
    csv_content = render_annual_csv(data)
    filename = f"relatorio_anual_{data['ano']}.csv"
    return Response(
        content=csv_content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
