"""Serviços do módulo finance - extraídos de apps/finance/views/* do Django."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.exc import NoResultFound
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import Evento
from app.finance.models import (
    CategoriaFinanceira,
    ContaCaixa,
    LancamentoFinanceiro,
)
from app.finance.schemas import LancamentoCreate, LancamentoUpdate


class CategoriaService:
    @staticmethod
    async def list(session: AsyncSession, tipo: str | None = None) -> Sequence[CategoriaFinanceira]:
        stmt = select(CategoriaFinanceira).order_by(CategoriaFinanceira.nome)
        if tipo:
            stmt = stmt.where(CategoriaFinanceira.tipo == tipo)
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def get(session: AsyncSession, cat_id: int) -> CategoriaFinanceira:
        cat = await session.get(CategoriaFinanceira, cat_id)
        if cat is None:
            raise NoResultFound(f"Categoria {cat_id} não encontrada")
        return cat

    @staticmethod
    async def create(session: AsyncSession, nome: str, tipo: str) -> CategoriaFinanceira:
        cat = CategoriaFinanceira(nome=nome, tipo=tipo)
        session.add(cat)
        await session.flush()
        return cat

    @staticmethod
    async def update(
        session: AsyncSession,
        cat: CategoriaFinanceira,
        payload: dict[str, Any],
    ) -> CategoriaFinanceira:
        for k, v in payload.items():
            if v is not None:
                setattr(cat, k, v)
        await session.flush()
        return cat

    @staticmethod
    async def delete(session: AsyncSession, cat: CategoriaFinanceira) -> None:
        await session.delete(cat)
        await session.flush()


class ContaService:
    @staticmethod
    async def list(session: AsyncSession, apenas_ativos: bool = True) -> Sequence[ContaCaixa]:
        stmt = select(ContaCaixa).order_by(ContaCaixa.nome)
        if apenas_ativos:
            stmt = stmt.where(ContaCaixa.ativo.is_(True))
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def get(session: AsyncSession, conta_id: int) -> ContaCaixa:
        conta = await session.get(ContaCaixa, conta_id)
        if conta is None:
            raise NoResultFound(f"Conta {conta_id} não encontrada")
        return conta

    @staticmethod
    async def create(session: AsyncSession, nome: str, ativo: bool = True) -> ContaCaixa:
        conta = ContaCaixa(nome=nome, ativo=ativo)
        session.add(conta)
        await session.flush()
        return conta

    @staticmethod
    async def update(
        session: AsyncSession,
        conta: ContaCaixa,
        payload: dict[str, Any],
    ) -> ContaCaixa:
        for k, v in payload.items():
            if v is not None:
                setattr(conta, k, v)
        await session.flush()
        return conta

    @staticmethod
    async def delete(session: AsyncSession, conta: ContaCaixa) -> None:
        await session.delete(conta)
        await session.flush()


class LancamentoService:
    """Operações de LancamentoFinanceiro escopadas por evento."""

    @staticmethod
    async def list(
        session: AsyncSession,
        evento_id: int,
        *,
        tipo: str | None = None,
        categoria_id: int | None = None,
        conta_id: int | None = None,
        data_inicio: date | None = None,
        data_fim: date | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[Sequence[LancamentoFinanceiro], int]:
        """Retorna (items, total) paginado."""
        filters = [LancamentoFinanceiro.evento_id == evento_id]
        if tipo:
            filters.append(LancamentoFinanceiro.tipo == tipo)
        if categoria_id:
            filters.append(LancamentoFinanceiro.categoria_id == categoria_id)
        if conta_id:
            filters.append(LancamentoFinanceiro.conta_id == conta_id)
        if data_inicio:
            filters.append(LancamentoFinanceiro.data >= data_inicio)
        if data_fim:
            filters.append(LancamentoFinanceiro.data <= data_fim)

        count_stmt = select(func.count()).select_from(LancamentoFinanceiro).where(*filters)
        total = (await session.execute(count_stmt)).scalar_one()

        stmt = (
            select(LancamentoFinanceiro)
            .where(*filters)
            .order_by(LancamentoFinanceiro.data.desc(), LancamentoFinanceiro.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = (await session.execute(stmt)).scalars().all()
        return items, total

    @staticmethod
    async def get(session: AsyncSession, lancamento_id: int) -> LancamentoFinanceiro:
        lanc = await session.get(LancamentoFinanceiro, lancamento_id)
        if lanc is None:
            raise NoResultFound(f"Lançamento {lancamento_id} não encontrado")
        return lanc

    @staticmethod
    async def create(
        session: AsyncSession,
        evento_id: int,
        payload: LancamentoCreate,
        user_id: int,
    ) -> LancamentoFinanceiro:
        evento = await session.get(Evento, evento_id)
        if evento is None:
            raise ValueError("Evento não encontrado")
        if evento.fechado or evento.status == Evento.ENCERRADO:
            raise ValueError("Evento encerrado - lançamentos bloqueados")

        # validação cruzada: categoria.tipo == tipo
        cat = await session.get(CategoriaFinanceira, payload.categoria_id)
        if cat is None:
            raise ValueError("Categoria não encontrada")
        if cat.tipo != payload.tipo:
            raise ValueError(f"Categoria '{cat.nome}' é do tipo {cat.tipo}, incompatível com {payload.tipo}")
        if await session.get(ContaCaixa, payload.conta_id) is None:
            raise ValueError("Conta de caixa não encontrada")

        lanc = LancamentoFinanceiro(
            evento_id=evento_id,
            criado_por_id=user_id,
            **payload.model_dump(),
        )
        lanc.anexos = []
        session.add(lanc)
        await session.flush()
        return lanc

    @staticmethod
    async def update(
        session: AsyncSession,
        lancamento: LancamentoFinanceiro,
        payload: LancamentoUpdate,
        user_id: int,
    ) -> LancamentoFinanceiro:
        evento = await session.get(Evento, lancamento.evento_id)
        if evento and (evento.fechado or evento.status == Evento.ENCERRADO):
            raise ValueError("Evento encerrado - lançamentos bloqueados")

        data = payload.model_dump(exclude_unset=True)
        if "categoria_id" in data and data["categoria_id"] is not None:
            cat = await session.get(CategoriaFinanceira, data["categoria_id"])
            if cat is None:
                raise ValueError("Categoria não encontrada")
            novo_tipo = data.get("tipo", lancamento.tipo)
            if cat.tipo != novo_tipo:
                raise ValueError(
                    f"Categoria '{cat.nome}' é do tipo {cat.tipo}, incompatível com {novo_tipo}"
                )
        for key, value in data.items():
            setattr(lancamento, key, value)
        lancamento.atualizado_por_id = user_id
        lancamento.atualizado_em = datetime.now(UTC)
        await session.flush()
        return lancamento

    @staticmethod
    async def delete(session: AsyncSession, lancamento: LancamentoFinanceiro) -> None:
        evento = await session.get(Evento, lancamento.evento_id)
        if evento and (evento.fechado or evento.status == Evento.ENCERRADO):
            raise ValueError("Evento encerrado - lançamentos bloqueados")

        await session.delete(lancamento)
        await session.flush()

    @staticmethod
    async def dashboard(
        session: AsyncSession,
        evento_id: int,
    ) -> dict[str, object]:
        """KPIs agregados em SQL por evento."""
        totals_row = (
            await session.execute(
                select(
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
                    func.count(LancamentoFinanceiro.id).label("total_lancamentos"),
                ).where(LancamentoFinanceiro.evento_id == evento_id)
            )
        ).one()

        receitas = Decimal(str(totals_row.receitas or 0))
        despesas = Decimal(str(totals_row.despesas or 0))
        total_lancamentos = int(totals_row.total_lancamentos or 0)

        forma_rows = (
            await session.execute(
                select(
                    LancamentoFinanceiro.forma_pagamento,
                    func.coalesce(func.sum(LancamentoFinanceiro.valor), 0).label("total"),
                )
                .where(LancamentoFinanceiro.evento_id == evento_id)
                .group_by(LancamentoFinanceiro.forma_pagamento)
            )
        ).all()
        por_forma: dict[str, Decimal] = {
            row.forma_pagamento: Decimal(str(row.total or 0)) for row in forma_rows
        }

        cat_rows = (
            await session.execute(
                select(
                    CategoriaFinanceira.nome,
                    func.coalesce(func.sum(LancamentoFinanceiro.valor), 0).label("total"),
                )
                .join(CategoriaFinanceira, LancamentoFinanceiro.categoria_id == CategoriaFinanceira.id)
                .where(LancamentoFinanceiro.evento_id == evento_id)
                .group_by(CategoriaFinanceira.nome)
            )
        ).all()
        por_cat: dict[str, Decimal] = {row.nome: Decimal(str(row.total or 0)) for row in cat_rows}

        return {
            "receitas": receitas,
            "despesas": despesas,
            "saldo": receitas - despesas,
            "total_lancamentos": total_lancamentos,
            "por_forma_pagamento": por_forma,
            "por_categoria": por_cat,
        }


from app.finance.annual_report_service import AnnualReportService  # noqa: E402
from app.finance.report_service import ReportService  # noqa: E402

__all__ = [
    "AnnualReportService",
    "CategoriaService",
    "ContaService",
    "LancamentoService",
    "ReportService",
]