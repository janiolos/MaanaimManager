"""Serviços do módulo inventory.

Críticos:
- `DocumentosService.proximo_numero` - gera números sequenciais REQ/COT/OC-YYYY-NNNNNN
- `EstoqueService.registrar_entrada / aplicar_saida` - média ponderada + lock
- `RequisicaoService.finalizar` - atomic baixa estoque por item com snapshot
- `CotacaoService.aprovar` - cria LancamentoFinanceiro DESPESA + OrdemCompra + entrada em estoque
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import NoResultFound
from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory.models import (
    EntradaEstoque,
    Produto,
    RequisicaoSaida,
    RequisicaoSaidaItem,
)
from app.inventory.schemas import (
    EntradaEstoqueCreate,
    ProdutoCreate,
    ProdutoUpdate,
    RequisicaoCreate,
    RequisicaoUpdate,
)
from app.pos.models import LocalVenda, ProdutoLocal

# ============================ Documentos ============================


class DocumentosService:
    """Geração de números sequenciais por ano (REQ-YYYY-NNNNNN, COT-..., OC-...)."""

    @staticmethod
    async def proximo_numero(
        session: AsyncSession,
        model: Any,
        prefixo: str,
        *,
        ano: int | None = None,
    ) -> str:
        ano = ano or datetime.now(UTC).year
        # MAX(numero) filtrando por prefixo+ano - dorme sobre lock transacional implícito
        stmt = select(func.max(model.numero)).where(model.numero.like(f"{prefixo}-{ano}-%"))
        atual = (await session.execute(stmt)).scalar_one()
        if not atual:
            seq = 1
        else:
            try:
                seq = int(atual.split("-")[-1]) + 1
            except ValueError:
                seq = 1
        return f"{prefixo}-{ano}-{seq:06d}"


# ============================ Estoque (média ponderada) ============================


class EstoqueService:
    """Média ponderada de custo + locks `SELECT FOR UPDATE`.

    Métodos NÃO persistem; caller faz flush/commit dentro da transação.
    """

    @staticmethod
    async def registrar_entrada(
        session: AsyncSession,
        produto: Produto,
        quantidade: Decimal,
        custo_unitario: Decimal,
    ) -> None:
        """Equivalente a `Produto.registrar_entrada` do Django."""
        if quantidade <= 0:
            raise ValueError("quantidade deve ser > 0")
        if custo_unitario < 0:
            raise ValueError("custo_unitario não pode ser negativo")

        novo_valor = produto.estoque_atual * produto.custo_medio_atual + quantidade * custo_unitario
        novo_estoque = produto.estoque_atual + quantidade
        produto.estoque_atual = novo_estoque
        produto.valor_estoque_atual = novo_valor
        produto.custo_medio_atual = (
            novo_valor / novo_estoque if novo_estoque > 0 else Decimal("0.0000")
        )
        await session.flush()

    @staticmethod
    async def aplicar_saida(
        session: AsyncSession,
        produto: Produto,
        quantidade: Decimal,
    ) -> Decimal:
        """Equivalente a `Produto.aplicar_saida` do Django. Retorna custo_total da saída."""
        if quantidade <= 0:
            raise ValueError("quantidade deve ser > 0")
        if quantidade > produto.estoque_atual:
            raise ValueError(
                f"Estoque insuficiente para {produto.nome}: necessidade {quantidade}, "
                f"disponível {produto.estoque_atual}"
            )
        custo_total = produto.custo_medio_atual * quantidade
        produto.estoque_atual -= quantidade
        produto.valor_estoque_atual -= custo_total
        if produto.estoque_atual > 0:
            produto.custo_medio_atual = produto.valor_estoque_atual / produto.estoque_atual
        else:
            produto.custo_medio_atual = Decimal("0.0000")
        await session.flush()
        return custo_total

    @staticmethod
    async def lock_produto(session: AsyncSession, produto_id: int) -> Produto:
        """SELECT ... FOR UPDATE - bloqueia a linha até commit/rollback."""
        stmt = select(Produto).where(Produto.id == produto_id).with_for_update()
        produto = (await session.execute(stmt)).scalar_one_or_none()
        if produto is None:
            raise NoResultFound(f"Produto {produto_id} não encontrado")
        return produto


# ============================ Produto ============================


class ProdutoService:
    @staticmethod
    async def list(
        session: AsyncSession,
        *,
        ativo: bool | None = None,
        busca: str | None = None,
        categoria: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[Sequence[Produto], int]:
        filters: list[Any] = []
        if ativo is not None:
            filters.append(Produto.ativo.is_(ativo))
        if busca:
            like = f"%{busca}%"
            filters.append((Produto.nome.ilike(like)) | (Produto.sku.ilike(like)))
        if categoria:
            filters.append(Produto.categoria == categoria)
        if status == "baixo":
            filters.append(Produto.estoque_atual < Produto.estoque_minimo)
        elif status == "reabastecer":
            filters.append(
                (Produto.estoque_reabastecimento > 0)
                & (Produto.estoque_atual < Produto.estoque_reabastecimento)
                & (Produto.estoque_atual >= Produto.estoque_minimo)
            )
        elif status == "acima":
            filters.append(
                (Produto.estoque_maximo > 0)
                & (Produto.estoque_atual > Produto.estoque_maximo)
            )

        total = (
            await session.execute(select(func.count()).select_from(Produto).where(*filters))
        ).scalar_one()

        stmt = (
            select(Produto)
            .where(*filters)
            .order_by(Produto.nome)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return (await session.execute(stmt)).scalars().all(), total

    @staticmethod
    async def get(session: AsyncSession, produto_id: int) -> Produto:
        p = await session.get(Produto, produto_id)
        if p is None:
            raise NoResultFound(f"Produto {produto_id} não encontrado")
        return p

    @staticmethod
    async def create(session: AsyncSession, payload: ProdutoCreate) -> Produto:
        p = Produto(**payload.model_dump())
        session.add(p)
        await session.flush()
        return p

    @staticmethod
    async def update(
        session: AsyncSession,
        produto: Produto,
        payload: ProdutoUpdate,
    ) -> Produto:
        for k, v in payload.model_dump(exclude_unset=True).items():
            setattr(produto, k, v)
        await session.flush()
        return produto

    @staticmethod
    async def delete(session: AsyncSession, produto: Produto) -> None:
        await session.delete(produto)
        await session.flush()

    @staticmethod
    async def registrar_entrada(
        session: AsyncSession,
        payload: EntradaEstoqueCreate,
        user_id: int,
    ) -> tuple[Produto, EntradaEstoque]:
        """Workflow atômico: bloqueia produto, recalcula média ponderada, registra entrada."""
        async with session.begin_nested():
            produto = await session.get(Produto, payload.produto_id, with_for_update=True)
            if produto is None:
                raise NoResultFound("Produto não encontrado")
            await EstoqueService.registrar_entrada(
                session, produto, payload.quantidade, payload.custo_unitario
            )
            entrada = EntradaEstoque(
                produto_id=payload.produto_id,
                data=payload.data,
                quantidade=payload.quantidade,
                custo_unitario=payload.custo_unitario,
                documento=payload.documento,
                observacao=payload.observacao,
                criado_por_id=user_id,
            )
            session.add(entrada)
            await session.flush()
            return produto, entrada


# ============================ Requisicao ============================


class RequisicaoService:
    @staticmethod
    async def list(
        session: AsyncSession,
        evento_id: int,
        *,
        status: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> tuple[Sequence[RequisicaoSaida], int]:
        filters = [RequisicaoSaida.evento_id == evento_id]
        if status:
            filters.append(RequisicaoSaida.status == status)
        total = (
            await session.execute(
                select(func.count()).select_from(RequisicaoSaida).where(*filters)
            )
        ).scalar_one()
        stmt = (
            select(RequisicaoSaida)
            .where(*filters)
            .order_by(RequisicaoSaida.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return (await session.execute(stmt)).scalars().all(), total

    @staticmethod
    async def get(session: AsyncSession, requisicao_id: int) -> RequisicaoSaida:
        r = await session.get(RequisicaoSaida, requisicao_id)
        if r is None:
            raise NoResultFound(f"Requisição {requisicao_id} não encontrada")
        return r

    @staticmethod
    async def create(
        session: AsyncSession,
        evento_id: int,
        payload: RequisicaoCreate,
        user_id: int,
    ) -> RequisicaoSaida:
        numero = await DocumentosService.proximo_numero(session, RequisicaoSaida, "REQ")
        req = RequisicaoSaida(
            numero=numero,
            evento_id=evento_id,
            area=payload.area,
            observacao=payload.observacao,
            status=RequisicaoSaida.ABERTA,
            criado_por_id=user_id,
            itens=[
                RequisicaoSaidaItem(produto_id=i.produto_id, quantidade=i.quantidade)
                for i in payload.itens
            ],
        )
        session.add(req)
        await session.flush()
        return req

    @staticmethod
    async def update(
        session: AsyncSession,
        requisicao: RequisicaoSaida,
        payload: RequisicaoUpdate,
    ) -> RequisicaoSaida:
        if requisicao.status != RequisicaoSaida.ABERTA:
            raise ValueError("Apenas requisições ABERTA podem ser editadas")
        data = payload.model_dump(exclude_unset=True)
        novos_itens = data.pop("itens", None)
        for k, v in data.items():
            setattr(requisicao, k, v)
        if novos_itens is not None:
            # substitui itens
            for item in list(requisicao.itens):
                await session.delete(item)
            await session.flush()
            for i in novos_itens:
                requisicao.itens.append(
                    RequisicaoSaidaItem(produto_id=i["produto_id"], quantidade=i["quantidade"])
                )
        await session.flush()
        return requisicao

    @staticmethod
    async def finalizar(
        session: AsyncSession,
        requisicao: RequisicaoSaida,
        user_id: int,
    ) -> RequisicaoSaida:
        """Workflow crítico com locks atomic.

        1. valida status ABERTA
        2. lock na requisição
        3. lock no ProdutoLocal de origem (FOR UPDATE)
        4. valida estoque suficiente no local
        5. baixa estoque local com snapshot saldo_antes/depois/custos
        6. marca FINALIZADA
        """
        if requisicao.status != RequisicaoSaida.ABERTA:
            raise ValueError(f"Requisição {requisicao.numero} não está ABERTA")
        if not requisicao.itens:
            raise ValueError("Requisição sem itens")

        # lock e reload
        lock_stmt = (
            select(RequisicaoSaida)
            .where(RequisicaoSaida.id == requisicao.id)
            .with_for_update()
        )
        requisicao = (await session.execute(lock_stmt)).scalar_one()

        for item in requisicao.itens:
            if item.local_origem_id:
                pl = await session.get(ProdutoLocal, item.local_origem_id, with_for_update=True)
                if pl is None:
                    raise ValueError(f"Local de origem {item.local_origem_id} não encontrado")
                if pl.produto_id != item.produto_id:
                    raise ValueError("Local de origem não corresponde ao produto do item")
            else:
                # Busca depósito interno
                deposito = (
                    await session.execute(
                        select(LocalVenda).where(LocalVenda.is_deposito_interno.is_(True))
                    )
                ).scalar_one_or_none()
                if deposito is None:
                    raise ValueError("Depósito interno não configurado")
                pl = (
                    await session.execute(
                        select(ProdutoLocal)
                        .where(
                            ProdutoLocal.local_id == deposito.id,
                            ProdutoLocal.produto_id == item.produto_id,
                        )
                        .with_for_update()
                    )
                ).scalar_one_or_none()
                if pl is None:
                    raise ValueError(
                        f"Produto {item.produto.nome} não está cadastrado no depósito interno"
                    )

            if pl.estoque_atual < item.quantidade:
                raise ValueError(
                    f"Estoque insuficiente para {item.produto.nome} "
                    f"(necessário {item.quantidade}, disponível {pl.estoque_atual})"
                )

            item.saldo_antes = pl.estoque_atual
            item.custo_medio_unitario = item.produto.custo_medio_atual
            pl.estoque_atual -= item.quantidade
            item.custo_total = item.custo_medio_unitario * item.quantidade
            item.saldo_depois = pl.estoque_atual

        requisicao.status = RequisicaoSaida.FINALIZADA
        requisicao.finalizado_em = datetime.now(UTC)
        requisicao.finalizado_por_id = user_id
        await session.flush()
        return requisicao

    @staticmethod
    async def cancelar(session: AsyncSession, requisicao: RequisicaoSaida) -> RequisicaoSaida:
        if requisicao.status == RequisicaoSaida.FINALIZADA:
            raise ValueError("Requisição já FINALIZADA não pode ser cancelada")
        requisicao.status = RequisicaoSaida.CANCELADA
        await session.flush()
        return requisicao


from app.inventory.procurement_services import (  # noqa: E402
    CotacaoService,
    FornecedorService,
    InventoryDashboardService,
)

__all__ = [
    "CotacaoService",
    "DocumentosService",
    "EstoqueService",
    "FornecedorService",
    "InventoryDashboardService",
    "ProdutoService",
    "RequisicaoService",
]
