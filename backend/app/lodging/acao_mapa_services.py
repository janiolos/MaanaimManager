"""Serviços de ações, dashboard e mapa de chalés do módulo lodging."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import NoResultFound
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import Evento
from app.lodging.models import AcaoChale, Chale, ReservaChale
from app.lodging.schemas import AcaoCreate, AcaoUpdate, ChaleOut, MapaCell


class AcaoChaleService:
    @staticmethod
    async def _validate_periodo(
        session: AsyncSession,
        *,
        chale_id: int,
        evento_id: int,
        data_inicio: date,
        data_fim: date,
        exclude_acao_id: int | None = None,
    ) -> None:
        if data_fim <= data_inicio:
            raise ValueError("Data final deve ser maior que data inicial")

        chale = (
            await session.execute(select(Chale).where(Chale.id == chale_id).with_for_update())
        ).scalar_one_or_none()
        if chale is None:
            raise ValueError("Chalé não encontrado")

        conflito_reserva = (
            await session.execute(
                select(ReservaChale).where(
                    ReservaChale.evento_id == evento_id,
                    ReservaChale.chale_id == chale_id,
                    ReservaChale.status.in_(ReservaChale.STATUS_ATIVOS),
                    ReservaChale.data_entrada < data_fim,
                    ReservaChale.data_saida > data_inicio,
                )
            )
        ).scalars().first()
        if conflito_reserva is not None:
            raise ValueError(f"Existe reserva ativa no período (reserva #{conflito_reserva.id})")

        stmt_acao = select(AcaoChale).where(
            AcaoChale.evento_id == evento_id,
            AcaoChale.chale_id == chale_id,
            AcaoChale.ativo.is_(True),
            AcaoChale.data_inicio < data_fim,
            AcaoChale.data_fim > data_inicio,
        )
        if exclude_acao_id is not None:
            stmt_acao = stmt_acao.where(AcaoChale.id != exclude_acao_id)
        conflito_acao = (await session.execute(stmt_acao)).scalars().first()
        if conflito_acao is not None:
            raise ValueError(f"Já existe bloqueio/manutenção no período (ação #{conflito_acao.id})")

    @staticmethod
    async def list(
        session: AsyncSession,
        evento_id: int,
        *,
        ativo: bool | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> tuple[Sequence[AcaoChale], int]:
        filters = [AcaoChale.evento_id == evento_id]
        if ativo is not None:
            filters.append(AcaoChale.ativo.is_(ativo))
        total = (await session.execute(select(func.count()).select_from(AcaoChale).where(*filters))).scalar_one()
        stmt = (
            select(AcaoChale)
            .where(*filters)
            .order_by(AcaoChale.data_inicio.desc(), AcaoChale.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return (await session.execute(stmt)).scalars().all(), total

    @staticmethod
    async def get(session: AsyncSession, acao_id: int) -> AcaoChale:
        acao = await session.get(AcaoChale, acao_id)
        if acao is None:
            raise NoResultFound(f"Ação {acao_id} não encontrada")
        return acao

    @staticmethod
    async def create(
        session: AsyncSession,
        evento_id: int,
        payload: AcaoCreate,
        user_id: int,
    ) -> AcaoChale:
        evento = await session.get(Evento, evento_id)
        if evento is None:
            raise ValueError("Evento não encontrado")
        if evento.fechado or evento.status == Evento.ENCERRADO:
            raise ValueError("Evento encerrado - ações bloqueadas")

        await AcaoChaleService._validate_periodo(
            session,
            chale_id=payload.chale_id,
            evento_id=evento_id,
            data_inicio=payload.data_inicio,
            data_fim=payload.data_fim,
        )
        acao = AcaoChale(evento_id=evento_id, criado_por_id=user_id, **payload.model_dump())
        session.add(acao)
        await session.flush()
        return acao

    @staticmethod
    async def update(
        session: AsyncSession,
        acao: AcaoChale,
        payload: AcaoUpdate,
        user_id: int,
    ) -> AcaoChale:
        evento = await session.get(Evento, acao.evento_id)
        if evento and (evento.fechado or evento.status == Evento.ENCERRADO):
            raise ValueError("Evento encerrado - ações bloqueadas")

        data = payload.model_dump(exclude_unset=True)
        if {"chale_id", "data_inicio", "data_fim"} & data.keys():
            novo_chale = data.get("chale_id", acao.chale_id)
            novo_ini = data.get("data_inicio", acao.data_inicio)
            novo_fim = data.get("data_fim", acao.data_fim)
            if novo_ini is not None and novo_fim is not None:
                await AcaoChaleService._validate_periodo(
                    session,
                    chale_id=novo_chale,
                    evento_id=acao.evento_id,
                    data_inicio=novo_ini,
                    data_fim=novo_fim,
                    exclude_acao_id=acao.id,
                )
        for k, v in data.items():
            setattr(acao, k, v)
        acao.atualizado_por_id = user_id
        await session.flush()
        return acao

    @staticmethod
    async def cancelar(session: AsyncSession, acao: AcaoChale) -> AcaoChale:
        evento = await session.get(Evento, acao.evento_id)
        if evento and (evento.fechado or evento.status == Evento.ENCERRADO):
            raise ValueError("Evento encerrado - ações bloqueadas")
        if not acao.ativo:
            raise ValueError("Ação já está inativa")
        acao.ativo = False
        await session.flush()
        return acao


class LodgingDashboardService:
    @staticmethod
    async def dashboard(session: AsyncSession, evento_id: int) -> dict[str, object]:
        total_chales = (await session.execute(select(func.count()).select_from(Chale))).scalar_one()
        chales_ativos = (
            await session.execute(select(func.count()).select_from(Chale).where(Chale.status == Chale.ATIVO))
        ).scalar_one()
        chales_manut = (
            await session.execute(
                select(func.count()).select_from(Chale).where(Chale.status == Chale.MANUTENCAO)
            )
        ).scalar_one()
        reservas_ativas = (
            await session.execute(
                select(func.count())
                .select_from(ReservaChale)
                .where(
                    ReservaChale.evento_id == evento_id,
                    ReservaChale.status.in_(ReservaChale.STATUS_ATIVOS),
                )
            )
        ).scalar_one()
        reservas_conf = (
            await session.execute(
                select(func.count())
                .select_from(ReservaChale)
                .where(
                    ReservaChale.evento_id == evento_id,
                    ReservaChale.status == ReservaChale.CONFIRMADA,
                )
            )
        ).scalar_one()
        acoes_ativas = (
            await session.execute(
                select(func.count())
                .select_from(AcaoChale)
                .where(AcaoChale.evento_id == evento_id, AcaoChale.ativo.is_(True))
            )
        ).scalar_one()
        return {
            "total_chales": total_chales,
            "chales_ativos": chales_ativos,
            "chales_manutencao": chales_manut,
            "reservas_ativas": reservas_ativas,
            "reservas_confirmadas": reservas_conf,
            "acoes_ativas": acoes_ativas,
        }


class MapaService:
    """Mapa/timeline semanal: para cada chalé x dia, indica Reserva/Acao/Livre."""

    @staticmethod
    async def gerar(
        session: AsyncSession,
        evento_id: int,
        *,
        data_inicio: date | None = None,
        dias: int = 14,
    ) -> dict[str, object]:
        from app.lodging.services import ChaleService

        chales = await ChaleService.list(session)
        inicio = data_inicio or date.today()
        lista_dias = [inicio + timedelta(days=i) for i in range(dias)]
        fim = lista_dias[-1]

        reservas = (
            await session.execute(
                select(ReservaChale).where(
                    ReservaChale.evento_id == evento_id,
                    ReservaChale.status.in_(ReservaChale.STATUS_ATIVOS),
                    ReservaChale.data_entrada <= fim,
                    ReservaChale.data_saida >= inicio,
                )
            )
        ).scalars().all()

        acoes = (
            await session.execute(
                select(AcaoChale).where(
                    AcaoChale.evento_id == evento_id,
                    AcaoChale.ativo.is_(True),
                    AcaoChale.data_inicio <= fim,
                    AcaoChale.data_fim >= inicio,
                )
            )
        ).scalars().all()

        celulas: list[list[MapaCell]] = []
        for chale in chales:
            linha: list[MapaCell] = []
            for d in lista_dias:
                reserva = next(
                    (
                        r
                        for r in reservas
                        if r.chale_id == chale.id
                        and r.data_entrada is not None
                        and r.data_saida is not None
                        and r.data_entrada <= d < r.data_saida
                    ),
                    None,
                )
                if reserva is not None:
                    linha.append(
                        MapaCell(
                            chale_id=chale.id,
                            chale_codigo=chale.codigo,
                            data=d,
                            tipo="RESERVA",
                            label=reserva.responsavel_nome,
                            reserva_id=reserva.id,
                        )
                    )
                    continue
                acao = next(
                    (a for a in acoes if a.chale_id == chale.id and a.data_inicio <= d < a.data_fim),
                    None,
                )
                if acao is not None:
                    linha.append(
                        MapaCell(
                            chale_id=chale.id,
                            chale_codigo=chale.codigo,
                            data=d,
                            tipo="ACAO",
                            label=f"{acao.tipo}: {acao.titulo}",
                            acao_id=acao.id,
                        )
                    )
                    continue
                linha.append(
                    MapaCell(chale_id=chale.id, chale_codigo=chale.codigo, data=d, tipo="LIVRE", label="")
                )
            celulas.append(linha)

        return {
            "chales": [ChaleOut.model_validate(c) for c in chales],
            "dias": lista_dias,
            "celulas": celulas,
        }
