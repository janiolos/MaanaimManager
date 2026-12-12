"""Exportadores de relatórios financeiros (HTML/PDF via WeasyPrint e CSV seguro)."""

from __future__ import annotations

import csv
import io
from typing import Any

from app.shared.security_utils import escape_html, render_html_to_pdf, sanitize_csv_cell


def format_currency(val: Any) -> str:
    try:
        return f"{float(val):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (ValueError, TypeError):
        return "0,00"


def format_date_br(iso_str: str | None) -> str | None:
    if not iso_str:
        return None
    parts = iso_str.split("-")
    if len(parts) == 3:
        return f"{parts[2]}/{parts[1]}/{parts[0]}"
    return iso_str


def render_dre_html(data: dict[str, Any], evento_nome: str) -> str:
    """Gera HTML escapado para o PDF do DRE."""
    rows_rec = "".join(
        f"<tr><td>{escape_html(r['categoria'] or '(Sem categoria)')}</td>"
        f"<td class='text-right'>{format_currency(r['total'])}</td></tr>"
        for r in data["receitas_por_categoria"]
    )
    if not rows_rec:
        rows_rec = (
            "<tr><td colspan='2' style='text-align: center; color: #777;'>"
            "Nenhuma receita no período.</td></tr>"
        )
    else:
        rows_rec += (
            f"<tr><td class='text-strong'>Total de Receitas</td>"
            f"<td class='text-right text-strong text-success'>"
            f"{format_currency(data['total_receitas'])}</td></tr>"
        )

    rows_desp = "".join(
        f"<tr><td>{escape_html(r['categoria'] or '(Sem categoria)')}</td>"
        f"<td class='text-right'>{format_currency(r['total'])}</td></tr>"
        for r in data["despesas_por_categoria"]
    )
    if not rows_desp:
        rows_desp = (
            "<tr><td colspan='2' style='text-align: center; color: #777;'>"
            "Nenhuma despesa no período.</td></tr>"
        )
    else:
        rows_desp += (
            f"<tr><td class='text-strong'>Total de Despesas</td>"
            f"<td class='text-right text-strong text-danger'>"
            f"{format_currency(data['total_despesas'])}</td></tr>"
        )

    di_br = format_date_br(data.get("data_inicio"))
    df_br = format_date_br(data.get("data_fim"))
    if di_br and df_br:
        periodo_str = f"{di_br} a {df_br}"
    elif di_br:
        periodo_str = f"A partir de {di_br}"
    elif df_br:
        periodo_str = f"Até {df_br}"
    else:
        periodo_str = "Todo o período"

    resultado_liquido = data["resultado_liquido"]
    resultado_class = "text-success" if float(resultado_liquido) >= 0 else "text-danger"
    safe_evento = escape_html(evento_nome)
    safe_periodo = escape_html(periodo_str)

    return f"""<!DOCTYPE html>
<html lang="pt-br">
<head>
  <meta charset="UTF-8">
  <title>DRE - {safe_evento}</title>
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
    body {{ font-family: Arial, sans-serif; color: #333; font-size: 12pt; }}
    h1 {{ color: #206bc4; text-align: center; margin-bottom: 5px; }}
    .header-info {{ text-align: center; margin-bottom: 30px; color: #555; font-size: 11pt; }}
    table {{ width: 100%; border-collapse: collapse; margin-bottom: 20px; font-size: 11pt; }}
    th, td {{ padding: 8px 10px; border-bottom: 1px solid #e0e0e0; }}
    th {{ background-color: #f8f9fa; text-align: left; font-weight: bold; }}
    .text-right {{ text-align: right; }}
    .text-strong {{ font-weight: bold; }}
    .text-success {{ color: #2fb344; }}
    .text-danger {{ color: #d63939; }}
    .bg-light {{ background-color: #f8f9fa; }}
    .summary-box {{ border: 1px solid #ddd; padding: 15px; margin-bottom: 30px; border-radius: 4px; }}
    .summary-row {{ display: flex; justify-content: space-between; margin-bottom: 10px; }}
    .summary-row:last-child {{
      margin-bottom: 0; padding-top: 10px; border-top: 2px solid #ddd;
      font-size: 14pt; font-weight: bold;
    }}
  </style>
</head>
<body>
  <h1>Demonstrativo de Resultado do Exercício (DRE)</h1>
  <div class="header-info">
    <strong>Evento:</strong> {safe_evento}<br>
    <strong>Período:</strong> {safe_periodo}
  </div>

  <div class="summary-box bg-light">
    <div class="summary-row text-success">
      <span>Total Receitas (+)</span>
      <span>R$ {format_currency(data['total_receitas'])}</span>
    </div>
    <div class="summary-row text-danger">
      <span>Total Despesas (-)</span>
      <span>R$ {format_currency(data['total_despesas'])}</span>
    </div>
    <div class="summary-row {resultado_class}">
      <span>Resultado Líquido</span>
      <span>R$ {format_currency(resultado_liquido)}</span>
    </div>
  </div>

  <h3>Receitas por Categoria</h3>
  <table>
    <thead><tr><th>Categoria</th><th class="text-right">Total (R$)</th></tr></thead>
    <tbody>{rows_rec}</tbody>
  </table>

  <h3 style="margin-top: 30px;">Despesas por Categoria</h3>
  <table>
    <thead><tr><th>Categoria</th><th class="text-right">Total (R$)</th></tr></thead>
    <tbody>{rows_desp}</tbody>
  </table>
</body>
</html>"""


async def render_dre_pdf_bytes(data: dict[str, Any], evento_nome: str) -> bytes:
    html_str = render_dre_html(data, evento_nome)
    return await render_html_to_pdf(html_str)


def render_dre_csv(data: dict[str, Any], evento_nome: str, data_inicio: str | None, data_fim: str | None) -> str:
    """Exporta DRE como CSV com BOM UTF-8 e proteção contra formula injection."""
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow(["DRE - Demonstrativo de Resultado do Exercicio"])
    writer.writerow([sanitize_csv_cell(f"Evento: {evento_nome}")])
    writer.writerow([f"Periodo: {data_inicio or '-'} a {data_fim or '-'}"])
    writer.writerow([])
    writer.writerow(["Receitas por Categoria", "Total"])
    for r in data["receitas_por_categoria"]:
        writer.writerow([sanitize_csv_cell(r["categoria"] or "(Sem categoria)"), float(r["total"])])
    writer.writerow(["TOTAL RECEITAS", float(data["total_receitas"])])
    writer.writerow([])
    writer.writerow(["Despesas por Categoria", "Total"])
    for d in data["despesas_por_categoria"]:
        writer.writerow([sanitize_csv_cell(d["categoria"] or "(Sem categoria)"), float(d["total"])])
    writer.writerow(["TOTAL DESPESAS", float(data["total_despesas"])])
    writer.writerow([])
    writer.writerow(["RESULTADO LIQUIDO", float(data["resultado_liquido"])])
    return buf.getvalue()
