import { BarChart3 } from "lucide-react";
import { useMemo, useState } from "react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { formatBRL } from "@/lib/utils";
import type { AnnualMonthLine } from "@/routes/finance/types";

const SVG_WIDTH = 720;
const SVG_HEIGHT = 230;
const PADDING = { top: 20, bottom: 34, left: 68, right: 16 };

function compactBRL(value: number): string {
  if (Math.abs(value) >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`;
  if (Math.abs(value) >= 1_000) return `${(value / 1_000).toFixed(0)}k`;
  return value.toFixed(0);
}

export function AnnualMonthlyChartCard({
  ano,
  months,
}: {
  ano: number;
  months: AnnualMonthLine[];
}) {
  const [hoveredMes, setHoveredMes] = useState<number | null>(null);

  const parsed = useMemo(
    () =>
      months.map((m) => ({
        ...m,
        rec: Number.parseFloat(m.total_receitas) || 0,
        desp: Number.parseFloat(m.total_despesas) || 0,
        res: Number.parseFloat(m.resultado_liquido) || 0,
      })),
    [months],
  );

  const hasActivity = parsed.some((m) => m.rec > 0 || m.desp > 0 || m.qtd_eventos > 0);
  const maxVal = useMemo(() => {
    const peak = Math.max(100, ...parsed.flatMap((m) => [m.rec, m.desp]));
    return peak * 1.15;
  }, [parsed]);

  const plotWidth = SVG_WIDTH - PADDING.left - PADDING.right;
  const plotHeight = SVG_HEIGHT - PADDING.top - PADDING.bottom;
  const groupWidth = plotWidth / Math.max(parsed.length, 1);
  const barWidth = Math.min(18, (groupWidth - 10) / 2);

  const toY = (val: number) => PADDING.top + plotHeight - (val / maxVal) * plotHeight;
  const gridSteps = [0, 0.25, 0.5, 0.75, 1];
  const hovered = hoveredMes !== null ? parsed.find((m) => m.mes === hoveredMes) ?? null : null;

  return (
    <Card>
      <CardHeader className="pb-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="text-base flex items-center gap-2">
              <BarChart3 className="text-primary" size={18} />
              <span>Desempenho Mensal dos Eventos ({ano})</span>
            </CardTitle>
            <CardDescription>
              Receitas e despesas agrupadas pelo mês de início de cada evento
            </CardDescription>
          </div>
          <div className="flex items-center gap-4 text-xs text-mm-muted">
            <span className="flex items-center gap-1.5">
              <span className="inline-block h-2.5 w-2.5 rounded-sm bg-emerald-500" /> Receitas
            </span>
            <span className="flex items-center gap-1.5">
              <span className="inline-block h-2.5 w-2.5 rounded-sm bg-rose-500" /> Despesas
            </span>
          </div>
        </div>
      </CardHeader>
      <CardContent>
        {!hasActivity ? (
          <div className="py-10 text-center text-sm text-mm-muted">
            Nenhuma movimentação financeira registrada para eventos de {ano}.
          </div>
        ) : (
          <div className="space-y-2">
            <div className="h-6 text-xs text-mm-muted flex flex-wrap items-center justify-between">
              {hovered ? (
                <div className="flex flex-wrap items-center gap-3">
                  <span className="font-semibold text-foreground">
                    {hovered.mes_label}/{ano} ({hovered.qtd_eventos}{" "}
                    {hovered.qtd_eventos === 1 ? "evento" : "eventos"})
                  </span>
                  <span className="text-emerald-600 font-mono">Rec: {formatBRL(hovered.rec)}</span>
                  <span className="text-rose-600 font-mono">Desp: {formatBRL(hovered.desp)}</span>
                  <span
                    className={`font-mono font-semibold ${hovered.res >= 0 ? "text-primary" : "text-destructive"}`}
                  >
                    Res: {formatBRL(hovered.res)}
                  </span>
                </div>
              ) : (
                <span>Passe o mouse sobre um mês para detalhar receitas, despesas e resultado.</span>
              )}
            </div>

            <div className="w-full overflow-x-auto">
              <svg
                viewBox={`0 0 ${SVG_WIDTH} ${SVG_HEIGHT}`}
                className="w-full min-w-[560px] h-auto"
                role="img"
                aria-label={`Gráfico mensal de receitas e despesas dos eventos de ${ano}`}
              >
                {gridSteps.map((ratio) => {
                  const val = maxVal * ratio;
                  const y = toY(val);
                  return (
                    <g key={ratio}>
                      <line
                        x1={PADDING.left}
                        x2={SVG_WIDTH - PADDING.right}
                        y1={y}
                        y2={y}
                        stroke="#e2e8f0"
                        strokeDasharray={ratio === 0 ? undefined : "3 3"}
                      />
                      <text
                        x={PADDING.left - 8}
                        y={y + 4}
                        textAnchor="end"
                        fontSize="10"
                        fill="#64748b"
                      >
                        R$ {compactBRL(val)}
                      </text>
                    </g>
                  );
                })}

                {parsed.map((m, idx) => {
                  const xCenter = PADDING.left + idx * groupWidth + groupWidth / 2;
                  const recH = (m.rec / maxVal) * plotHeight;
                  const despH = (m.desp / maxVal) * plotHeight;
                  const isHovered = hoveredMes === m.mes;

                  return (
                    <g
                      key={m.mes}
                      onMouseEnter={() => setHoveredMes(m.mes)}
                      onMouseLeave={() => setHoveredMes(null)}
                      className="cursor-pointer"
                    >
                      <rect
                        x={PADDING.left + idx * groupWidth}
                        y={PADDING.top}
                        width={groupWidth}
                        height={plotHeight}
                        fill={isHovered ? "rgba(148, 163, 184, 0.12)" : "transparent"}
                      />
                      <rect
                        x={xCenter - barWidth - 1.5}
                        y={PADDING.top + plotHeight - recH}
                        width={barWidth}
                        height={Math.max(recH, m.rec > 0 ? 2 : 0)}
                        rx={3}
                        fill="#10b981"
                      />
                      <rect
                        x={xCenter + 1.5}
                        y={PADDING.top + plotHeight - despH}
                        width={barWidth}
                        height={Math.max(despH, m.desp > 0 ? 2 : 0)}
                        rx={3}
                        fill="#f43f5e"
                      />
                      <text
                        x={xCenter}
                        y={SVG_HEIGHT - 12}
                        textAnchor="middle"
                        fontSize="11"
                        fontWeight={isHovered ? "700" : "500"}
                        fill={isHovered ? "#0f172a" : "#64748b"}
                      >
                        {m.mes_label}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
