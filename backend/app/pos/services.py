"""Services do módulo POS (PDV).

CaixaService - abertura de turno de caixa com lock.
VendaService - cria/exclui venda, valida estoque, baixa sub-estoque, registra pagamentos.
EntradaLocalService - entrada de mercadoria em sub-estoque local.
TransferenciaEstoqueLocalService - transfere do estoque central para sub-estoque local.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.exc import NoResultFound
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.models import ConfiguracaoEvento, Evento
from app.finance.models import LancamentoFinanceiro
from app.inventory.services import EstoqueService
from app.pos.models import (
    EntradaEstoqueLocal,
    ItemVendaMobile,
    LocalVenda,
    PagamentoVenda,
    ProdutoLocal,
    TransferenciaEstoqueLocal,
    TurnoCaixa,
    VendaMobile,
)
from app.pos.schemas import (
    EntradaEstoqueLocalCreate,
    ItemVendaIn,
    TransferenciaEstoqueLocalCreate,
    VendaCreate,
)

_CENT = Decimal("0.01")


def _quantize_money(value: Decimal) -> Decimal:
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


class CaixaService:
    """Abre turnos de caixa do PDV de forma transacional com lock."""

    @staticmethod
    async def abrir(
        session: AsyncSession,
        *,
        local_id: int,
        evento_id: int,
        user_id: int,
    ) -> LocalVenda:
        evento = await session.get(Evento, evento_id)
        if evento is None:
            raise ValueError("Evento não encontrado")
        if evento.fechado or evento.status == Evento.ENCERRADO:
            raise ValueError("Evento encerrado - não é permitido abrir caixa")

        local = (
            await session.execute(
                select(LocalVenda).where(LocalVenda.id == local_id).with_for_update()
            )
        ).scalar_one_or_none()
        if local is None:
            raise NoResultFound(f"Local {local_id} não encontrado")
        if not local.ativo or not local.modulo_pdv:
            raise ValueError("PDV inativo para este local")
        if local.caixa_aberto:
            raise ValueError("Caixa já está aberto")

        turno = TurnoCaixa(
            local_id=local_id,
            evento_id=evento_id,
            aberto_em=datetime.now(UTC),
            aberto_por_id=user_id,
            valor_abertura=Decimal("0.00"),
            fechado=False,
        )
        session.add(turno)
        await session.flush()

        local.caixa_aberto = True
        local.caixa_aberto_em = turno.aberto_em
        local.caixa_aberto_por_id = user_id
        local.caixa_atual_turno_id = turno.id
        await session.flush()
        await session.refresh(local)
        return local


class VendaService:
    """Cria e exclui vendas do PDV preservando integridade de estoque e caixa."""

    @staticmethod
    async def _validar_evento_para_venda(session: AsyncSession, evento_id: int) -> None:
        evento = await session.get(Evento, evento_id)
        if evento is None:
            raise ValueError("Evento não encontrado")
        if evento.fechado or evento.status == Evento.ENCERRADO:
            raise ValueError("Evento encerrado - vendas bloqueadas")
        config = (
            await session.execute(
                select(ConfiguracaoEvento).where(ConfiguracaoEvento.evento_id == evento_id)
            )
        ).scalar_one_or_none()
        if config is not None and not config.permite_vendas_pos:
            raise ValueError("Vendas bloqueadas para este evento")

    @staticmethod
    async def _validar_local(session: AsyncSession, local_id: int | None) -> LocalVenda:
        if local_id is None:
            raise ValueError("Local de venda obrigatório")
        local = (
            await session.execute(
                select(LocalVenda).where(LocalVenda.id == local_id).with_for_update()
            )
        ).scalar_one_or_none()
        if local is None:
            raise ValueError("Local de venda não encontrado")
        if not local.ativo or not local.modulo_pdv:
            raise ValueError("PDV inativo para este local")
        if not local.caixa_aberto:
            raise ValueError("Caixa fechado - abra o caixa antes de vender")
        return local

    @staticmethod
    async def criar(session: AsyncSession, *, evento_id: int, vendedor_id: int, payload: VendaCreate) -> VendaMobile:
        await VendaService._validar_evento_para_venda(session, evento_id)
        local = await VendaService._validar_local(session, payload.local_id)

        existente = (
            await session.execute(
                select(VendaMobile)
                .options(selectinload(VendaMobile.itens), selectinload(VendaMobile.pagamentos))
                .where(VendaMobile.id_referencia == payload.id_referencia)
            )
        ).scalar_one_or_none()
        if existente is not None:
            if existente.evento_id != evento_id or existente.vendedor_id != vendedor_id:
                raise ValueError("Referência de venda já utilizada")
            return existente

        total_itens = Decimal("0.00")
        itens_data: list[tuple[ItemVendaIn, ProdutoLocal, Decimal, Decimal]] = []
        produto_ids = [item.produto_local_id for item in payload.itens]
        if len(produto_ids) != len(set(produto_ids)):
            raise ValueError("O mesmo produto não pode aparecer mais de uma vez na venda")

        # Ordem estável de locks reduz risco de deadlock entre caixas concorrentes.
        for item in sorted(payload.itens, key=lambda value: value.produto_local_id or 0):
            if item.produto_local_id is None:
                raise ValueError("Todos os itens devem estar vinculados ao estoque do local")
            pl = (
                await session.execute(
                    select(ProdutoLocal)
                    .options(selectinload(ProdutoLocal.produto), selectinload(ProdutoLocal.familia))
                    .where(
                        ProdutoLocal.id == item.produto_local_id,
                        ProdutoLocal.local_id == local.id,
                        ProdutoLocal.ativo.is_(True),
                    )
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if pl is None or not pl.produto.ativo:
                raise ValueError("Produto não pertence ao local ou está inativo")
            if item.desconto_perc > 0 and not local.permite_desconto:
                raise ValueError("Descontos não são permitidos neste local")
            if item.desconto_perc > Decimal(local.desconto_maximo_perc):
                raise ValueError(f"Desconto máximo permitido: {local.desconto_maximo_perc}%")
            qtd = Decimal(item.quantidade)
            if pl.estoque_atual < qtd:
                raise ValueError(
                    f"Estoque insuficiente: {pl.produto.nome} "
                    f"(disponível {pl.estoque_atual}, solicitado {qtd})"
                )
            preco_unitario = pl.preco_venda
            preco_bruto = _quantize_money(preco_unitario * qtd)
            desconto_valor = _quantize_money(preco_bruto * (item.desconto_perc / Decimal("100")))
            total_item = _quantize_money(preco_bruto - desconto_valor)
            total_itens += total_item
            itens_data.append((item, pl, preco_unitario, total_item))

        total_pagamentos = _quantize_money(sum((p.valor for p in payload.pagamentos), Decimal("0.00")))
        if total_pagamentos != total_itens:
            raise ValueError(
                f"Pagamentos (R$ {total_pagamentos}) não conferem com o total (R$ {total_itens})"
            )

        tipos_pagamento = {p.tipo for p in payload.pagamentos}
        if len(tipos_pagamento) > 1 and not local.permite_pagamento_misto:
            raise ValueError("Pagamento misto não é permitido neste local")
        forma_pagamento = tipos_pagamento.pop() if len(tipos_pagamento) == 1 else "MISTO"

        venda = VendaMobile(
            id_referencia=payload.id_referencia,
            evento_id=evento_id,
            local_id=payload.local_id,
            vendedor_id=vendedor_id,
            total=total_itens,
            forma_pagamento=forma_pagamento,
            data_hora=datetime.now(UTC),
            turno_id=local.caixa_atual_turno_id,
        )
        session.add(venda)
        await session.flush()

        for item, pl, preco_unitario, total_item in itens_data:
            session.add(
                ItemVendaMobile(
                    venda_id=venda.id,
                    produto_local_id=item.produto_local_id,
                    nome_produto=pl.produto.nome,
                    codigo_produto=pl.produto.sku,
                    familia_produto=pl.familia.nome if pl.familia else "",
                    quantidade=item.quantidade,
                    preco_unitario=preco_unitario,
                    desconto_perc=item.desconto_perc,
                    total_item=total_item,
                )
            )
            pl.estoque_atual -= Decimal(item.quantidade)

        for pgto in payload.pagamentos:
            session.add(PagamentoVenda(venda_id=venda.id, tipo=pgto.tipo, valor=pgto.valor))

        await session.flush()
        await session.refresh(venda)
        return venda

    @staticmethod
    async def deletar(session: AsyncSession, *, venda_id: int, evento_id: int) -> None:
        evento = await session.get(Evento, evento_id)
        if evento is not None and (evento.fechado or evento.status == Evento.ENCERRADO):
            raise ValueError("Evento encerrado - não é permitido excluir vendas")

        venda = (
            await session.execute(
                select(VendaMobile)
                .options(selectinload(VendaMobile.itens), selectinload(VendaMobile.pagamentos))
                .where(VendaMobile.id == venda_id, VendaMobile.evento_id == evento_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if venda is None:
            raise NoResultFound("Venda não encontrada")

        if venda.turno_id is not None:
            turno = (
                await session.execute(
                    select(TurnoCaixa).where(TurnoCaixa.id == venda.turno_id).with_for_update()
                )
            ).scalar_one_or_none()
            if turno and turno.fechado:
                raise ValueError("Não é possível excluir uma venda de um caixa já fechado")

        # Ordem estável de locks ao devolver saldo ao subestoque local
        for item in sorted(venda.itens, key=lambda value: value.produto_local_id or 0):
            if item.produto_local_id is None:
                continue
            pl = (
                await session.execute(
                    select(ProdutoLocal)
                    .where(ProdutoLocal.id == item.produto_local_id)
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if pl is not None:
                pl.estoque_atual += Decimal(item.quantidade)

        # Limpa eventuais lançamentos legados por venda (antes da consolidação por turno)
        lancamentos = (
            await session.execute(
                select(LancamentoFinanceiro).where(
                    LancamentoFinanceiro.evento_id == venda.evento_id,
                    LancamentoFinanceiro.setor_origem == "pos",
                    LancamentoFinanceiro.descricao.ilike(f"%Venda PDV #{venda.id_referencia[:8]}%"),
                )
            )
        ).scalars().all()
        for lancamento in lancamentos:
            await session.delete(lancamento)

        for pagamento in list(venda.pagamentos):
            await session.delete(pagamento)
        for item in list(venda.itens):
            await session.delete(item)
        await session.delete(venda)
        await session.flush()


class EntradaLocalService:
    """Registra entrada de mercadoria em sub-estoque local."""

    @staticmethod
    async def _validar_evento_para_entrada(
        session: AsyncSession, evento_id: int, produto_local_id: int
    ) -> None:
        pl = await session.get(ProdutoLocal, produto_local_id)
        if pl is None:
            raise ValueError("ProdutoLocal não encontrado")
        local = await session.get(LocalVenda, pl.local_id)
        if local is None:
            raise ValueError("Local de venda não encontrado")
        if not local.ativo:
            raise ValueError("Local de venda inativo")
        evento = await session.get(Evento, evento_id)
        if evento is None:
            raise ValueError("Evento não encontrado")
        if evento.fechado or evento.status == Evento.ENCERRADO:
            raise ValueError("Evento encerrado - entradas de estoque bloqueadas")
        config = (
            await session.execute(
                select(ConfiguracaoEvento).where(ConfiguracaoEvento.evento_id == evento_id)
            )
        ).scalar_one_or_none()
        if config is not None and not config.permite_edicao_estoque_pos:
            raise ValueError("Entradas de estoque bloqueadas para este evento")

    @staticmethod
    async def criar(
        session: AsyncSession, *, evento_id: int, user_id: int, payload: EntradaEstoqueLocalCreate
    ) -> EntradaEstoqueLocal:
        await EntradaLocalService._validar_evento_para_entrada(session, evento_id, payload.produto_local_id)

        pl = (
            await session.execute(
                select(ProdutoLocal).where(ProdutoLocal.id == payload.produto_local_id).with_for_update()
            )
        ).scalar_one_or_none()
        if pl is None:
            raise ValueError(f"ProdutoLocal id={payload.produto_local_id} não encontrado")

        entrada = EntradaEstoqueLocal(
            produto_local_id=payload.produto_local_id,
            quantidade=payload.quantidade,
            preco_custo=payload.preco_custo,
            preco_venda=payload.preco_venda,
            data=payload.data,
            observacao=payload.observacao,
            criado_por_id=user_id,
        )
        session.add(entrada)

        pl.estoque_atual += payload.quantidade
        if payload.preco_venda > 0:
            pl.preco_venda = payload.preco_venda

        await session.flush()
        await session.refresh(entrada)
        return entrada


class TransferenciaEstoqueLocalService:
    """Move saldo do catálogo central para um subestoque, com locks nas duas linhas."""

    @staticmethod
    async def criar(
        session: AsyncSession,
        *,
        evento_id: int,
        user_id: int,
        payload: TransferenciaEstoqueLocalCreate,
    ) -> TransferenciaEstoqueLocal:
        pl = (
            await session.execute(
                select(ProdutoLocal)
                .join(LocalVenda, ProdutoLocal.local_id == LocalVenda.id)
                .where(
                    ProdutoLocal.id == payload.produto_local_id,
                    LocalVenda.ativo.is_(True),
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if pl is None:
            raise ValueError("Produto local não encontrado ou local inativo")

        await EntradaLocalService._validar_evento_para_entrada(session, evento_id, pl.id)
        produto = await EstoqueService.lock_produto(session, pl.produto_id)
        custo_unitario = produto.custo_medio_atual
        await EstoqueService.aplicar_saida(session, produto, payload.quantidade)
        pl.estoque_atual += payload.quantidade

        transferencia = TransferenciaEstoqueLocal(
            produto_local_id=pl.id,
            quantidade=payload.quantidade,
            custo_unitario=custo_unitario,
            data=payload.data,
            observacao=payload.observacao,
            criado_por_id=user_id,
        )
        session.add(transferencia)
        await session.flush()
        await session.refresh(transferencia)
        return transferencia
