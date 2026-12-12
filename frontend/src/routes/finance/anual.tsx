import { CalendarRange, Download } from "lucide-react";
import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";
import { cn, formatBRL, formatDate } from "@/lib/utils";
import { AnnualMonthlyChartCard } from "@/routes/finance/annual-chart";
import { useAnnualReport } from "@/routes/finance/hooks";
import { FORMA_PAGAMENTO_LABELS } from "@/routes/finance/types";

const STATUS_BADGE: Record<string, { label: string; variant: "default" | "secondary" | "success" | "outline" }> = {
  PLANEJADO: { label: "Planejado", variant: "secondary" },
  EM_ANDAMENTO: { label: "Em andamento", variant: "success" },
  ENCERRADO: { label: "Encerrado", variant: "outline" },
};

async function triggerDownload(url: string, params: Record<string, unknown>, filename: string, mime: string) {
  const response = await api.get(url, { params, responseType: "blob" });
  const blob = new Blob([response.data], { type: mime });
  const blobUrl = window.URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = blobUrl;
  link.setAttribute("download", filename);
  document.body.appendChild(link);
  link.click();
  link.parentNode?.removeChild(link);
  window.URL.revokeObjectURL(blobUrl);
}

export function AnnualReportPage() {
  const location = useLocation();
  const [selectedAno, setSelectedAno] = useState<number | undefined>(undefined);
  const [incluirInativos, setIncluirInativos] = useState(true);
  const [isDownloadingPdf, setIsDownloadingPdf] = useState(false);
  const [isDownloadingCsv, setIsDownloadingCsv] = useState(false);

  const { data, isLoading, isError } = useAnnualReport(selectedAno, incluirInativos);
  const activeAno = selectedAno ?? data?.ano;

  const handleDownloadPDF = async () => {
    if (!activeAno) return;
    try {
      setIsDownloadingPdf(true);
      await triggerDownload(
        "/finance/relatorios/anual/pdf",
        { ano: activeAno, incluir_inativos: incluirInativos },
        `relatorio_anual_${activeAno}.pdf`,
        "application/pdf",
      );
    } catch {
      toast.error("Não foi possível gerar o PDF do relatório anual.");
    } finally {
      setIsDownloadingPdf(false);
    }
  };

  const handleDownloadCSV = async () => {
    if (!activeAno) return;
    try {
      setIsDownloadingCsv(true);
      await triggerDownload(
        "/finance/relatorios/anual/csv",
        { ano: activeAno, incluir_inativos: incluirInativos },
        `relatorio_anual_${activeAno}.csv`,
        "text/csv;charset=utf-8",
      );
    } catch {
      toast.error("Não foi possível exportar o CSV do relatório anual.");
    } finally {
      setIsDownloadingCsv(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold font-display flex items-center gap-2">
            <CalendarRange className="size-6 text-primary" />
            <span>Relatório Anual</span>
          </h1>
          <p className="text-sm text-mm-muted">
            Resultados financeiros consolidados de todos os eventos do ano
          </p>
        </div>
        {data && (
          <div className="flex gap-2">
            <Button variant="outline" onClick={handleDownloadPDF} disabled={isDownloadingPdf}>
              <Download className="mr-2" size={16} />
              {isDownloadingPdf ? "Gerando PDF..." : "Exportar PDF"}
            </Button>
            <Button variant="outline" onClick={handleDownloadCSV} disabled={isDownloadingCsv}>
              <Download className="mr-2" size={16} />
              {isDownloadingCsv ? "Gerando CSV..." : "Exportar CSV"}
            </Button>
          </div>
        )}
      </div>

      <div className="flex border-b border-mm-border mb-4">
        <Link
          to="/finance/dashboard"
          className={cn(
            "px-4 py-2 border-b-2 font-medium text-sm transition-all duration-200",
            location.pathname === "/finance/dashboard"
              ? "border-primary text-primary font-semibold"
              : "border-transparent text-mm-muted hover:text-foreground",
          )}
        >
          Painel Geral
        </Link>
        <Link
          to="/finance"
          className={cn(
            "px-4 py-2 border-b-2 font-medium text-sm transition-all duration-200",
            location.pathname === "/finance"
              ? "border-primary text-primary font-semibold"
              : "border-transparent text-mm-muted hover:text-foreground",
          )}
        >
          Lançamentos
        </Link>
        <Link
          to="/finance/relatorios"
          className={cn(
            "px-4 py-2 border-b-2 font-medium text-sm transition-all duration-200",
            location.pathname.startsWith("/finance/relatorios")
              ? "border-primary text-primary font-semibold"
              : "border-transparent text-mm-muted hover:text-foreground",
          )}
        >
          Relatórios
        </Link>
      </div>

      <Card>
        <CardContent className="pt-6">
          <div className="flex flex-wrap items-end gap-6">
            <div className="space-y-1.5 min-w-[160px]">
              <Label htmlFor="annual-year-select">Ano de referência</Label>
              <select
                id="annual-year-select"
                aria-label="Ano de referência"
                value={activeAno ?? ""}
                onChange={(e) => setSelectedAno(Number(e.target.value))}
                className="flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
              >
                {(data?.anos_disponiveis ?? [new Date().getFullYear()]).map((yr) => (
                  <option key={yr} value={yr}>
                    {yr}
                  </option>
                ))}
              </select>
            </div>

            <label className="flex items-center gap-2 pb-1.5 text-sm cursor-pointer select-none">
              <input
                type="checkbox"
                checked={incluirInativos}
                onChange={(e) => setIncluirInativos(e.target.checked)}
                className="h-4 w-4 rounded border-input accent-primary"
              />
              <span>Incluir eventos arquivados/inativos</span>
            </label>
          </div>
        </CardContent>
      </Card>

      {isLoading && <p className="text-sm text-mm-muted">Carregando relatório anual...</p>}
      {isError && (
        <p className="text-sm text-destructive">
          Erro ao carregar o relatório anual. Verifique suas permissões financeiras e tente novamente.
        </p>
      )}

      {data && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm text-mm-muted">Eventos em {data.ano}</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-2xl font-bold">{data.total_eventos}</p>
                <p className="text-xs text-mm-muted mt-1">
                  {data.eventos_positivos} positivos • {data.eventos_negativos} negativos
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm text-mm-muted">Receitas Totais</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-2xl font-bold text-green-600">{formatBRL(data.total_receitas)}</p>
                <p className="text-xs text-mm-muted mt-1">
                  {data.total_lancamentos} lançamentos no ano
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm text-mm-muted">Despesas Totais</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-2xl font-bold text-rose-600">{formatBRL(data.total_despesas)}</p>
                <p className="text-xs text-mm-muted mt-1">Consolidado de todos os eventos</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm text-mm-muted">Resultado Líquido</CardTitle>
              </CardHeader>
              <CardContent>
                <p
                  className={`text-2xl font-bold ${
                    Number(data.resultado_liquido) >= 0 ? "text-primary" : "text-destructive"
                  }`}
                >
                  {formatBRL(data.resultado_liquido)}
                </p>
                <p className="text-xs text-mm-muted mt-1">
                  Margem:{" "}
                  {data.margem_percentual !== null ? `${data.margem_percentual.toFixed(1)}%` : "—"} •
                  Média/evento: {formatBRL(data.ticket_medio_resultado)}
                </p>
              </CardContent>
            </Card>
          </div>

          <AnnualMonthlyChartCard ano={data.ano} months={data.por_mes} />

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Resultados por Evento ({data.ano})</CardTitle>
            </CardHeader>
            <CardContent className="p-0 overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b text-left text-xs uppercase text-mm-muted">
                    <th className="px-4 py-2.5">Evento</th>
                    <th className="px-4 py-2.5">Período</th>
                    <th className="px-4 py-2.5">Status</th>
                    <th className="px-4 py-2.5 text-right">Lanç.</th>
                    <th className="px-4 py-2.5 text-right">Receitas</th>
                    <th className="px-4 py-2.5 text-right">Despesas</th>
                    <th className="px-4 py-2.5 text-right">Resultado</th>
                    <th className="px-4 py-2.5 text-right">Margem</th>
                  </tr>
                </thead>
                <tbody>
                  {data.eventos.length === 0 ? (
                    <tr>
                      <td colSpan={8} className="px-4 py-8 text-center text-mm-muted">
                        Nenhum evento encontrado para o ano {data.ano}.
                      </td>
                    </tr>
                  ) : (
                    <>
                      {data.eventos.map((ev) => {
                        const badge = STATUS_BADGE[ev.status] ?? { label: ev.status, variant: "outline" as const };
                        const positivo = Number(ev.resultado_liquido) >= 0;
                        return (
                          <tr key={ev.evento_id} className="border-b hover:bg-muted/30">
                            <td className="px-4 py-2.5 font-medium">
                              {ev.nome}
                              {!ev.ativo && ev.status !== "ENCERRADO" && (
                                <Badge variant="outline" className="ml-2">
                                  Arquivado
                                </Badge>
                              )}
                            </td>
                            <td className="px-4 py-2.5 text-mm-muted whitespace-nowrap">
                              {formatDate(ev.data_inicio)} — {formatDate(ev.data_fim)}
                            </td>
                            <td className="px-4 py-2.5">
                              <Badge variant={badge.variant}>{badge.label}</Badge>
                            </td>
                            <td className="px-4 py-2.5 text-right font-mono">{ev.qtd_lancamentos}</td>
                            <td className="px-4 py-2.5 text-right font-mono text-green-600">
                              {formatBRL(ev.total_receitas)}
                            </td>
                            <td className="px-4 py-2.5 text-right font-mono text-rose-600">
                              {formatBRL(ev.total_despesas)}
                            </td>
                            <td
                              className={`px-4 py-2.5 text-right font-mono font-semibold ${
                                positivo ? "text-primary" : "text-destructive"
                              }`}
                            >
                              {formatBRL(ev.resultado_liquido)}
                            </td>
                            <td className="px-4 py-2.5 text-right font-mono text-mm-muted">
                              {ev.margem_percentual !== null ? `${ev.margem_percentual.toFixed(1)}%` : "—"}
                            </td>
                          </tr>
                        );
                      })}
                      <tr className="font-bold border-t-2 bg-muted/20">
                        <td colSpan={3} className="px-4 py-2.5">
                          TOTAL CONSOLIDADO ({data.total_eventos} eventos)
                        </td>
                        <td className="px-4 py-2.5 text-right font-mono">{data.total_lancamentos}</td>
                        <td className="px-4 py-2.5 text-right font-mono text-green-600">
                          {formatBRL(data.total_receitas)}
                        </td>
                        <td className="px-4 py-2.5 text-right font-mono text-rose-600">
                          {formatBRL(data.total_despesas)}
                        </td>
                        <td
                          className={`px-4 py-2.5 text-right font-mono ${
                            Number(data.resultado_liquido) >= 0 ? "text-primary" : "text-destructive"
                          }`}
                        >
                          {formatBRL(data.resultado_liquido)}
                        </td>
                        <td className="px-4 py-2.5 text-right font-mono">
                          {data.margem_percentual !== null ? `${data.margem_percentual.toFixed(1)}%` : "—"}
                        </td>
                      </tr>
                    </>
                  )}
                </tbody>
              </table>
            </CardContent>
          </Card>

          <div className="grid gap-6 md:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Receitas por Categoria ({data.ano})</CardTitle>
              </CardHeader>
              <CardContent className="p-0">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b text-left text-xs uppercase text-mm-muted">
                      <th className="px-4 py-2">Categoria</th>
                      <th className="px-4 py-2 text-right">Valor</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.receitas_por_categoria.length === 0 ? (
                      <tr>
                        <td colSpan={2} className="px-4 py-4 text-center text-mm-muted">
                          Nenhuma receita no ano.
                        </td>
                      </tr>
                    ) : (
                      data.receitas_por_categoria.map((r) => (
                        <tr key={r.categoria} className="border-b">
                          <td className="px-4 py-2">{r.categoria}</td>
                          <td className="px-4 py-2 text-right font-mono text-green-600">
                            {formatBRL(r.total)}
                          </td>
                        </tr>
                      ))
                    )}
                    <tr className="font-bold border-t-2">
                      <td className="px-4 py-2">TOTAL</td>
                      <td className="px-4 py-2 text-right font-mono">{formatBRL(data.total_receitas)}</td>
                    </tr>
                  </tbody>
                </table>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">Despesas por Categoria ({data.ano})</CardTitle>
              </CardHeader>
              <CardContent className="p-0">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b text-left text-xs uppercase text-mm-muted">
                      <th className="px-4 py-2">Categoria</th>
                      <th className="px-4 py-2 text-right">Valor</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.despesas_por_categoria.length === 0 ? (
                      <tr>
                        <td colSpan={2} className="px-4 py-4 text-center text-mm-muted">
                          Nenhuma despesa no ano.
                        </td>
                      </tr>
                    ) : (
                      data.despesas_por_categoria.map((r) => (
                        <tr key={r.categoria} className="border-b">
                          <td className="px-4 py-2">{r.categoria}</td>
                          <td className="px-4 py-2 text-right font-mono text-rose-600">
                            {formatBRL(r.total)}
                          </td>
                        </tr>
                      ))
                    )}
                    <tr className="font-bold border-t-2">
                      <td className="px-4 py-2">TOTAL</td>
                      <td className="px-4 py-2 text-right font-mono">{formatBRL(data.total_despesas)}</td>
                    </tr>
                  </tbody>
                </table>
              </CardContent>
            </Card>
          </div>

          {data.por_forma_pagamento.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Conciliação Anual por Forma de Pagamento</CardTitle>
              </CardHeader>
              <CardContent className="p-0 overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b text-left text-xs uppercase text-mm-muted">
                      <th className="px-4 py-2">Forma de Pagamento</th>
                      <th className="px-4 py-2 text-right">Receitas</th>
                      <th className="px-4 py-2 text-right">Despesas</th>
                      <th className="px-4 py-2 text-right">Saldo</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.por_forma_pagamento.map((f) => (
                      <tr key={f.forma_pagamento} className="border-b">
                        <td className="px-4 py-2 font-medium">
                          {FORMA_PAGAMENTO_LABELS[f.forma_pagamento] ?? f.forma_pagamento}
                        </td>
                        <td className="px-4 py-2 text-right font-mono text-green-600">
                          {formatBRL(f.receitas)}
                        </td>
                        <td className="px-4 py-2 text-right font-mono text-rose-600">
                          {formatBRL(f.despesas)}
                        </td>
                        <td className="px-4 py-2 text-right font-mono font-semibold">
                          {formatBRL(f.total)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </CardContent>
            </Card>
          )}
        </>
      )}
    </div>
  );
}
