"""Serviço de dashboard e métricas do módulo POS (PDV)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.models import Evento
from app.pos.models import ItemVendaMobile, LocalVenda, ProdutoLocal, VendaMobile
from app.pos.schemas import PDVDashboard

_NOMES_MESES_ABREV: dict[int, str] = {
    1: "Jan", 2: "Fev", 3: "Mar", 4: "Abr", 5: "Mai", 6: "Jun",
    7: "Jul", 8: "Ago", 9: "Set", 10: "Out", 11: "Nov", 12: "Dez",
}


def _parse_mes(mes: str | None) -> int | None:
    if mes is None or mes == "" or mes == "Todos":
        return None
    try:
        mes_int = int(mes)
    except ValueError as exc:
        raise ValueError(f"Mês inválido: {mes}") from exc
    if not 1 <= mes_int <= 12:
        raise ValueError(f"Mês fora do intervalo (1-12): {mes}")
    return mes_int


class POSDashboardService:
    """Agrega KPIs de vendas, lucratividade e subestoque local do PDV."""

    @staticmethod
    async def gerar(
        session: AsyncSession,
        *,
        evento_id: int,
        local_id: int | None = None,
        mes: str | None = None,
    ) -> PDVDashboard:
        mes_int = _parse_mes(mes)

        # 1. Vendas do evento (com itens/pagamentos para rankings e lucro)
        stmt = (
            select(VendaMobile)
            .options(
                selectinload(VendaMobile.itens)
                .selectinload(ItemVendaMobile.produto_local)
                .selectinload(ProdutoLocal.produto),
                selectinload(VendaMobile.pagamentos),
            )
            .where(VendaMobile.evento_id == evento_id)
        )
        if local_id is not None:
            stmt = stmt.where(VendaMobile.local_id == local_id)
        if mes_int is not None:
            stmt = stmt.where(func.extract("month", VendaMobile.data_hora) == mes_int)

        vendas = (await session.execute(stmt)).scalars().unique().all()

        # 2. Subestoque local (inclui locais globais evento_id IS NULL e legados do evento)
        prod_stmt = (
            select(ProdutoLocal)
            .join(LocalVenda, ProdutoLocal.local_id == LocalVenda.id)
            .options(
                selectinload(ProdutoLocal.produto),
                selectinload(ProdutoLocal.familia),
            )
            .where(
                LocalVenda.ativo.is_(True),
                ProdutoLocal.ativo.is_(True),
                or_(LocalVenda.evento_id.is_(None), LocalVenda.evento_id == evento_id),
            )
        )
        if local_id is not None:
            prod_stmt = prod_stmt.where(ProdutoLocal.local_id == local_id)

        produtos_local = (await session.execute(prod_stmt)).scalars().all()

        # --- KPIs Gerais ---
        receita_total = sum((v.total for v in vendas), Decimal("0.00"))
        itens_vendidos = sum((sum(item.quantidade for item in v.itens) for v in vendas), 0)
        itens_estoque = sum((p.estoque_atual for p in produtos_local), Decimal("0.00"))
        valor_estoque_venda = sum((p.estoque_atual * p.preco_venda for p in produtos_local), Decimal("0.00"))

        # --- Faturamento por Evento (SQL) ---
        evt_stmt = select(Evento.nome, func.sum(VendaMobile.total)).join(
            VendaMobile, Evento.id == VendaMobile.evento_id
        )
        if local_id is not None:
            evt_stmt = evt_stmt.where(VendaMobile.local_id == local_id)
        if mes_int is not None:
            evt_stmt = evt_stmt.where(func.extract("month", VendaMobile.data_hora) == mes_int)
        evt_rows = (await session.execute(evt_stmt.group_by(Evento.nome))).all()
        faturamento_por_evento = {str(r[0]): Decimal(str(r[1] or 0)) for r in evt_rows}

        # --- Vendas por Mês (SQL) ---
        mes_stmt = select(
            func.extract("month", VendaMobile.data_hora), func.sum(VendaMobile.total)
        ).where(VendaMobile.evento_id == evento_id)
        if local_id is not None:
            mes_stmt = mes_stmt.where(VendaMobile.local_id == local_id)
        mes_rows = (
            await session.execute(mes_stmt.group_by(func.extract("month", VendaMobile.data_hora)))
        ).all()
        vendas_por_mes: dict[str, Decimal] = {}
        for row in mes_rows:
            if row[0] is None:
                continue
            m_idx = int(row[0])
            if m_idx in _NOMES_MESES_ABREV:
                vendas_por_mes[_NOMES_MESES_ABREV[m_idx]] = Decimal(str(row[1] or 0))

        # --- Rankings de produtos ---
        qtd_por_prod: dict[str, int] = {}
        rec_por_prod: dict[str, Decimal] = {}
        for pl in produtos_local:
            if pl.produto:
                qtd_por_prod.setdefault(pl.produto.nome, 0)
                rec_por_prod.setdefault(pl.produto.nome, Decimal("0.00"))

        custo_total_vendas = Decimal("0.00")
        receita_por_familia: dict[str, Decimal] = {}
        vendas_por_pagamento: dict[str, Decimal] = {
            "DINHEIRO": Decimal("0.00"),
            "DÉBITO": Decimal("0.00"),
            "CRÉDITO": Decimal("0.00"),
            "PIX": Decimal("0.00"),
        }

        for venda in vendas:
            for item in venda.itens:
                nome = item.nome_produto
                qtd_por_prod[nome] = qtd_por_prod.get(nome, 0) + item.quantidade
                rec_por_prod[nome] = rec_por_prod.get(nome, Decimal("0.00")) + item.total_item

                custo_unit = (
                    item.produto_local.produto.custo_medio_atual
                    if item.produto_local and item.produto_local.produto
                    else Decimal("0.00")
                )
                custo_total_vendas += custo_unit * item.quantidade

                fam = item.familia_produto or "Sem Família"
                receita_por_familia[fam] = receita_por_familia.get(fam, Decimal("0.00")) + item.total_item

            for pgto in venda.pagamentos:
                tipo = pgto.tipo.upper()
                if tipo in vendas_por_pagamento:
                    vendas_por_pagamento[tipo] += pgto.valor

        sorted_prods = sorted(qtd_por_prod.keys(), key=lambda k: qtd_por_prod[k], reverse=True)
        top_10_mais_vendidos: list[dict[str, Any]] = [
            {"nome": name, "qtd": qtd_por_prod[name], "receita": rec_por_prod[name]}
            for name in sorted_prods[:10]
        ]

        sorted_prods_asc = sorted(qtd_por_prod.keys(), key=lambda k: qtd_por_prod[k])
        top_10_menos_vendidos: list[dict[str, Any]] = [
            {"nome": name, "qtd": qtd_por_prod[name], "receita": rec_por_prod[name]}
            for name in sorted_prods_asc[:10]
        ]

        total_vendas = len(vendas)
        ticket_medio = receita_total / total_vendas if total_vendas > 0 else Decimal("0.00")
        lucro_liquido = receita_total - custo_total_vendas

        # --- Margem de lucro & Estoque ---
        margem_por_produto: list[dict[str, Any]] = []
        estoque_por_familia_qtd: dict[str, Decimal] = {}
        custo_por_familia_valor: dict[str, Decimal] = {}
        produtos_baixo_estoque: list[dict[str, Any]] = []
        custo_total_estoque = Decimal("0.00")

        for pl in produtos_local:
            custo = pl.produto.custo_medio_atual if pl.produto else Decimal("0.00")
            custo_total_estoque += pl.estoque_atual * custo
            fam = pl.familia.nome if pl.familia else "Sem Família"
            estoque_por_familia_qtd[fam] = estoque_por_familia_qtd.get(fam, Decimal("0.00")) + pl.estoque_atual
            custo_por_familia_valor[fam] = custo_por_familia_valor.get(fam, Decimal("0.00")) + (
                pl.estoque_atual * custo
            )

            if pl.produto and pl.preco_venda > 0 and pl.produto.custo_medio_atual > 0:
                margem = ((pl.preco_venda - pl.produto.custo_medio_atual) / pl.produto.custo_medio_atual) * 100
                margem_por_produto.append({"nome": pl.produto.nome, "margem": margem})

            if pl.produto and pl.estoque_atual <= pl.ponto_reabastecimento:
                status_est = "Ruptura de Estoque" if pl.estoque_atual < pl.estoque_minimo else "Reabastecer"
                produtos_baixo_estoque.append(
                    {
                        "codigo": pl.produto.sku or str(pl.produto.id),
                        "nome": pl.produto.nome,
                        "familia": fam,
                        "status": status_est,
                        "estoque": pl.estoque_atual,
                    }
                )

        top_10_margem_lucro = sorted(margem_por_produto, key=lambda x: x["margem"], reverse=True)[:10]
        produtos_baixo_estoque.sort(key=lambda x: x["estoque"])

        return PDVDashboard(
            total_vendas_hoje=receita_total,
            quantidade_vendas_hoje=total_vendas,
            ticket_medio=ticket_medio,
            top_produtos=top_10_mais_vendidos,
            vendas_por_pagamento=vendas_por_pagamento,
            receita_total=receita_total,
            itens_vendidos=itens_vendidos,
            itens_estoque=itens_estoque,
            valor_estoque_venda=valor_estoque_venda,
            faturamento_por_evento=faturamento_por_evento,
            vendas_por_mes=vendas_por_mes,
            top_10_mais_vendidos=top_10_mais_vendidos,
            top_10_menos_vendidos=top_10_menos_vendidos,
            lucro_liquido=lucro_liquido,
            receita_operacional=receita_total,
            total_vendas=total_vendas,
            receita_por_familia=receita_por_familia,
            ranking_mais_vendidos=top_10_mais_vendidos,
            top_10_margem_lucro=top_10_margem_lucro,
            custo_total_estoque=custo_total_estoque,
            itens_fisicos_totais=itens_estoque,
            valor_potencial_venda=valor_estoque_venda,
            estoque_por_familia_qtd=estoque_por_familia_qtd,
            custo_por_familia_valor=custo_por_familia_valor,
            produtos_baixo_estoque=produtos_baixo_estoque,
        )
