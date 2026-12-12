import { escapeHtml, formatBRL } from "@/lib/utils";
import { PAGAMENTO_LABELS, type VendaOut } from "@/routes/pos/types";

export interface ResumoCaixaPrint {
  aberto_em: string | null;
  total_vendas: number;
  soma_total: number;
  por_forma: Record<string, number>;
}

export function imprimirExtratoVenda(venda: VendaOut, localNome: string): void {
  const win = window.open("", "_blank", "width=400,height=600");
  if (!win) return;

  const html = `
    <html><head><title>Extrato #${escapeHtml(venda.id)}</title></head>
    <body style="font-family:monospace;width:300px;margin:0 auto;color:#000;padding:16px;">
      <h3 style="text-align:center;margin-bottom:4px;font-size:16px;">${escapeHtml(localNome)}</h3>
      <p style="text-align:center;margin-top:0;font-size:12px;">
        ${escapeHtml(new Date(venda.data_hora).toLocaleString("pt-BR"))}<br>
        Cupom Não Fiscal — Ref: ${escapeHtml(venda.id_referencia.slice(0, 8))}
      </p>
      <hr style="border-top:1px dashed #000;margin:8px 0;">
      <table style="width:100%;font-size:12px;">
        <thead><tr><th style="text-align:left;">Item</th><th>Qtd</th><th style="text-align:right;">Total</th></tr></thead>
        <tbody>
          ${venda.itens
            .map(
              (i) =>
                `<tr>
                  <td style="text-align:left;">${escapeHtml(i.nome_produto)}</td>
                  <td style="text-align:center;">${escapeHtml(i.quantidade)}</td>
                  <td style="text-align:right;">${escapeHtml(formatBRL(Number(i.total_item)))}</td>
                </tr>`
            )
            .join("")}
        </tbody>
      </table>
      <hr style="border-top:1px dashed #000;margin:8px 0;">
      <div style="display:flex;justify-content:space-between;font-weight:bold;font-size:14px;">
        <span>TOTAL</span>
        <span>${escapeHtml(formatBRL(Number(venda.total)))}</span>
      </div>
      <div style="margin-top:8px;font-size:11px;">
        ${venda.pagamentos
          .map(
            (p) =>
              `<div style="display:flex;justify-content:space-between;">
                <span>${escapeHtml(PAGAMENTO_LABELS[p.tipo] ?? p.tipo)}</span>
                <span>${escapeHtml(formatBRL(Number(p.valor)))}</span>
              </div>`
          )
          .join("")}
      </div>
    </body></html>
  `;
  win.document.write(html);
  win.document.close();
  setTimeout(() => win.print(), 250);
}

export function imprimirRelatorioTurno(resumoCaixa: ResumoCaixaPrint, localNome: string): void {
  const win = window.open("", "_blank", "width=400,height=600");
  if (!win) return;

  const safeLocal = escapeHtml(localNome);
  const formasHtml = Object.entries(resumoCaixa.por_forma)
    .map(
      ([forma, valor]) =>
        `<div style="display:flex;justify-content:space-between;margin-bottom:4px;">
          <span>${escapeHtml(PAGAMENTO_LABELS[forma] ?? forma)}</span>
          <span>${escapeHtml(formatBRL(valor))}</span>
        </div>`
    )
    .join("");

  const abertoEmStr = resumoCaixa.aberto_em
    ? new Date(resumoCaixa.aberto_em).toLocaleString("pt-BR")
    : "N/A";

  const html = `
    <html><head><title>Fechamento de Caixa — ${safeLocal}</title></head>
    <body style="font-family:monospace;width:300px;margin:0 auto;color:#000;padding:16px;">
      <h3 style="text-align:center;margin-bottom:4px;font-size:16px;">FECHAMENTO DE CAIXA</h3>
      <h4 style="text-align:center;margin-top:0;font-size:14px;">${safeLocal}</h4>
      <p style="text-align:center;font-size:11px;">
        Aberto em: ${escapeHtml(abertoEmStr)}<br>
        Gerado em: ${escapeHtml(new Date().toLocaleString("pt-BR"))}
      </p>
      <hr style="border-top:1px dashed #000;margin:8px 0;">
      <div style="font-size:12px;">
        <div style="display:flex;justify-content:space-between;margin-bottom:4px;">
          <span>Qtd Vendas:</span>
          <span>${escapeHtml(resumoCaixa.total_vendas)}</span>
        </div>
        <div style="display:flex;justify-content:space-between;margin-bottom:4px;font-weight:bold;">
          <span>Total Geral:</span>
          <span>${escapeHtml(formatBRL(resumoCaixa.soma_total))}</span>
        </div>
      </div>
      <hr style="border-top:1px dashed #000;margin:8px 0;">
      <h5 style="margin:8px 0 4px 0;font-size:12px;text-align:left;">RESUMO POR FORMA DE PAGAMENTO</h5>
      <div style="font-size:11px;">
        ${formasHtml || '<div style="text-align:center;color:#666;">Nenhuma venda realizada</div>'}
      </div>
      <hr style="border-top:1px dashed #000;margin:16px 0 24px 0;">
      <div style="text-align:center;font-size:10px;margin-top:16px;">
        __________________________________<br>
        Assinatura do Operador
      </div>
    </body></html>
  `;
  win.document.write(html);
  win.document.close();
  setTimeout(() => win.print(), 250);
}
