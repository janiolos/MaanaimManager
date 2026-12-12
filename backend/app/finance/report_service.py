"""Serviço de relatórios financeiros (DRE, fluxo de caixa, conciliação e relatório oficial)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.finance.models import CategoriaFinanceira, LancamentoFinanceiro


class ReportService:
    """Relatórios financeiros — DRE, fluxo de caixa, conciliação e relatório oficial."""

    @staticmethod
    def _date_filters(
        evento_id: int,
        *,
        data_inicio: date | None = None,
        data_fim: date | None = None,
    ) -> list[Any]:
        filters: list[Any] = [LancamentoFinanceiro.evento_id == evento_id]
        if data_inicio:
            filters.append(LancamentoFinanceiro.data >= data_inicio)
        if data_fim:
            filters.append(LancamentoFinanceiro.data <= data_fim)
        return filters

    @staticmethod
    def _build_base_stmt(
        evento_id: int, *, data_inicio: date | None = None, data_fim: date | None = None
    ) -> Any:
        return select(LancamentoFinanceiro).where(
            *ReportService._date_filters(evento_id, data_inicio=data_inicio, data_fim=data_fim)
        )

    @staticmethod
    async def dre(
        session: AsyncSession,
        evento_id: int,
        *,
        data_inicio: date | None = None,
        data_fim: date | None = None,
    ) -> dict[str, object]:
        """DRE — agrega receitas/despesas por categoria no período, com total e margem."""
        filters = ReportService._date_filters(evento_id, data_inicio=data_inicio, data_fim=data_fim)

        rec_agg = await session.execute(
            select(func.coalesce(func.sum(LancamentoFinanceiro.valor), 0)).where(
                *filters, LancamentoFinanceiro.tipo == LancamentoFinanceiro.RECEITA
            )
        )
        total_receitas = Decimal(str(rec_agg.scalar_one() or 0))

        desp_agg = await session.execute(
            select(func.coalesce(func.sum(LancamentoFinanceiro.valor), 0)).where(
                *filters, LancamentoFinanceiro.tipo == LancamentoFinanceiro.DESPESA
            )
        )
        total_despesas = Decimal(str(desp_agg.scalar_one() or 0))

        resultado = total_receitas - total_despesas
        margem = (float(resultado) / float(total_receitas)) * 100 if total_receitas else None

        rows = await session.execute(
            select(
                LancamentoFinanceiro.tipo,
                func.coalesce(CategoriaFinanceira.nome, "Sem categoria").label("cat_nome"),
                func.sum(LancamentoFinanceiro.valor).label("total"),
            )
            .join(CategoriaFinanceira, LancamentoFinanceiro.categoria_id == CategoriaFinanceira.id)
            .where(*filters)
            .group_by(LancamentoFinanceiro.tipo, CategoriaFinanceira.nome)
            .order_by(func.sum(LancamentoFinanceiro.valor).desc())
        )
        receitas_cat, despesas_cat = [], []
        for row in rows:
            item = {"categoria": row.cat_nome, "total": row.total}
            if row.tipo == LancamentoFinanceiro.RECEITA:
                receitas_cat.append(item)
            else:
                despesas_cat.append(item)

        return {
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            "total_receitas": total_receitas,
            "total_despesas": total_despesas,
            "resultado_liquido": resultado,
            "margem_percentual": margem,
            "receitas_por_categoria": receitas_cat,
            "despesas_por_categoria": despesas_cat,
        }

    @staticmethod
    async def cash_flow(
        session: AsyncSession,
        evento_id: int,
        *,
        data_inicio: date | None = None,
        data_fim: date | None = None,
    ) -> dict[str, object]:
        """Fluxo de caixa diário com saldo acumulado no período."""
        filters = ReportService._date_filters(evento_id, data_inicio=data_inicio, data_fim=data_fim)

        rows = await session.execute(
            select(
                LancamentoFinanceiro.data,
                func.coalesce(
                    func.sum(
                        case(
                            (LancamentoFinanceiro.tipo == LancamentoFinanceiro.RECEITA, LancamentoFinanceiro.valor),
                            else_=0,
                        )
                    ),
                    0,
                ).label("receitas"),
                func.coalesce(
                    func.sum(
                        case(
                            (LancamentoFinanceiro.tipo == LancamentoFinanceiro.DESPESA, LancamentoFinanceiro.valor),
                            else_=0,
                        )
                    ),
                    0,
                ).label("despesas"),
            )
            .where(*filters)
            .group_by(LancamentoFinanceiro.data)
            .order_by(LancamentoFinanceiro.data)
        )

        linhas: list[dict[str, object]] = []
        saldo_acum = Decimal("0")
        total_rec = Decimal("0")
        total_desp = Decimal("0")
        for row in rows:
            rec = Decimal(str(row.receitas or 0))
            desp = Decimal(str(row.despesas or 0))
            saldo_dia = rec - desp
            saldo_acum += saldo_dia
            total_rec += rec
            total_desp += desp
            linhas.append(
                {
                    "data": row.data,
                    "receitas": rec,
                    "despesas": desp,
                    "saldo_dia": saldo_dia,
                    "saldo_acumulado": saldo_acum,
                }
            )

        return {
            "linhas": linhas,
            "total_receitas": total_rec,
            "total_despesas": total_desp,
            "saldo_final": saldo_acum,
        }

    @staticmethod
    async def reconciliation(
        session: AsyncSession,
        evento_id: int,
        *,
        data_inicio: date | None = None,
        data_fim: date | None = None,
    ) -> dict[str, object]:
        """Conciliação por forma de pagamento no período."""
        filters = ReportService._date_filters(evento_id, data_inicio=data_inicio, data_fim=data_fim)

        rows = await session.execute(
            select(
                LancamentoFinanceiro.forma_pagamento,
                LancamentoFinanceiro.tipo,
                func.sum(LancamentoFinanceiro.valor).label("total"),
            )
            .where(*filters)
            .group_by(LancamentoFinanceiro.forma_pagamento, LancamentoFinanceiro.tipo)
        )

        aggr: dict[str, dict[str, Decimal]] = {}
        for row in rows:
            entry = aggr.setdefault(row.forma_pagamento, {"receitas": Decimal("0"), "despesas": Decimal("0")})
            if row.tipo == LancamentoFinanceiro.RECEITA:
                entry["receitas"] += row.total
            else:
                entry["despesas"] += row.total

        linhas = []
        total_rec = Decimal("0")
        total_desp = Decimal("0")
        for forma in sorted(aggr):
            rec = aggr[forma]["receitas"]
            desp = aggr[forma]["despesas"]
            total_rec += rec
            total_desp += desp
            linhas.append(
                {
                    "forma_pagamento": forma,
                    "receitas": rec,
                    "despesas": desp,
                    "total": rec - desp,
                }
            )

        return {
            "linhas": linhas,
            "total_receitas": total_rec,
            "total_despesas": total_desp,
            "saldo": total_rec - total_desp,
        }

    @staticmethod
    async def official_report(
        session: AsyncSession,
        evento_id: int,
        *,
        data_inicio: date | None = None,
        data_fim: date | None = None,
    ) -> dict[str, object]:
        """Relatório oficial — listagem completa com totais, para impressão."""
        base = ReportService._build_base_stmt(evento_id, data_inicio=data_inicio, data_fim=data_fim)

        receitas_rows = await session.execute(
            base.where(LancamentoFinanceiro.tipo == LancamentoFinanceiro.RECEITA).order_by(
                LancamentoFinanceiro.data, LancamentoFinanceiro.id
            )
        )
        despesas_rows = await session.execute(
            base.where(LancamentoFinanceiro.tipo == LancamentoFinanceiro.DESPESA).order_by(
                LancamentoFinanceiro.data, LancamentoFinanceiro.id
            )
        )

        receitas = receitas_rows.scalars().all()
        despesas = despesas_rows.scalars().all()

        total_rec = sum((item.valor for item in receitas), Decimal("0"))
        total_desp = sum((item.valor for item in despesas), Decimal("0"))

        return {
            "receitas": [
                {
                    "id": item.id,
                    "data": item.data,
                    "descricao": item.descricao,
                    "categoria": item.categoria.nome if item.categoria else "",
                    "valor": item.valor,
                    "forma_pagamento": item.forma_pagamento,
                }
                for item in receitas
            ],
            "despesas": [
                {
                    "id": item.id,
                    "data": item.data,
                    "descricao": item.descricao,
                    "categoria": item.categoria.nome if item.categoria else "",
                    "valor": item.valor,
                    "forma_pagamento": item.forma_pagamento,
                }
                for item in despesas
            ],
            "total_receitas": total_rec,
            "total_despesas": total_desp,
            "saldo": total_rec - total_desp,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
        }
