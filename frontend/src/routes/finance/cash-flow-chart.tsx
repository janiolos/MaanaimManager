import { PiggyBank, Receipt } from "lucide-react";
import { useMemo, useState } from "react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { formatBRL, formatDate } from "@/lib/utils";

export interface CashFlowPoint {
  date: string;
  label: string;
  balance: number;
  revenue: number;
  expense: number;
}

const SVG_WIDTH = 600;
const SVG_HEIGHT = 240;
const PADDING = { top: 20, bottom: 40, left: 60, right: 20 };

export function CashFlowChartCard({
  hasData,
  chartData,
}: {
  hasData: boolean;
  chartData: CashFlowPoint[];
}) {
  const [hoveredIndex, setHoveredIndex] = useState<number | null>(null);

  const chartScale = useMemo(() => {
    if (chartData.length === 0) return { points: [], yZero: 0, gridLines: [] };

    const balances = chartData.map((d) => d.balance);
    const minYRaw = Math.min(0, ...balances);
    const maxYRaw = Math.max(100, ...balances);
    const yRange = maxYRaw - minYRaw;
    const minY = minYRaw - (yRange * 0.1 || 10);
    const maxY = maxYRaw + (yRange * 0.1 || 10);

    const getX = (index: number) => {
      if (chartData.length <= 1) return PADDING.left + (SVG_WIDTH - PADDING.left - PADDING.right) / 2;
      return PADDING.left + (index / (chartData.length - 1)) * (SVG_WIDTH - PADDING.left - PADDING.right);
    };

    const getY = (value: number) => {
      const heightScale = SVG_HEIGHT - PADDING.top - PADDING.bottom;
      return SVG_HEIGHT - PADDING.bottom - ((value - minY) / (maxY - minY)) * heightScale;
    };

    const points = chartData.map((d, i) => ({ x: getX(i), y: getY(d.balance), raw: d }));
    const yZero = getY(0);
    const gridLines = Array.from({ length: 4 }, (_, i) => {
      const val = minY + (i / 3) * (maxY - minY);
      return { value: val, y: getY(val) };
    });

    return { points, yZero, gridLines };
  }, [chartData]);

  const svgPathD = useMemo(() => {
    const { points } = chartScale;
    if (points.length === 0) return { line: "", area: "" };

    let linePath = `M ${points[0].x} ${points[0].y}`;
    for (let i = 1; i < points.length; i++) {
      linePath += ` L ${points[i].x} ${points[i].y}`;
    }
    const areaPath = `${linePath} L ${points[points.length - 1].x} ${SVG_HEIGHT - PADDING.bottom} L ${points[0].x} ${SVG_HEIGHT - PADDING.bottom} Z`;
    return { line: linePath, area: areaPath };
  }, [chartScale]);

  return (
    <Card className="lg:col-span-8 shadow-mm hover:shadow-mm-md transition-shadow">
      <CardHeader className="pb-2">
        <CardTitle className="text-lg font-semibold flex items-center gap-2">
          <PiggyBank className="text-primary" size={18} />
          <span>Evolução do Fluxo de Caixa</span>
        </CardTitle>
        <CardDescription>Visualização diária do saldo acumulado</CardDescription>
      </CardHeader>
      <CardContent className="pt-4">
        {!hasData ? (
          <div className="h-[240px] flex flex-col items-center justify-center border-2 border-dashed border-mm-border rounded-lg text-mm-muted">
            <Receipt className="size-10 mb-2 opacity-50" />
            <p className="text-sm">Sem lançamentos no período filtrado.</p>
          </div>
        ) : (
          <div className="relative">
            <svg width="100%" viewBox={`0 0 ${SVG_WIDTH} ${SVG_HEIGHT}`} preserveAspectRatio="xMidYMid meet" className="overflow-visible">
              <defs>
                <linearGradient id="chart-area-grad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="var(--primary)" stopOpacity="0.25" />
                  <stop offset="100%" stopColor="var(--primary)" stopOpacity="0.0" />
                </linearGradient>
              </defs>

              {chartScale.gridLines.map((line, idx) => (
                <g key={idx} className="opacity-40">
                  <line x1={PADDING.left} y1={line.y} x2={SVG_WIDTH - PADDING.right} y2={line.y} stroke="#cbd5e1" strokeDasharray="4 4" />
                  <text x={PADDING.left - 8} y={line.y + 4} textAnchor="end" className="text-[10px] font-mono fill-mm-muted">
                    {formatBRL(line.value)}
                  </text>
                </g>
              ))}

              {chartScale.yZero >= PADDING.top && chartScale.yZero <= SVG_HEIGHT - PADDING.bottom && (
                <line
                  x1={PADDING.left}
                  y1={chartScale.yZero}
                  x2={SVG_WIDTH - PADDING.right}
                  y2={chartScale.yZero}
                  stroke="#c0392b"
                  strokeWidth="1"
                  strokeDasharray="2 2"
                  className="opacity-70"
                />
              )}

              {svgPathD.area && <path d={svgPathD.area} fill="url(#chart-area-grad)" />}
              {svgPathD.line && <path d={svgPathD.line} fill="none" stroke="hsl(var(--primary))" strokeWidth="2.5" />}

              {chartScale.points.map((pt, idx) => (
                <g key={idx}>
                  <circle
                    cx={pt.x}
                    cy={pt.y}
                    r={hoveredIndex === idx ? 5 : 3.5}
                    fill={hoveredIndex === idx ? "hsl(var(--primary))" : "#ffffff"}
                    stroke="hsl(var(--primary))"
                    strokeWidth="2"
                    className="transition-all duration-150 cursor-pointer"
                    onMouseEnter={() => setHoveredIndex(idx)}
                    onMouseLeave={() => setHoveredIndex(null)}
                  />
                  <rect
                    x={pt.x - 10}
                    y={PADDING.top}
                    width={20}
                    height={SVG_HEIGHT - PADDING.top - PADDING.bottom}
                    fill="transparent"
                    className="cursor-pointer"
                    onMouseEnter={() => setHoveredIndex(idx)}
                    onMouseLeave={() => setHoveredIndex(null)}
                  />
                </g>
              ))}

              {chartScale.points.map((pt, idx) => {
                const divisor = Math.max(1, Math.ceil(chartScale.points.length / 8));
                if (idx % divisor !== 0 && idx !== chartScale.points.length - 1) return null;
                return (
                  <text key={idx} x={pt.x} y={SVG_HEIGHT - PADDING.bottom + 16} textAnchor="middle" className="text-[10px] font-medium fill-mm-muted">
                    {pt.raw.label}
                  </text>
                );
              })}
            </svg>

            {hoveredIndex !== null && chartScale.points[hoveredIndex] && (
              <div className="absolute top-2 right-2 bg-white/95 backdrop-blur-sm border border-mm-border p-3 rounded-lg shadow-lg text-xs space-y-1 z-10 transition-opacity">
                <div className="font-semibold border-b pb-1 text-primary">
                  Data: {formatDate(chartScale.points[hoveredIndex].raw.date)}
                </div>
                <div className="flex justify-between gap-4">
                  <span className="text-mm-muted">Saldo Acumulado:</span>
                  <span className="font-semibold text-primary">{formatBRL(chartScale.points[hoveredIndex].raw.balance)}</span>
                </div>
                <div className="flex justify-between gap-4 text-[11px] text-green-600">
                  <span>Entradas do Dia:</span>
                  <span className="font-mono">+{formatBRL(chartScale.points[hoveredIndex].raw.revenue)}</span>
                </div>
                <div className="flex justify-between gap-4 text-[11px] text-rose-600">
                  <span>Saídas do Dia:</span>
                  <span className="font-mono">-{formatBRL(chartScale.points[hoveredIndex].raw.expense)}</span>
                </div>
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
