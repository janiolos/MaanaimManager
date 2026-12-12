"""Serviços do módulo lodging.

Inclui as 7 regras de validação de ReservaChale (transplantadas de `clean()` do Django
para `ReservaChaleService.validar_periodo`) e as 3 regras de AcaoChale.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.exc import NoResultFound
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import Evento
from app.finance.models import LancamentoFinanceiro
from app.lodging.models import AcaoChale, Chale, ReservaChale
from app.lodging.schemas import ChaleCreate, ChaleUpdate, ReservaCreate, ReservaUpdate

# ============================ Chale ============================


class ChaleService:
    @staticmethod
    async def list(session: AsyncSession, status: str | None = None) -> Sequence[Chale]:
        stmt = select(Chale).order_by(Chale.codigo)
        if status:
            stmt = stmt.where(Chale.status == status)
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def get(session: AsyncSession, chale_id: int) -> Chale:
        c = await session.get(Chale, chale_id)
        if c is None:
            raise NoResultFound(f"Chalé {chale_id} não encontrado")
        return c

    @staticmethod
    async def create(session: AsyncSession, payload: ChaleCreate) -> Chale:
        c = Chale(**payload.model_dump())
        session.add(c)
        await session.flush()
        return c

    @staticmethod
    async def update(session: AsyncSession, chale: Chale, payload: ChaleUpdate) -> Chale:
        for k, v in payload.model_dump(exclude_unset=True).items():
            setattr(chale, k, v)
        await session.flush()
        return chale

    @staticmethod
    async def delete(session: AsyncSession, chale: Chale) -> None:
        await session.delete(chale)
        await session.flush()


# ============================ Reserva ============================


class ReservaChaleService:
    @staticmethod
    async def _validate_periodo(
        session: AsyncSession,
        *,
        chale_id: int,
        evento_id: int,
        data_entrada: date,
        data_saida: date,
        total_hospedes: int,
        possui_necessidade_especial: bool,
        detalhes_necessidade_especial: str,
        exclude_reserva_id: int | None = None,
    ) -> None:
        """7 regras de validação - replica o `ReservaChale.clean()` do Django."""
        # 1. período obrigatório
        if not data_entrada or not data_saida:
            raise ValueError("Informe o período da reserva (data_entrada + data_saida)")

        # 2. data_saida > data_entrada
        if data_saida <= data_entrada:
            raise ValueError("A data de saída deve ser maior que a de entrada")

        # 3. detalhes de necessidade especial obrigatórios
        if possui_necessidade_especial and not detalhes_necessidade_especial.strip():
            raise ValueError(
                "Detalhe as necessidades especiais para suporte da equipe"
            )

        # Lock no chalé serializa checagem de conflitos e evita overbooking concorrente
        chale = (
            await session.execute(
                select(Chale).where(Chale.id == chale_id).with_for_update()
            )
        ).scalar_one_or_none()
        if chale is None:
            raise ValueError("Chalé não encontrado")

        # 4. capacidade
        if total_hospedes > chale.capacidade:
            raise ValueError(
                f"Total de hóspedes ({total_hospedes}) excede a capacidade do chalé ({chale.capacidade})"
            )

        # 5. status do chalé
        if chale.status != Chale.ATIVO:
            raise ValueError("Chalé indisponível para reserva")

        # 6. conflito com outra ReservaChale ativa (overlap half-open)
        conflito_stmt = (
            select(ReservaChale)
            .where(
                ReservaChale.evento_id == evento_id,
                ReservaChale.chale_id == chale_id,
                ReservaChale.status.in_(ReservaChale.STATUS_ATIVOS),
                ReservaChale.data_entrada < data_saida,
                ReservaChale.data_saida > data_entrada,
            )
        )
        if exclude_reserva_id is not None:
            conflito_stmt = conflito_stmt.where(ReservaChale.id != exclude_reserva_id)
        conflito = (await session.execute(conflito_stmt)).scalars().first()
        if conflito is not None:
            raise ValueError(
                f"Chalé já reservado para este período (reserva #{conflito.id}, "
                f"{conflito.data_entrada} → {conflito.data_saida})"
            )

        # 7. conflito com AcaoChale ativa (bloqueio/manutenção)
        acao_stmt = (
            select(AcaoChale)
            .where(
                AcaoChale.evento_id == evento_id,
                AcaoChale.chale_id == chale_id,
                AcaoChale.ativo.is_(True),
                AcaoChale.data_inicio < data_saida,
                AcaoChale.data_fim > data_entrada,
            )
        )
        acao = (await session.execute(acao_stmt)).scalars().first()
        if acao is not None:
            raise ValueError(
                f"Existe {acao.tipo.lower()} no período ({acao.data_inicio} → {acao.data_fim})"
            )

    @staticmethod
    async def list(
        session: AsyncSession,
        evento_id: int,
        *,
        status: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> tuple[Sequence[ReservaChale], int]:
        filters = [ReservaChale.evento_id == evento_id]
        if status:
            filters.append(ReservaChale.status == status)
        total = (
            await session.execute(
                select(func.count()).select_from(ReservaChale).where(*filters)
            )
        ).scalar_one()
        stmt = (
            select(ReservaChale)
            .where(*filters)
            .order_by(ReservaChale.criado_em.desc(), ReservaChale.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return (await session.execute(stmt)).scalars().all(), total

    @staticmethod
    async def get(session: AsyncSession, reserva_id: int) -> ReservaChale:
        r = await session.get(ReservaChale, reserva_id)
        if r is None:
            raise NoResultFound(f"Reserva {reserva_id} não encontrada")
        return r

    @staticmethod
    async def create(
        session: AsyncSession,
        evento_id: int,
        payload: ReservaCreate,
        user_id: int,
    ) -> ReservaChale:
        evento = await session.get(Evento, evento_id)
        if evento is None:
            raise ValueError("Evento não encontrado")
        if evento.fechado or evento.status == Evento.ENCERRADO:
            raise ValueError("Evento encerrado - reservas bloqueadas")

        total_hospedes = payload.qtd_pessoas + payload.qtd_criancas
        await ReservaChaleService._validate_periodo(
            session,
            chale_id=payload.chale_id,
            evento_id=evento_id,
            data_entrada=payload.data_entrada,
            data_saida=payload.data_saida,
            total_hospedes=total_hospedes,
            possui_necessidade_especial=payload.possui_necessidade_especial,
            detalhes_necessidade_especial=payload.detalhes_necessidade_especial,
        )

        reserva = ReservaChale(
            evento_id=evento_id,
            criado_por_id=user_id,
            **payload.model_dump(),
        )
        session.add(reserva)
        await session.flush()

        # Se pago + forma_pagamento + conta, cria LancamentoFinanceiro RECEITA
        if (
            reserva.pago
            and reserva.forma_pagamento
            and reserva.conta_id is not None
            and reserva.valor_adicional > 0
        ):
            await ReservaChaleService._gerar_lancamento(session, reserva, user_id)
        return reserva

    @staticmethod
    async def update(
        session: AsyncSession,
        reserva: ReservaChale,
        payload: ReservaUpdate,
        user_id: int,
    ) -> ReservaChale:
        evento = await session.get(Evento, reserva.evento_id)
        if evento and (evento.fechado or evento.status == Evento.ENCERRADO):
            raise ValueError("Evento encerrado - reservas bloqueadas")

        if reserva.status == ReservaChale.CANCELADA:
            raise ValueError("Reserva cancelada não pode ser editada")

        data = payload.model_dump(exclude_unset=True)
        # valida novo período se algum campo crítico mudou
        campos_criticos = {"chale_id", "data_entrada", "data_saida", "qtd_pessoas", "qtd_criancas",
                          "possui_necessidade_especial", "detalhes_necessidade_especial"}
        if campos_criticos & data.keys():
            novo_chale_id = data.get("chale_id", reserva.chale_id)
            nova_entrada = data.get("data_entrada", reserva.data_entrada)
            nova_saida = data.get("data_saida", reserva.data_saida)
            nova_qtd = data.get("qtd_pessoas", reserva.qtd_pessoas)
            nova_qtd_criancas = data.get("qtd_criancas", reserva.qtd_criancas)
            nova_necessidade = data.get("possui_necessidade_especial", reserva.possui_necessidade_especial)
            novos_detalhes = data.get("detalhes_necessidade_especial", reserva.detalhes_necessidade_especial)
            if nova_entrada is not None and nova_saida is not None:
                await ReservaChaleService._validate_periodo(
                    session,
                    chale_id=novo_chale_id,
                    evento_id=reserva.evento_id,
                    data_entrada=nova_entrada,
                    data_saida=nova_saida,
                    total_hospedes=nova_qtd + nova_qtd_criancas,
                    possui_necessidade_especial=nova_necessidade,
                    detalhes_necessidade_especial=novos_detalhes,
                    exclude_reserva_id=reserva.id,
                )

        for k, v in data.items():
            setattr(reserva, k, v)
        reserva.atualizado_por_id = user_id
        await session.flush()

        # se passou a pago e tem lancamento, criar
        if (
            reserva.pago
            and reserva.forma_pagamento
            and reserva.conta_id is not None
            and reserva.valor_adicional > 0
            and reserva.lancamento_financeiro_id is None
        ):
            await ReservaChaleService._gerar_lancamento(session, reserva, user_id)
        return reserva

    @staticmethod
    async def cancelar(session: AsyncSession, reserva: ReservaChale) -> ReservaChale:
        evento = await session.get(Evento, reserva.evento_id)
        if evento and (evento.fechado or evento.status == Evento.ENCERRADO):
            raise ValueError("Evento encerrado - reservas bloqueadas")

        if reserva.status == ReservaChale.CANCELADA:
            raise ValueError("Reserva já está cancelada")
        reserva.status = ReservaChale.CANCELADA
        await session.flush()
        return reserva

    @staticmethod
    async def _gerar_lancamento(
        session: AsyncSession,
        reserva: ReservaChale,
        user_id: int,
    ) -> None:
        """Cria LancamentoFinanceiro RECEITA categoria 'Hospedagem' (cria se faltar)."""
        from sqlalchemy import select as _sel

        from app.finance.models import CategoriaFinanceira, ContaCaixa

        cat = (
            await session.execute(
                _sel(CategoriaFinanceira).where(
                    CategoriaFinanceira.nome == "Hospedagem",
                    CategoriaFinanceira.tipo == LancamentoFinanceiro.RECEITA,
                )
            )
        ).scalar_one_or_none()
        if cat is None:
            cat = CategoriaFinanceira(nome="Hospedagem", tipo=LancamentoFinanceiro.RECEITA)
            session.add(cat)
            await session.flush()

        if await session.get(ContaCaixa, reserva.conta_id) is None:
            raise ValueError("Conta de caixa não encontrada")

        lancamento = LancamentoFinanceiro(
            evento_id=reserva.evento_id,
            tipo=LancamentoFinanceiro.RECEITA,
            categoria_id=cat.id,
            conta_id=reserva.conta_id,
            data=reserva.data_entrada,
            descricao=f"Hospedagem {reserva.chale.codigo} - {reserva.responsavel_nome}",
            valor=reserva.valor_adicional,
            forma_pagamento=reserva.forma_pagamento,
            criado_por_id=user_id,
            setor_origem="lodging",
            pessoa=reserva.responsavel_nome,
        )
        session.add(lancamento)
        await session.flush()
        reserva.lancamento_financeiro_id = lancamento.id
        await session.flush()


from app.lodging.acao_mapa_services import (  # noqa: E402
    AcaoChaleService,
    LodgingDashboardService,
    MapaService,
)

__all__ = [
    "AcaoChaleService",
    "ChaleService",
    "LodgingDashboardService",
    "MapaService",
    "ReservaChaleService",
]