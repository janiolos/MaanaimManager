"""Integração do módulo POS com Finance.

Consolida turnos de caixa do PDV em LancamentoFinanceiro de RECEITA com relatório PDF anexado.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.core.models import Evento, User
from app.finance.models import AnexoLancamento, CategoriaFinanceira, ContaCaixa, LancamentoFinanceiro
from app.pos.models import ItemVendaMobile, LocalVenda, TurnoCaixa, VendaMobile
from app.shared.security_utils import escape_html, render_html_to_pdf, resolve_media_path


def _format_currency_br(val: object) -> str:
    try:
        return f"R$ {float(str(val)):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (ValueError, TypeError):
        return "R$ 0,00"


def _format_datetime_local(dt: datetime | None, tz: ZoneInfo) -> str:
    if not dt:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(tz).strftime("%d/%m/%Y %H:%M:%S")


def _render_fechamento_html(
    *,
    local_nome: str,
    evento_nome: str,
    turno_id: int,
    aberto_em_str: str,
    aberto_por_nome: str,
    fechado_em_str: str,
    fechado_por_nome: str,
    por_forma: dict[str, Decimal],
    items_summary: list[tuple[object, ...]],
    total_vendas_sum: Decimal,
) -> str:
    rows_forma = "".join(
        f"<tr><td>{escape_html(forma)}</td><td class='text-right'>{_format_currency_br(valor)}</td></tr>"
        for forma, valor in por_forma.items()
        if valor > 0
    )
    if not rows_forma:
        rows_forma = "<tr><td colspan='2' style='text-align: center; color: #777;'>Nenhuma venda no período.</td></tr>"

    rows_items = "".join(
        f"<tr><td>{escape_html(row[0])}</td><td>{escape_html(row[1])}</td>"
        f"<td class='text-center'>{escape_html(row[2])}</td>"
        f"<td class='text-right'>{_format_currency_br(row[3])}</td></tr>"
        for row in items_summary
    )
    if not rows_items:
        rows_items = "<tr><td colspan='4' style='text-align: center; color: #777;'>Nenhum item vendido.</td></tr>"

    safe_local = escape_html(local_nome)
    safe_evento = escape_html(evento_nome)

    return f"""<!DOCTYPE html>
