"""Serviço do relatório financeiro anual consolidado por eventos do ano."""

from __future__ import annotations

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Integer, case, cast, extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import Evento
from app.finance.models import CategoriaFinanceira, LancamentoFinanceiro

SAO_PAULO_TZ = ZoneInfo("America/Sao_Paulo")
TWO_PLACES = Decimal("0.01")
INTERNAL_EVENT_NAMES: tuple[str, ...] = ("__SISTEMA__",)
MONTH_LABELS: tuple[str, ...] = (
    "Jan",
    "Fev",
    "Mar",
    "Abr",
    "Mai",
    "Jun",
    "Jul",
    "Ago",
    "Set",
    "Out",
    "Nov",
    "Dez",
)


def _quantize_money(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _calc_margin(resultado: Decimal, receitas: Decimal) -> float | None:
    if receitas <= 0:
        return None
    return round((float(resultado) / float(receitas)) * 100.0, 2)


def _local_month(dt: datetime) -> int:
    if dt.tzinfo is not None:
        return dt.astimezone(SAO_PAULO_TZ).month
    return dt.month


class AnnualReportService:
    """Consolida resultados financeiros de todos os eventos de um ano."""

    @staticmethod
    async def list_available_years(
        session: AsyncSession,
        *,
        incluir_inativos: bool = True,
    ) -> list[int]:
        """Retorna anos distintos com eventos reais cadastrados, em ordem decrescente."""
        year_expr = cast(
            extract("year", func.timezone("America/Sao_Paulo", Evento.data_inicio)),
            Integer,
        )
        stmt = (
            select(func.distinct(year_expr).label("ano"))
            .where(Evento.nome.notin_(INTERNAL_EVENT_NAMES))
            .order_by(year_expr.desc())
        )
        if not incluir_inativos:
            stmt = stmt.where(Evento.ativo.is_(True))

        rows = (await session.execute(stmt)).scalars().all()
        return [int(y) for y in rows if y is not None]

    @staticmethod
    async def generate(
        session: AsyncSession,
        ano: int | None = None,
        *,
        incluir_inativos: bool = True,
    ) -> dict[str, Any]:
        """Gera relatório anual consolidando todos os eventos reais iniciados no ano."""
        anos_disponiveis = await AnnualReportService.list_available_years(
            session, incluir_inativos=incluir_inativos
        )
        current_year = datetime.now(SAO_PAULO_TZ).year
        target_year = ano if ano is not None else (anos_disponiveis[0] if anos_disponiveis else current_year)

        anos_set = set(anos_disponiveis)
        anos_set.add(target_year)
        anos_set.add(current_year)
        anos_ordenados = sorted(anos_set, reverse=True)

        # Limites no fuso America/Sao_Paulo preservam uso de índices em data_inicio.
        start_dt = datetime(target_year, 1, 1, 0, 0, 0, tzinfo=SAO_PAULO_TZ)
        end_dt = datetime(target_year + 1, 1, 1, 0, 0, 0, tzinfo=SAO_PAULO_TZ)

        event_filters: list[Any] = [
            Evento.data_inicio >= start_dt,
            Evento.data_inicio < end_dt,
            Evento.nome.notin_(INTERNAL_EVENT_NAMES),
        ]
        if not incluir_inativos:
            event_filters.append(Evento.ativo.is_(True))

        receita_sum = func.coalesce(
            func.sum(
                case(
                    (LancamentoFinanceiro.tipo == LancamentoFinanceiro.RECEITA, LancamentoFinanceiro.valor),
                    else_=0,
                )
            ),
            0,
        ).label("total_receitas")
        despesa_sum = func.coalesce(
            func.sum(
                case(
                    (LancamentoFinanceiro.tipo == LancamentoFinanceiro.DESPESA, LancamentoFinanceiro.valor),
                    else_=0,
                )
            ),
            0,
        ).label("total_despesas")

        event_rows = (
            await session.execute(
                select(
                    Evento.id,
                    Evento.nome,
                    Evento.data_inicio,
                    Evento.data_fim,
                    Evento.status,
                    Evento.ativo,
                    receita_sum,
                    despesa_sum,
                    func.count(LancamentoFinanceiro.id).label("qtd_lancamentos"),
                )
                .outerjoin(LancamentoFinanceiro, LancamentoFinanceiro.evento_id == Evento.id)
                .where(*event_filters)
                .group_by(
                    Evento.id,
                    Evento.nome,
                    Evento.data_inicio,
                    Evento.data_fim,
                    Evento.status,
                    Evento.ativo,
                )
                .order_by(Evento.data_inicio.asc(), Evento.id.asc())
            )
        ).all()

        eventos: list[dict[str, Any]] = []
        evento_ids: list[int] = []
        monthly: dict[int, dict[str, Any]] = {
            m: {
                "mes": m,
                "mes_label": MONTH_LABELS[m - 1],
                "qtd_eventos": 0,
                "total_receitas": Decimal("0.00"),
                "total_despesas": Decimal("0.00"),
                "resultado_liquido": Decimal("0.00"),
            }
            for m in range(1, 13)
        }

        total_receitas = Decimal("0.00")
        total_despesas = Decimal("0.00")
        total_lancamentos = 0
        eventos_positivos = 0
        eventos_negativos = 0

        for row in event_rows:
            rec = _quantize_money(Decimal(str(row.total_receitas or 0)))
            desp = _quantize_money(Decimal(str(row.total_despesas or 0)))
            resultado = rec - desp
            qtd = int(row.qtd_lancamentos or 0)

            evento_ids.append(int(row.id))
            total_receitas += rec
            total_despesas += desp
            total_lancamentos += qtd
            if resultado > 0:
                eventos_positivos += 1
            elif resultado < 0:
                eventos_negativos += 1

            eventos.append(
                {
                    "evento_id": int(row.id),
                    "nome": row.nome,
                    "data_inicio": row.data_inicio,
                    "data_fim": row.data_fim,
                    "status": row.status,
                    "ativo": bool(row.ativo),
                    "total_receitas": rec,
                    "total_despesas": desp,
                    "resultado_liquido": resultado,
                    "margem_percentual": _calc_margin(resultado, rec),
                    "qtd_lancamentos": qtd,
                }
            )

            bucket = monthly[_local_month(row.data_inicio)]
            bucket["qtd_eventos"] += 1
            bucket["total_receitas"] += rec
            bucket["total_despesas"] += desp
            bucket["resultado_liquido"] += resultado

        receitas_cat, despesas_cat = await AnnualReportService._categories_breakdown(session, evento_ids)
        por_forma = await AnnualReportService._payment_methods_breakdown(session, evento_ids)

        resultado_anual = total_receitas - total_despesas
        total_eventos = len(eventos)
        ticket_medio = (
            _quantize_money(resultado_anual / Decimal(total_eventos)) if total_eventos > 0 else Decimal("0.00")
        )

        return {
            "ano": target_year,
            "anos_disponiveis": anos_ordenados,
            "incluir_inativos": incluir_inativos,
            "total_eventos": total_eventos,
            "eventos_positivos": eventos_positivos,
            "eventos_negativos": eventos_negativos,
            "total_lancamentos": total_lancamentos,
            "total_receitas": total_receitas,
            "total_despesas": total_despesas,
            "resultado_liquido": resultado_anual,
            "margem_percentual": _calc_margin(resultado_anual, total_receitas),
            "ticket_medio_resultado": ticket_medio,
            "eventos": eventos,
            "por_mes": [monthly[m] for m in range(1, 13)],
            "receitas_por_categoria": receitas_cat,
            "despesas_por_categoria": despesas_cat,
            "por_forma_pagamento": por_forma,
        }

    @staticmethod
    async def _categories_breakdown(
        session: AsyncSession,
        evento_ids: list[int],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        if not evento_ids:
            return [], []

        rows = (
            await session.execute(
                select(
                    LancamentoFinanceiro.tipo,
                    func.coalesce(CategoriaFinanceira.nome, "Sem categoria").label("cat_nome"),
                    func.coalesce(func.sum(LancamentoFinanceiro.valor), 0).label("total"),
                )
                .outerjoin(CategoriaFinanceira, LancamentoFinanceiro.categoria_id == CategoriaFinanceira.id)
                .where(LancamentoFinanceiro.evento_id.in_(evento_ids))
                .group_by(LancamentoFinanceiro.tipo, CategoriaFinanceira.nome)
                .order_by(func.sum(LancamentoFinanceiro.valor).desc())
            )
        ).all()

        receitas: list[dict[str, Any]] = []
        despesas: list[dict[str, Any]] = []
        for row in rows:
            item = {
                "categoria": str(row.cat_nome),
                "total": _quantize_money(Decimal(str(row.total or 0))),
            }
            if row.tipo == LancamentoFinanceiro.RECEITA:
                receitas.append(item)
            else:
                despesas.append(item)
        return receitas, despesas

    @staticmethod
    async def _payment_methods_breakdown(
        session: AsyncSession,
        evento_ids: list[int],
    ) -> list[dict[str, Any]]:
        if not evento_ids:
            return []

        rows = (
            await session.execute(
                select(
                    LancamentoFinanceiro.forma_pagamento,
                    LancamentoFinanceiro.tipo,
                    func.coalesce(func.sum(LancamentoFinanceiro.valor), 0).label("total"),
                )
                .where(LancamentoFinanceiro.evento_id.in_(evento_ids))
                .group_by(LancamentoFinanceiro.forma_pagamento, LancamentoFinanceiro.tipo)
            )
        ).all()

        aggr: dict[str, dict[str, Decimal]] = {}
        for row in rows:
            entry = aggr.setdefault(
                str(row.forma_pagamento),
                {"receitas": Decimal("0.00"), "despesas": Decimal("0.00")},
            )
            val = _quantize_money(Decimal(str(row.total or 0)))
            if row.tipo == LancamentoFinanceiro.RECEITA:
                entry["receitas"] += val
            else:
                entry["despesas"] += val

        return [
            {
                "forma_pagamento": forma,
                "receitas": aggr[forma]["receitas"],
                "despesas": aggr[forma]["despesas"],
                "total": aggr[forma]["receitas"] - aggr[forma]["despesas"],
            }
            for forma in sorted(aggr)
        ]
