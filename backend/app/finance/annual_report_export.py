"""Exportadores HTML/PDF e CSV seguro do relatório financeiro anual."""

from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.finance.reports_export import format_currency
from app.shared.security_utils import escape_html, render_html_to_pdf, sanitize_csv_cell

SAO_PAULO_TZ = ZoneInfo("America/Sao_Paulo")

STATUS_LABELS: dict[str, str] = {
    "PLANEJADO": "Planejado",
    "EM_ANDAMENTO": "Em andamento",
    "ENCERRADO": "Encerrado",
}

FORMA_LABELS: dict[str, str] = {
    "DINHEIRO": "Dinheiro",
    "PIX": "PIX",
    "CARTAO": "Cartão",
    "OUTRO": "Outro",
}


def _format_dt_br(dt: datetime | str | None) -> str:
    if dt is None:
        return "-"
    parsed: datetime
    if isinstance(dt, str):
        try:
            parsed = datetime.fromisoformat(dt)
        except ValueError:
            return dt
    else:
        parsed = dt
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(SAO_PAULO_TZ)
    return parsed.strftime("%d/%m/%Y")


def _format_margin(val: float | None) -> str:
    if val is None:
        return "—"
    return f"{val:.1f}%".replace(".", ",")


def _build_event_rows_html(data: dict[str, Any]) -> str:
    eventos = data.get("eventos", [])
    if not eventos:
        return (
            "<tr><td colspan='8' style='text-align:center;color:#777;'>"
            "Nenhum evento encontrado neste ano.</td></tr>"
        )

    parts: list[str] = []
    for ev in eventos:
        res_cls = "text-success" if float(ev["resultado_liquido"]) >= 0 else "text-danger"
        status_label = STATUS_LABELS.get(str(ev["status"]), str(ev["status"]))
        if not ev.get("ativo", True) and ev.get("status") != "ENCERRADO":
            status_label += " (Arquivado)"
        periodo = f"{_format_dt_br(ev['data_inicio'])} a {_format_dt_br(ev['data_fim'])}"
        parts.append(
            "<tr>"
            f"<td>{escape_html(ev['nome'])}</td>"
            f"<td>{escape_html(periodo)}</td>"
            f"<td>{escape_html(status_label)}</td>"
            f"<td class='text-right'>{int(ev['qtd_lancamentos'])}</td>"
            f"<td class='text-right text-success'>{format_currency(ev['total_receitas'])}</td>"
            f"<td class='text-right text-danger'>{format_currency(ev['total_despesas'])}</td>"
            f"<td class='text-right text-strong {res_cls}'>{format_currency(ev['resultado_liquido'])}</td>"
            f"<td class='text-right'>{_format_margin(ev.get('margem_percentual'))}</td>"
            "</tr>"
        )

    total_cls = "text-success" if float(data["resultado_liquido"]) >= 0 else "text-danger"
    parts.append(
        "<tr class='total-row'>"
        f"<td colspan='3' class='text-strong'>TOTAL CONSOLIDADO ({int(data['total_eventos'])} eventos)</td>"
        f"<td class='text-right text-strong'>{int(data['total_lancamentos'])}</td>"
        f"<td class='text-right text-strong text-success'>{format_currency(data['total_receitas'])}</td>"
        f"<td class='text-right text-strong text-danger'>{format_currency(data['total_despesas'])}</td>"
        f"<td class='text-right text-strong {total_cls}'>{format_currency(data['resultado_liquido'])}</td>"
        f"<td class='text-right text-strong'>{_format_margin(data.get('margem_percentual'))}</td>"
        "</tr>"
    )
    return "".join(parts)


def _build_category_rows_html(items: list[dict[str, Any]], empty_msg: str) -> str:
    if not items:
        return f"<tr><td colspan='2' style='text-align:center;color:#777;'>{empty_msg}</td></tr>"
    return "".join(
        f"<tr><td>{escape_html(item['categoria'])}</td>"
        f"<td class='text-right'>{format_currency(item['total'])}</td></tr>"
        for item in items
    )


def _build_payment_rows_html(items: list[dict[str, Any]]) -> str:
    if not items:
        return "<tr><td colspan='4' style='text-align:center;color:#777;'>Sem movimentação no ano.</td></tr>"
    return "".join(
        "<tr>"
        f"<td>{escape_html(FORMA_LABELS.get(str(item['forma_pagamento']), str(item['forma_pagamento'])))}</td>"
        f"<td class='text-right text-success'>{format_currency(item['receitas'])}</td>"
        f"<td class='text-right text-danger'>{format_currency(item['despesas'])}</td>"
        f"<td class='text-right text-strong'>{format_currency(item['total'])}</td>"
        "</tr>"
        for item in items
    )