<html lang="pt-br">
<head>
  <meta charset="UTF-8">
  <title>Fechamento de Caixa - {safe_local}</title>
  <style>
    @page {{
      size: A4 portrait;
      margin: 2cm;
      @bottom-right {{
        content: "Página " counter(page) " de " counter(pages);
        font-size: 10pt;
        color: #666;
      }}
    }}
    body {{ font-family: Arial, sans-serif; color: #333; font-size: 11pt; }}
    h1 {{ color: #206bc4; text-align: center; margin-bottom: 5px; }}
    .header-info {{
      text-align: center; margin-bottom: 30px; color: #555; font-size: 10pt;
      border-bottom: 2px solid #206bc4; padding-bottom: 15px;
    }}
    .section-title {{
      font-size: 13pt; font-weight: bold; color: #206bc4; margin-top: 25px;
      margin-bottom: 10px; border-bottom: 1px solid #e0e0e0; padding-bottom: 5px;
    }}
    table {{ width: 100%; border-collapse: collapse; margin-bottom: 20px; font-size: 10pt; }}
    th, td {{ padding: 6px 8px; border-bottom: 1px solid #e0e0e0; text-align: left; }}
    th {{ background-color: #f8f9fa; font-weight: bold; }}
    .text-right {{ text-align: right; }}
    .text-center {{ text-align: center; }}
    .text-strong {{ font-weight: bold; }}
    .total-box {{
      background-color: #f8f9fa; border: 1px solid #e0e0e0; padding: 15px;
      margin-top: 30px; text-align: right; font-size: 12pt;
    }}
  </style>
</head>
<body>
  <h1>Relatório de Fechamento de Caixa</h1>
  <div class="header-info">
    <strong>PDV:</strong> {safe_local} &nbsp;&nbsp;|&nbsp;&nbsp; <strong>Evento:</strong> {safe_evento}<br>
    <strong>Turno:</strong> #{turno_id} &nbsp;&nbsp;|&nbsp;&nbsp; <strong>Status:</strong> FECHADO<br>
    <strong>Abertura:</strong> {escape_html(aberto_em_str)} ({escape_html(aberto_por_nome)})<br>
    <strong>Fechamento:</strong> {escape_html(fechado_em_str)} ({escape_html(fechado_por_nome)})
  </div>

  <div class="section-title">Resumo por Forma de Pagamento</div>
  <table>
    <thead><tr><th>Forma de Pagamento</th><th class="text-right">Valor Total</th></tr></thead>
    <tbody>
      {rows_forma}
      <tr class="text-strong">
        <td>Total Geral</td>
        <td class="text-right">{_format_currency_br(total_vendas_sum)}</td>
      </tr>
    </tbody>
  </table>

  <div class="section-title">Itens Vendidos (Consolidado)</div>
  <table>
    <thead>
      <tr>
        <th>Produto</th><th>Família</th>
        <th class="text-center">Quantidade</th><th class="text-right">Total</th>
      </tr>
    </thead>
    <tbody>{rows_items}</tbody>
  </table>

  <div class="total-box">
    <strong>Total do Caixa a Conciliar:</strong>
    <span class="text-strong" style="color: #2fb344; font-size: 14pt;">{_format_currency_br(total_vendas_sum)}</span>
  </div>
</body>
</html>"""


class POSFinanceIntegration:
    """Helper para consolidar turnos de caixa do PDV no Financeiro."""

    CATEGORIA_NOME = "Vendas PDV"
    CONTA_NOME = "Caixa PDV"

    FORMA_MAP = {
        "DINHEIRO": LancamentoFinanceiro.DINHEIRO,
        "PIX": LancamentoFinanceiro.PIX,
        "DÉBITO": LancamentoFinanceiro.CARTAO,
        "CRÉDITO": LancamentoFinanceiro.CARTAO,
        "MISTO": LancamentoFinanceiro.OUTRO,
    }

    @staticmethod
    async def _get_or_create_categoria_receita(session: AsyncSession) -> CategoriaFinanceira:
        stmt = select(CategoriaFinanceira).where(
            CategoriaFinanceira.tipo == CategoriaFinanceira.RECEITA,
            CategoriaFinanceira.nome == POSFinanceIntegration.CATEGORIA_NOME,
        )
        cat = (await session.execute(stmt)).scalars().first()
        if cat is None:
            stmt2 = (
                select(CategoriaFinanceira)
                .where(CategoriaFinanceira.tipo == CategoriaFinanceira.RECEITA)
                .order_by(CategoriaFinanceira.id)
            )
            cat = (await session.execute(stmt2)).scalars().first()
        if cat is None:
            cat = CategoriaFinanceira(nome=POSFinanceIntegration.CATEGORIA_NOME, tipo=CategoriaFinanceira.RECEITA)
            session.add(cat)
            await session.flush()
        return cat

    @staticmethod
    async def _get_or_create_conta_caixa(session: AsyncSession) -> ContaCaixa:
        stmt = select(ContaCaixa).where(
            ContaCaixa.nome == POSFinanceIntegration.CONTA_NOME,
            ContaCaixa.ativo.is_(True),
        )
        conta = (await session.execute(stmt)).scalars().first()
        if conta is None:
            stmt2 = select(ContaCaixa).where(ContaCaixa.ativo.is_(True)).order_by(ContaCaixa.id)
            conta = (await session.execute(stmt2)).scalars().first()
        if conta is None:
            conta = ContaCaixa(nome=POSFinanceIntegration.CONTA_NOME, ativo=True)
            session.add(conta)
            await session.flush()
        return conta

    @staticmethod
    async def consolidar_turno_e_fechar(
        session: AsyncSession,
        local_id: int,
        user_id: int,
    ) -> LocalVenda:
        # 1. Lock LocalVenda
        stmt_local = select(LocalVenda).where(LocalVenda.id == local_id).with_for_update()
        local = (await session.execute(stmt_local)).scalar_one_or_none()
        if not local:
            raise ValueError("Local de venda não encontrado")
        if not local.caixa_aberto or not local.caixa_atual_turno_id:
            raise ValueError("Caixa já está fechado")

        # 2. Buscar TurnoCaixa e validar evento ANTES de gerar arquivos
        turno = await session.get(TurnoCaixa, local.caixa_atual_turno_id)
        if not turno:
            raise ValueError("Turno de caixa não encontrado")

        evt_id = turno.evento_id or local.evento_id
        if not evt_id:
            raise ValueError("Não foi possível fechar o caixa pois não há evento associado a este turno.")

        agora_utc = datetime.now(UTC)
        tz_local = ZoneInfo(settings.TIMEZONE)
        hoje_local = agora_utc.astimezone(tz_local).date()

        turno.fechado_em = agora_utc
        turno.fechado_por_id = user_id
        turno.fechado = True

        evt = await session.get(Evento, evt_id)
        evento_nome = evt.nome if evt else "Geral"

        fechador = await session.get(User, user_id)
        fechado_por_nome = fechador.username if fechador else "Sistema"
        aberto_por_nome = turno.aberto_por.username if turno.aberto_por else "Sistema"

        # 3. Buscar vendas do turno
        stmt_vendas = (
            select(VendaMobile)
            .options(selectinload(VendaMobile.pagamentos), selectinload(VendaMobile.itens))
            .where(VendaMobile.turno_id == turno.id)
        )
        vendas = (await session.execute(stmt_vendas)).scalars().unique().all()

        total_vendas_sum = sum((v.total for v in vendas), Decimal("0.00"))
        turno.valor_fechamento = total_vendas_sum

        por_forma: dict[str, Decimal] = {}
        for venda in vendas:
            for pgto in venda.pagamentos:
                tipo_financeiro = POSFinanceIntegration.FORMA_MAP.get(pgto.tipo, LancamentoFinanceiro.OUTRO)
                por_forma[tipo_financeiro] = por_forma.get(tipo_financeiro, Decimal("0.00")) + pgto.valor

        stmt_items = (
            select(
                ItemVendaMobile.nome_produto,
                ItemVendaMobile.familia_produto,
                func.sum(ItemVendaMobile.quantidade).label("qtd"),
                func.sum(ItemVendaMobile.total_item).label("total"),
            )
            .join(VendaMobile, ItemVendaMobile.venda_id == VendaMobile.id)
            .where(VendaMobile.turno_id == turno.id)
            .group_by(ItemVendaMobile.nome_produto, ItemVendaMobile.familia_produto)
            .order_by(ItemVendaMobile.nome_produto)
        )
        items_summary = list((await session.execute(stmt_items)).all())

        # 4. Gerar e persistir PDF seguro fora do event loop
        html_str = _render_fechamento_html(
            local_nome=local.nome,
            evento_nome=evento_nome,
            turno_id=turno.id,
            aberto_em_str=_format_datetime_local(turno.aberto_em, tz_local),
            aberto_por_nome=aberto_por_nome,
            fechado_em_str=_format_datetime_local(turno.fechado_em, tz_local),
            fechado_por_nome=fechado_por_nome,
            por_forma=por_forma,
            items_summary=[tuple(r) for r in items_summary],
            total_vendas_sum=total_vendas_sum,
        )
        pdf_bytes = await render_html_to_pdf(html_str)

        media_dir = settings.resolved_media_dir
        pdf_rel_path = f"pos/fechamento_{turno.id}.pdf"

        def _save_pdf() -> None:
            dest = resolve_media_path(media_dir, pdf_rel_path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(pdf_bytes)

        await asyncio.to_thread(_save_pdf)
        turno.relatorio_pdf = pdf_rel_path

        # 5. Criar lançamentos financeiros consolidados por forma de pagamento
        categoria = await POSFinanceIntegration._get_or_create_categoria_receita(session)
        conta = await POSFinanceIntegration._get_or_create_conta_caixa(session)

        for forma, valor in por_forma.items():
            if valor <= 0:
                continue

            desc = (
                f"Consolidação Fechamento Caixa {local.nome} — "
                f"Turno: #{turno.id} — "
                f"Forma: {forma}"
            )
            lanc = LancamentoFinanceiro(
                evento_id=evt_id,
                tipo=LancamentoFinanceiro.RECEITA,
                categoria_id=categoria.id,
                conta_id=conta.id,
                data=hoje_local,
                descricao=desc,
                valor=valor,
                forma_pagamento=forma,
                criado_por_id=user_id,
                setor_origem="pos",
                pessoa=local.nome,
            )
            session.add(lanc)
            await session.flush()

            anexo = AnexoLancamento(
                lancamento_id=lanc.id,
                arquivo=pdf_rel_path,
                descricao=f"Relatório de Fechamento de Caixa - Turno #{turno.id}",
                enviado_por_id=user_id,
                enviado_em=agora_utc,
            )
            session.add(anexo)

        # 6. Encerrar estado de caixa no LocalVenda
        local.caixa_aberto = False
        local.caixa_aberto_em = None
        local.caixa_aberto_por_id = None
        local.caixa_atual_turno_id = None

        await session.flush()
        return local
