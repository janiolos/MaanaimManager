import { ArrowRight, Coins, CreditCard, Receipt } from "lucide-react";
import { Link } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn, formatBRL, formatDate } from "@/lib/utils";
import {
  FORMA_PAGAMENTO_LABELS,
  type CategoriaFinanceira,
  type Lancamento,
} from "@/routes/finance/types";

export function PaymentMethodsCard({
  hasData,
  porForma,
}: {
  hasData: boolean;
  porForma: Record<string, number>;
}) {
  const totalVolume = Object.values(porForma).reduce((a, b) => a + b, 0);

  return (
    <Card className="lg:col-span-4 shadow-mm hover:shadow-mm-md transition-shadow">
      <CardHeader>
        <CardTitle className="text-lg font-semibold flex items-center gap-2">
          <CreditCard className="text-primary" size={18} />
          <span>Meios de Pagamento</span>
        </CardTitle>
        <CardDescription>Volume total transacionado por canal</CardDescription>
      </CardHeader>
      <CardContent className="pt-4">
        {!hasData ? (
          <div className="h-[240px] flex items-center justify-center border-2 border-dashed border-mm-border rounded-lg text-mm-muted">
            <p className="text-sm">Sem dados de pagamento.</p>
          </div>
        ) : (
          <div className="space-y-4">
            {Object.entries(porForma).map(([forma, valor]) => {
              const pct = totalVolume > 0 ? (valor / totalVolume) * 100 : 0;
              const Icon = forma === "PIX" ? Coins : forma === "CARTAO" ? CreditCard : Receipt;
              return (
                <div key={forma} className="space-y-1.5">
                  <div className="flex items-center justify-between text-sm">
                    <span className="font-medium flex items-center gap-1.5 text-mm-ink">
                      <Icon size={14} className="text-mm-muted" />
                      {FORMA_PAGAMENTO_LABELS[forma] ?? forma}
                    </span>
                    <div className="text-right">
                      <span className="font-semibold text-mm-ink">{formatBRL(valor)}</span>
                      <span className="text-xs text-mm-muted ml-1.5">({pct.toFixed(1)}%)</span>
                    </div>
                  </div>
                  <div className="w-full bg-muted rounded-full h-2">
                    <div
                      className="bg-primary h-2 rounded-full transition-all duration-500"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export function CategoriesAndRecentRow({
  hasData,
  porCategoria,
  filteredLancamentos,
  categorias,
}: {
  hasData: boolean;
  porCategoria: Record<string, number>;
  filteredLancamentos: Lancamento[];
  categorias: CategoriaFinanceira[] | undefined;
}) {
  const totalCatVal = Object.values(porCategoria).reduce((a, b) => a + b, 0);

  return (
    <div className="grid gap-6 md:grid-cols-2">
      <Card className="shadow-mm hover:shadow-mm-md transition-shadow">
        <CardHeader>
          <CardTitle className="text-lg font-semibold flex items-center gap-2">
            <Coins className="text-primary" size={18} />
            <span>Categorias de Destaque</span>
          </CardTitle>
          <CardDescription>Divisão proporcional de lançamentos por categoria</CardDescription>
        </CardHeader>
        <CardContent className="pt-4">
          {!hasData ? (
            <div className="h-[200px] flex items-center justify-center border-2 border-dashed border-mm-border rounded-lg text-mm-muted">
              <p className="text-sm">Nenhuma categoria encontrada.</p>
            </div>
          ) : (
            <div className="space-y-4 max-h-[300px] overflow-y-auto pr-2">
              {Object.entries(porCategoria)
                .sort((a, b) => b[1] - a[1])
                .map(([name, valor]) => {
                  const pct = totalCatVal > 0 ? (valor / totalCatVal) * 100 : 0;
                  return (
                    <div key={name} className="space-y-1">
                      <div className="flex justify-between text-xs font-semibold">
                        <span className="text-mm-ink">{name}</span>
                        <div className="space-x-1 font-mono">
                          <span>{formatBRL(valor)}</span>
                          <span className="text-mm-muted font-normal">({pct.toFixed(1)}%)</span>
                        </div>
                      </div>
                      <div className="w-full bg-muted rounded-full h-1.5">
                        <div
                          className="bg-mm-accent h-1.5 rounded-full transition-all duration-500"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
            </div>
          )}
        </CardContent>
      </Card>

      <Card className="shadow-mm hover:shadow-mm-md transition-shadow">
        <CardHeader className="flex flex-row items-center justify-between pb-2">
          <div>
            <CardTitle className="text-lg font-semibold flex items-center gap-2">
              <Receipt className="text-primary" size={18} />
              <span>Últimos Lançamentos</span>
            </CardTitle>
            <CardDescription>Fluxo mais recente de entradas e saídas</CardDescription>
          </div>
          <Button asChild variant="ghost" size="sm" className="text-xs">
            <Link to="/finance" className="flex items-center gap-1">
              Ver todos <ArrowRight size={13} />
            </Link>
          </Button>
        </CardHeader>
        <CardContent className="pt-2">
          {!hasData ? (
            <div className="h-[200px] flex items-center justify-center border-2 border-dashed border-mm-border rounded-lg text-mm-muted">
              <p className="text-sm">Nenhum lançamento recente.</p>
            </div>
          ) : (
            <div className="divide-y divide-mm-border">
              {filteredLancamentos.slice(0, 5).map((l) => {
                const isReceita = l.tipo === "RECEITA";
                const catObj = categorias?.find((c) => c.id === l.categoria_id);
                const catName = catObj ? catObj.nome : `#${l.categoria_id}`;
                return (
                  <div key={l.id} className="py-3 flex items-center justify-between text-sm transition-colors hover:bg-muted/10">
                    <div className="space-y-0.5">
                      <div className="font-semibold text-mm-ink flex items-center gap-1.5">
                        <span>{l.descricao}</span>
                        <Badge variant={isReceita ? "success" : "destructive"} className="text-[10px] px-1 py-0 font-normal">
                          {catName}
                        </Badge>
                      </div>
                      <div className="text-[11px] text-mm-muted">
                        {formatDate(l.data)} · {FORMA_PAGAMENTO_LABELS[l.forma_pagamento] ?? l.forma_pagamento}
                      </div>
                    </div>
                    <div className={cn("font-mono font-bold text-right", isReceita ? "text-green-600" : "text-rose-600")}>
                      {isReceita ? "+" : "-"} {formatBRL(l.valor)}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
