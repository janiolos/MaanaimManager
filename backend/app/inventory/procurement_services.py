"""Serviços de compras, fornecedores, cotações e dashboard do módulo inventory."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import NoResultFound
from sqlalchemy.ext.asyncio import AsyncSession

from app.finance.models import CategoriaFinanceira, ContaCaixa, LancamentoFinanceiro
from app.inventory.models import (
    CotacaoCompra,
    CotacaoCompraItem,
    CotacaoCompraPreco,
    EntradaEstoque,
    Fornecedor,
    OrdemCompra,
    Produto,
    RequisicaoSaida,
)
from app.inventory.schemas import (
    CotacaoAprovarIn,
    CotacaoCreate,
    CotacaoUpdate,
    FornecedorCreate,
    FornecedorUpdate,
)


class FornecedorService:
    @staticmethod
    async def list(session: AsyncSession, ativo: bool | None = None) -> Sequence[Fornecedor]:
        stmt = select(Fornecedor).order_by(Fornecedor.nome)
        if ativo is not None:
            stmt = stmt.where(Fornecedor.ativo.is_(ativo))
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def get(session: AsyncSession, fid: int) -> Fornecedor:
        fornecedor = await session.get(Fornecedor, fid)
        if fornecedor is None:
            raise NoResultFound(f"Fornecedor {fid} não encontrado")
        return fornecedor

    @staticmethod
    async def create(session: AsyncSession, payload: FornecedorCreate) -> Fornecedor:
        fornecedor = Fornecedor(**payload.model_dump(), criado_em=datetime.now(UTC))
        session.add(fornecedor)
        await session.flush()
        return fornecedor

    @staticmethod
    async def update(
        session: AsyncSession,
        fornecedor: Fornecedor,
        payload: FornecedorUpdate,
    ) -> Fornecedor:
        for k, v in payload.model_dump(exclude_unset=True).items():
            setattr(fornecedor, k, v)
        await session.flush()
        return fornecedor

    @staticmethod
    async def delete(session: AsyncSession, fornecedor: Fornecedor) -> None:
        await session.delete(fornecedor)
        await session.flush()


class CotacaoService:
    @staticmethod
    async def list(
        session: AsyncSession,
        evento_id: int,
        *,
        status: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> tuple[Sequence[CotacaoCompra], int]:
        filters = [CotacaoCompra.evento_id == evento_id]
        if status:
            filters.append(CotacaoCompra.status == status)
        total = (
            await session.execute(select(func.count()).select_from(CotacaoCompra).where(*filters))
        ).scalar_one()
        stmt = (
            select(CotacaoCompra)
            .where(*filters)
            .order_by(CotacaoCompra.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return (await session.execute(stmt)).scalars().all(), total

    @staticmethod
    async def get(session: AsyncSession, cotacao_id: int) -> CotacaoCompra:
        cotacao = await session.get(CotacaoCompra, cotacao_id)
        if cotacao is None:
            raise NoResultFound(f"Cotação {cotacao_id} não encontrada")
        return cotacao

    @staticmethod
    async def create(
        session: AsyncSession,
        evento_id: int,
        payload: CotacaoCreate,
        user_id: int,
    ) -> CotacaoCompra:
        from app.inventory.services import DocumentosService

        numero = await DocumentosService.proximo_numero(session, CotacaoCompra, "COT")
        cotacao = CotacaoCompra(
            numero=numero,
            evento_id=evento_id,
            observacao=payload.observacao,
            criado_por_id=user_id,
            status=CotacaoCompra.ABERTA,
        )
        for it in payload.itens:
            item = CotacaoCompraItem(produto_id=it.produto_id, quantidade=it.quantidade)
            for p in it.precos:
                valor_total = p.valor_unitario * it.quantidade
                item.precos.append(
                    CotacaoCompraPreco(
                        fornecedor_id=p.fornecedor_id,
                        valor_unitario=p.valor_unitario,
                        valor_total=valor_total,
                    )
                )
            cotacao.itens.append(item)
        session.add(cotacao)
        await session.flush()
        return cotacao

    @staticmethod
    async def update(
        session: AsyncSession,
        cotacao: CotacaoCompra,
        payload: CotacaoUpdate,
        user_id: int,
    ) -> CotacaoCompra:
        if cotacao.status != CotacaoCompra.ABERTA:
            raise ValueError("Apenas cotações ABERTA podem ser editadas")
        data = payload.model_dump(exclude_unset=True)
        novos_itens = data.pop("itens", None)
        for k, v in data.items():
            setattr(cotacao, k, v)
        if novos_itens is not None:
            for item in list(cotacao.itens):
                await session.delete(item)
            await session.flush()
            for it in novos_itens:
                item = CotacaoCompraItem(produto_id=it["produto_id"], quantidade=it["quantidade"])
                for p in it["precos"]:
                    valor_total = Decimal(p["valor_unitario"]) * Decimal(it["quantidade"])
                    item.precos.append(
                        CotacaoCompraPreco(
                            fornecedor_id=p["fornecedor_id"],
                            valor_unitario=Decimal(p["valor_unitario"]),
                            valor_total=valor_total,
                        )
                    )
                cotacao.itens.append(item)
        await session.flush()
        return cotacao

    @staticmethod
    async def fechar(
        session: AsyncSession,
        cotacao: CotacaoCompra,
        user_id: int,
    ) -> CotacaoCompra:
        if cotacao.status != CotacaoCompra.ABERTA:
            raise ValueError(f"Cotação {cotacao.numero} não está ABERTA")
        if not cotacao.itens:
            raise ValueError("Cotação sem itens")
        for item in cotacao.itens:
            if not item.precos:
                raise ValueError(f"Item {item.produto.sku} sem preços cadastrados")
        cotacao.status = CotacaoCompra.FECHADA
        cotacao.fechado_em = datetime.now(UTC)
        cotacao.fechado_por_id = user_id
        await session.flush()
        return cotacao

    @staticmethod
    async def cancelar(session: AsyncSession, cotacao: CotacaoCompra) -> CotacaoCompra:
        if cotacao.status == CotacaoCompra.FECHADA and cotacao.ordem_compra is not None:
            raise ValueError("Cotação fechada com ordem de compra não pode ser cancelada")
        cotacao.status = CotacaoCompra.CANCELADA
        await session.flush()
        return cotacao

    @staticmethod
    async def aprovar(
        session: AsyncSession,
        cotacao: CotacaoCompra,
        payload: CotacaoAprovarIn,
        user_id: int,
    ) -> tuple[CotacaoCompra, LancamentoFinanceiro, OrdemCompra]:
        from app.inventory.services import DocumentosService, EstoqueService

        if cotacao.status != CotacaoCompra.ABERTA:
            raise ValueError(f"Cotação {cotacao.numero} não está ABERTA")
        if not cotacao.itens:
            raise ValueError("Cotação sem itens")

        cat = await session.get(CategoriaFinanceira, payload.categoria_despesa_id)
        if cat is None:
            raise ValueError("Categoria financeira não encontrada")
        if cat.tipo != LancamentoFinanceiro.DESPESA:
            raise ValueError("categoria_despesa_id precisa ser uma categoria de DESPESA")
        if await session.get(ContaCaixa, payload.conta_id) is None:
            raise ValueError("Conta de caixa não encontrada")
        fornecedor = await session.get(Fornecedor, payload.fornecedor_id)
        if fornecedor is None:
            raise ValueError("Fornecedor não encontrado")

        valor_total = Decimal("0.00")
        for item in cotacao.itens:
            preco = next((p for p in item.precos if p.fornecedor_id == payload.fornecedor_id), None)
            if preco is None:
                raise ValueError(
                    f"Fornecedor {fornecedor.nome} não tem preço para item {item.produto.sku}"
                )
            valor_total += preco.valor_total

        lancamento = LancamentoFinanceiro(
            evento_id=cotacao.evento_id,
            tipo=LancamentoFinanceiro.DESPESA,
            categoria_id=payload.categoria_despesa_id,
            conta_id=payload.conta_id,
            data=payload.data,
            descricao=f"Cotação {cotacao.numero} - {fornecedor.nome}",
            valor=valor_total,
            forma_pagamento=payload.forma_pagamento,
            criado_por_id=user_id,
            setor_origem="inventory",
            pessoa=fornecedor.nome,
        )
        session.add(lancamento)
        await session.flush()

        numero_oc = await DocumentosService.proximo_numero(session, OrdemCompra, "OC")
        ordem = OrdemCompra(
            numero=numero_oc,
            cotacao_id=cotacao.id,
            fornecedor_id=fornecedor.id,
            mensagem=payload.observacao or f"OC {numero_oc} referente a cotação {cotacao.numero}",
            valor_total=valor_total,
            status_envio=OrdemCompra.PENDENTE,
            criado_por_id=user_id,
        )
        session.add(ordem)
        await session.flush()

        for item in sorted(cotacao.itens, key=lambda it: it.produto_id):
            produto = await EstoqueService.lock_produto(session, item.produto_id)
            preco = next((p for p in item.precos if p.fornecedor_id == payload.fornecedor_id), None)
            if preco is None:
                raise ValueError(f"Preço ausente para item {item.produto_id}")
            await EstoqueService.registrar_entrada(session, produto, item.quantidade, preco.valor_unitario)
            session.add(
                EntradaEstoque(
                    produto_id=item.produto_id,
                    data=payload.data,
                    quantidade=item.quantidade,
                    custo_unitario=preco.valor_unitario,
                    documento=cotacao.numero,
                    observacao=f"OC {numero_oc}",
                    criado_por_id=user_id,
                )
            )
        await session.flush()

        cotacao.status = CotacaoCompra.FECHADA
        cotacao.fornecedor_aprovado_id = fornecedor.id
        cotacao.valor_aprovado = valor_total
        cotacao.aprovado_em = datetime.now(UTC)
        cotacao.aprovado_por_id = user_id
        cotacao.fechado_em = cotacao.aprovado_em
        cotacao.fechado_por_id = user_id
        cotacao.lancamento_financeiro_id = lancamento.id
        await session.flush()

        return cotacao, lancamento, ordem


class InventoryDashboardService:
    @staticmethod
    async def dashboard(session: AsyncSession, evento_id: int) -> dict[str, object]:
        total_produtos = (await session.execute(select(func.count()).select_from(Produto))).scalar_one()
        produtos_ativos = (
            await session.execute(select(func.count()).select_from(Produto).where(Produto.ativo.is_(True)))
        ).scalar_one()
        baixo = (
            await session.execute(
                select(func.count())
                .select_from(Produto)
                .where(Produto.ativo.is_(True), Produto.estoque_atual < Produto.estoque_minimo)
            )
        ).scalar_one()
        reabast = (
            await session.execute(
                select(func.count())
                .select_from(Produto)
                .where(
                    Produto.ativo.is_(True),
                    Produto.estoque_atual < Produto.estoque_reabastecimento,
                    Produto.estoque_atual >= Produto.estoque_minimo,
                )
            )
        ).scalar_one()
        valor_total = (
            await session.execute(select(func.sum(Produto.valor_estoque_atual)))
        ).scalar_one() or Decimal("0.00")
        req_abertas = (
            await session.execute(
                select(func.count())
                .select_from(RequisicaoSaida)
                .where(
                    RequisicaoSaida.evento_id == evento_id,
                    RequisicaoSaida.status == RequisicaoSaida.ABERTA,
                )
            )
        ).scalar_one()
        cot_abertas = (
            await session.execute(
                select(func.count())
                .select_from(CotacaoCompra)
                .where(
                    CotacaoCompra.evento_id == evento_id,
                    CotacaoCompra.status == CotacaoCompra.ABERTA,
                )
            )
        ).scalar_one()

        return {
            "total_produtos": total_produtos,
            "produtos_ativos": produtos_ativos,
            "estoque_baixo": baixo,
            "estoque_reabastecer": reabast,
            "valor_total_estoque": valor_total,
            "requisicoes_abertas": req_abertas,
            "cotacoes_abertas": cot_abertas,
        }