def render_annual_html(data: dict[str, Any]) -> str:
    """Gera HTML escapado para exportação em PDF do relatório anual."""
    ano = int(data["ano"])
    filtro_txt = "Todos os eventos do ano" if data.get("incluir_inativos") else "Somente eventos ativos"
    gerado_em = datetime.now(SAO_PAULO_TZ).strftime("%d/%m/%Y às %H:%M")
    resultado_cls = "text-success" if float(data["resultado_liquido"]) >= 0 else "text-danger"

    rows_eventos = _build_event_rows_html(data)
    rows_rec = _build_category_rows_html(data.get("receitas_por_categoria", []), "Nenhuma receita no ano.")
    rows_desp = _build_category_rows_html(data.get("despesas_por_categoria", []), "Nenhuma despesa no ano.")
    rows_formas = _build_payment_rows_html(data.get("por_forma_pagamento", []))

    return f"""<!DOCTYPE html>
<html lang="pt-br">
<head>
  <meta charset="UTF-8">
  <title>Relatório Anual {ano} - Maanaim Manager</title>
  <style>
    @page {{
      size: A4 landscape;
      margin: 1.5cm;
      @bottom-right {{
        content: "Página " counter(page) " de " counter(pages);
        font-size: 9pt;
        color: #666;
      }}
    }}
    body {{ font-family: Arial, sans-serif; color: #222; font-size: 10pt; }}
    h1 {{ color: #1d4ed8; text-align: center; margin: 0 0 4px 0; font-size: 17pt; }}
    h2 {{ color: #1e293b; font-size: 12pt; margin: 18px 0 8px 0; border-bottom: 1px solid #cbd5e1; padding-bottom: 4px; }}
    .subtitle {{ text-align: center; color: #555; font-size: 9.5pt; margin-bottom: 16px; }}
    .kpi-grid {{ display: flex; gap: 10px; margin-bottom: 16px; }}
    .kpi-card {{ flex: 1; border: 1px solid #dbe2ea; border-radius: 6px; padding: 10px 12px; background: #f8fafc; }}
    .kpi-label {{ font-size: 8.5pt; color: #64748b; text-transform: uppercase; margin-bottom: 4px; }}
    .kpi-value {{ font-size: 13pt; font-weight: bold; }}
    .kpi-sub {{ font-size: 8.5pt; color: #64748b; margin-top: 2px; }}
    table {{ width: 100%; border-collapse: collapse; margin-bottom: 14px; font-size: 9.5pt; }}
    th, td {{ padding: 6px 8px; border-bottom: 1px solid #e2e8f0; }}
    th {{ background-color: #f1f5f9; text-align: left; font-weight: bold; color: #334155; }}
    .total-row td {{ background-color: #f8fafc; border-top: 2px solid #94a3b8; }}
    .two-col {{ display: flex; gap: 18px; }}
    .two-col > div {{ flex: 1; }}
    .text-right {{ text-align: right; }}
    .text-strong {{ font-weight: bold; }}
    .text-success {{ color: #15803d; }}
    .text-danger {{ color: #be123c; }}
  </style>
</head>
<body>
  <h1>Relatório Financeiro Anual — {ano}</h1>
  <div class="subtitle">
    Resultados Consolidados dos Eventos • {escape_html(filtro_txt)} • Gerado em {escape_html(gerado_em)}
  </div>

  <div class="kpi-grid">
    <div class="kpi-card">
      <div class="kpi-label">Eventos no Ano</div>
      <div class="kpi-value">{int(data['total_eventos'])}</div>
      <div class="kpi-sub">{int(data['eventos_positivos'])} positivos • {int(data['eventos_negativos'])} negativos</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Receitas Totais</div>
      <div class="kpi-value text-success">R$ {format_currency(data['total_receitas'])}</div>
      <div class="kpi-sub">{int(data['total_lancamentos'])} lançamentos</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Despesas Totais</div>
      <div class="kpi-value text-danger">R$ {format_currency(data['total_despesas'])}</div>
      <div class="kpi-sub">Consolidado anual</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Resultado Líquido</div>
      <div class="kpi-value {resultado_cls}">R$ {format_currency(data['resultado_liquido'])}</div>
      <div class="kpi-sub">Margem: {_format_margin(data.get('margem_percentual'))} • Média/evento: R$ {format_currency(data['ticket_medio_resultado'])}</div>
    </div>
  </div>

  <h2>Resultados por Evento</h2>
  <table>
    <thead>
      <tr>
        <th>Evento</th>
        <th>Período</th>
        <th>Status</th>
        <th class="text-right">Lanç.</th>
        <th class="text-right">Receitas (R$)</th>
        <th class="text-right">Despesas (R$)</th>
        <th class="text-right">Resultado (R$)</th>
        <th class="text-right">Margem</th>
      </tr>
    </thead>
    <tbody>{rows_eventos}</tbody>
  </table>

  <div class="two-col">
    <div>
      <h2>Receitas por Categoria</h2>
      <table>
        <thead><tr><th>Categoria</th><th class="text-right">Total (R$)</th></tr></thead>
        <tbody>{rows_rec}</tbody>
      </table>
    </div>
    <div>
      <h2>Despesas por Categoria</h2>
      <table>
        <thead><tr><th>Categoria</th><th class="text-right">Total (R$)</th></tr></thead>
        <tbody>{rows_desp}</tbody>
      </table>
    </div>
  </div>

  <h2>Conciliação Anual por Forma de Pagamento</h2>
  <table>
    <thead>
      <tr>
        <th>Forma de Pagamento</th>
        <th class="text-right">Receitas (R$)</th>
        <th class="text-right">Despesas (R$)</th>
        <th class="text-right">Saldo (R$)</th>
      </tr>
    </thead>
    <tbody>{rows_formas}</tbody>
  </table>
</body>
</html>"""


