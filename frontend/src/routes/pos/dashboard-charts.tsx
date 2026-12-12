import React from "react";

export interface VerticalBarChartProps {
  data: Record<string, number>;
  color: string;
}

export function VerticalBarChart({ data, color }: VerticalBarChartProps) {
  const entries = Object.entries(data);
  if (entries.length === 0) {
    return (
      <div className="flex h-40 items-center justify-center text-xs text-cyan-200/50">
        Sem dados
      </div>
    );
  }

  const values = entries.map(([, val]) => Number(val));
  const maxVal = Math.max(...values, 1);

  return (
    <div className="flex items-end justify-between gap-2 h-44 px-2 py-4 overflow-x-auto select-none">
      {entries.map(([label, val], idx) => {
        const numVal = Number(val);
        const percent = (numVal / maxVal) * 100;
        const formatVal = numVal > 1000 ? `${(numVal / 1000).toFixed(1)}k` : numVal.toFixed(0);
        const isHighlight = idx === 0;

        return (
          <div key={label} className="flex flex-col items-center flex-1 min-w-[40px] h-full group justify-end">
            <div className="text-[10px] text-cyan-100 font-bold mb-1 opacity-80 group-hover:opacity-100 transition-opacity">
              {formatVal}
            </div>
            <div className="w-full relative rounded-t transition-all duration-500 hover:brightness-110" style={{ height: `${percent}%` }}>
              <div
                className="w-full h-full rounded-t"
                style={{
                  backgroundColor: isHighlight ? "#3bd671" : color,
                  boxShadow: isHighlight ? "0 0 8px rgba(59, 214, 113, 0.4)" : "none",
                }}
              />
            </div>
            <div
              className="text-[10px] text-cyan-200/60 mt-1 max-w-[50px] truncate text-center"
              title={label}
            >
              {label}
            </div>
          </div>
        );
      })}
    </div>
  );
}

export interface DoubleBarChartProps {
  data: Array<{ nome: string; qtd: number; receita: number }>;
}

export function DoubleBarChart({ data }: DoubleBarChartProps) {
  if (data.length === 0) {
    return (
      <div className="flex h-40 items-center justify-center text-xs text-cyan-200/50">
        Sem dados
      </div>
    );
  }

  const maxQtd = Math.max(...data.map((d) => d.qtd), 1);
  const maxRec = Math.max(...data.map((d) => d.receita), 1);

  return (
    <div className="flex flex-col justify-evenly gap-2.5 py-1">
      {data.map((d) => {
        const percQtd = (d.qtd / maxQtd) * 100;
        const percRec = (d.receita / maxRec) * 100;

        return (
          <div key={d.nome} className="flex items-center gap-2">
            <div className="text-xs text-cyan-200/80 font-medium w-24 truncate" title={d.nome}>
              {d.nome}
            </div>
            <div className="flex-1 h-5 bg-white/5 border border-white/10 rounded overflow-hidden relative">
              <div
                className="h-full bg-[#1f756e] absolute left-0 top-0 transition-all duration-500"
                style={{ width: `${percQtd}%` }}
              />
              <div
                className="h-1 bg-[#3bd671] absolute left-0 top-2 transition-all duration-500 rounded-full"
                style={{ width: `${percRec}%` }}
              />
              <div className="absolute right-2 top-0 leading-5 text-[9px] font-bold text-white drop-shadow-[0_1px_2px_rgba(0,0,0,0.8)]">
                {d.qtd} UN | R$ {Number(d.receita).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export interface HorizontalMarginChartProps {
  data: Array<{ nome: string; margem: number }>;
}

export function HorizontalMarginChart({ data }: HorizontalMarginChartProps) {
  if (data.length === 0) {
    return (
      <div className="flex h-40 items-center justify-center text-xs text-cyan-200/50">
        Sem dados
      </div>
    );
  }

  const maxMargem = Math.max(...data.map((d) => d.margem), 100);

  return (
    <div className="flex flex-col justify-evenly gap-2.5 py-1">
      {data.map((d) => {
        const percent = Math.min((d.margem / maxMargem) * 100, 100);

        return (
          <div key={d.nome} className="flex items-center gap-2">
            <div className="text-xs text-cyan-200/80 font-medium w-24 truncate" title={d.nome}>
              {d.nome}
            </div>
            <div className="flex-1 h-4 bg-white/5 border border-white/10 rounded overflow-hidden relative">
              <div
                className="h-full bg-[#3bd671] absolute left-0 top-0 transition-all duration-500"
                style={{ width: `${percent}%` }}
              />
              <div className="absolute right-2 top-0 leading-4 text-[9px] font-bold text-white drop-shadow-[0_1px_2px_rgba(0,0,0,0.8)]">
                {d.margem.toFixed(1)}%
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export interface PieChartProps {
  data: Record<string, string | number>;
}

export function PieChart({ data }: PieChartProps) {
  const entries = Object.entries(data).map(([k, v]) => [k, Number(v)] as [string, number]);
  const total = entries.reduce((acc, [, v]) => acc + v, 0);

  if (total === 0) {
    return (
      <div className="flex h-40 items-center justify-center text-xs text-cyan-200/50">
        Sem dados
      </div>
    );
  }

  const colors: Record<string, string> = {
    DINHEIRO: "#3bd671",
    DÉBITO: "#248A85",
    CRÉDITO: "#1f756e",
    PIX: "#a1c8d1",
  };

  const gradientSlices: string[] = [];
  const labelElements: React.ReactNode[] = [];
  const legendElements: React.ReactNode[] = [];

  let cur = 0;
  entries.forEach(([tipo, val]) => {
    if (val > 0) {
      const perc = (val / total) * 100;
      const color = colors[tipo.toUpperCase()] || "#cccccc";

      gradientSlices.push(`${color} ${cur}% ${cur + perc}%`);

      const midAngle = ((cur + perc / 2) / 100) * 2 * Math.PI;
      const x = 50 + Math.sin(midAngle) * 28;
      const y = 50 - Math.cos(midAngle) * 28;

      if (perc >= 5) {
        labelElements.push(
          <div
            key={tipo}
            className="absolute text-[8px] font-bold text-white pointer-events-none select-none drop-shadow-[0_1px_2px_rgba(0,0,0,0.8)]"
            style={{
              left: `${x}%`,
              top: `${y}%`,
              transform: "translate(-50%, -50%)",
            }}
          >
            {perc.toFixed(1)}%
          </div>
        );
      }

      legendElements.push(
        <div key={tipo} className="flex items-center gap-2 text-xs text-[#E2F1F8]">
          <div className="w-3 h-3 rounded" style={{ backgroundColor: color }} />
          <span>
            {tipo}: R$ {val.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
          </span>
        </div>
      );

      cur += perc;
    }
  });

  const pieBg = `conic-gradient(${gradientSlices.join(", ")})`;

  return (
    <div className="flex flex-col sm:flex-row items-center justify-around gap-6 py-2">
      <div
        className="relative w-32 h-32 rounded-full shadow-lg border border-white/10 flex-shrink-0"
        style={{ background: pieBg }}
      >
        {labelElements}
      </div>
      <div className="flex flex-col gap-1.5 justify-center">
        {legendElements}
      </div>
    </div>
  );
}