async def render_annual_pdf_bytes(data: dict[str, Any]) -> bytes:
    """Renderiza PDF do relatório anual com url_fetcher restritivo."""
    return await render_html_to_pdf(render_annual_html(data))


def render_annual_csv(data: dict[str, Any]) -> str:
    """Exporta relatório anual como CSV UTF-8 (BOM) protegido contra formula injection."""
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)

    writer.writerow(["Relatorio Financeiro Anual - Resultados dos Eventos"])
    writer.writerow(["Ano", int(data["ano"])])
    writer.writerow(["Filtro", "Todos os eventos do ano" if data.get("incluir_inativos") else "Somente ativos"])
    writer.writerow([])

    writer.writerow(["RESUMO CONSOLIDADO"])
    writer.writerow(["Total de Eventos", int(data["total_eventos"])])
    writer.writerow(["Eventos Positivos", int(data["eventos_positivos"])])
    writer.writerow(["Eventos Negativos", int(data["eventos_negativos"])])
    writer.writerow(["Total de Lancamentos", int(data["total_lancamentos"])])
    writer.writerow(["Total Receitas", float(data["total_receitas"])])
    writer.writerow(["Total Despesas", float(data["total_despesas"])])
    writer.writerow(["Resultado Liquido", float(data["resultado_liquido"])])
    writer.writerow(["Margem (%)", data["margem_percentual"] if data["margem_percentual"] is not None else ""])
    writer.writerow(["Resultado Medio por Evento", float(data["ticket_medio_resultado"])])
    writer.writerow([])

    writer.writerow(["RESULTADOS POR EVENTO"])
    writer.writerow(["ID", "Evento", "Inicio", "Fim", "Status", "Ativo", "Lancamentos", "Receitas", "Despesas", "Resultado", "Margem (%)"])
    for ev in data.get("eventos", []):
        writer.writerow(
            [
                int(ev["evento_id"]),
                sanitize_csv_cell(ev["nome"]),
                _format_dt_br(ev["data_inicio"]),
                _format_dt_br(ev["data_fim"]),
                sanitize_csv_cell(ev["status"]),
                "Sim" if ev.get("ativo", True) else "Nao",
                int(ev["qtd_lancamentos"]),
                float(ev["total_receitas"]),
                float(ev["total_despesas"]),
                float(ev["resultado_liquido"]),
                ev["margem_percentual"] if ev.get("margem_percentual") is not None else "",
            ]
        )
    writer.writerow([])

    writer.writerow(["RESUMO MENSAL"])
    writer.writerow(["Mes", "Eventos", "Receitas", "Despesas", "Resultado"])
    for m in data.get("por_mes", []):
        writer.writerow(
            [
                sanitize_csv_cell(m["mes_label"]),
                int(m["qtd_eventos"]),
                float(m["total_receitas"]),
                float(m["total_despesas"]),
                float(m["resultado_liquido"]),
            ]
        )
    writer.writerow([])

    writer.writerow(["RECEITAS POR CATEGORIA", "Total"])
    for item in data.get("receitas_por_categoria", []):
        writer.writerow([sanitize_csv_cell(item["categoria"]), float(item["total"])])
    writer.writerow([])

    writer.writerow(["DESPESAS POR CATEGORIA", "Total"])
    for item in data.get("despesas_por_categoria", []):
        writer.writerow([sanitize_csv_cell(item["categoria"]), float(item["total"])])
    writer.writerow([])

    writer.writerow(["FORMA DE PAGAMENTO", "Receitas", "Despesas", "Saldo"])
    for item in data.get("por_forma_pagamento", []):
        writer.writerow(
            [
                sanitize_csv_cell(item["forma_pagamento"]),
                float(item["receitas"]),
                float(item["despesas"]),
                float(item["total"]),
            ]
        )

    return buf.getvalue()
