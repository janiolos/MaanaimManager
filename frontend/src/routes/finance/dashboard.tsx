import { useQuery } from "@tanstack/react-query";
import {
  TrendingDown,
  TrendingUp,
  Wallet,
  Calendar,
  RotateCcw,
  CheckCircle2,
  AlertCircle,
} from "lucide-react";
import { useState, useMemo } from "react";
import { Link, useLocation } from "react-router-dom";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { formatBRL, cn } from "@/lib/utils";
import type { PaginatedLancamentos } from "@/routes/finance/types";
import { useCategorias } from "@/routes/finance/hooks";
import { CashFlowChartCard } from "@/routes/finance/cash-flow-chart";
import { CategoriesAndRecentRow, PaymentMethodsCard } from "@/routes/finance/dashboard-cards";

export function FinanceDashboardPage() {
  const location = useLocation();
  
  // Date filters
  const [dataInicio, setDataInicio] = useState("");
  const [dataFim, setDataFim] = useState("");

  // Fetch full list of transactions (up to 200 for full client-side stats & charting)
  const { data: lancamentosData } = useQuery<PaginatedLancamentos>({
    queryKey: ["finance", "lancamentos", "dashboard-full"],
    queryFn: async () => {
      const { data } = await api.get<PaginatedLancamentos>("/finance/lancamentos", {
        params: { page_size: 200 },
      });
      return data;
    },
  });

  const { data: categorias } = useCategorias();

  // Filter transactions based on selected date ranges
  const filteredLancamentos = useMemo(() => {
    const allLancamentos = lancamentosData?.items ?? [];
    return allLancamentos.filter((l) => {
      if (dataInicio && l.data < dataInicio) return false;
      if (dataFim && l.data > dataFim) return false;
      return true;
    });
  }, [lancamentosData?.items, dataInicio, dataFim]);

  // Compute metrics dynamically from the filtered transaction list
  const metrics = useMemo(() => {
    let receitas = 0;
    let despesas = 0;
    
    const porForma: Record<string, number> = {};
    const porCat: Record<string, number> = {};

    filteredLancamentos.forEach((l) => {
      const valor = parseFloat(l.valor) || 0;
      if (l.tipo === "RECEITA") {
        receitas += valor;
      } else {
        despesas += valor;
      }

      // Group by payment method
      porForma[l.forma_pagamento] = (porForma[l.forma_pagamento] || 0) + valor;

      // Group by category name (lookup from loaded categories list or ID)
      const catObj = categorias?.find((c) => c.id === l.categoria_id);
      const catName = catObj ? catObj.nome : `#${l.categoria_id}`;
      porCat[catName] = (porCat[catName] || 0) + valor;
    });

    return {
      receitas,
      despesas,
      saldo: receitas - despesas,
      totalLancamentos: filteredLancamentos.length,
      porForma,
      porCategoria: porCat,
    };
  }, [filteredLancamentos, categorias]);

  // Daily aggregate stats & cash flow cumulative balance
  const chartData = useMemo(() => {
    const dailyRevenues: Record<string, number> = {};
    const dailyExpenses: Record<string, number> = {};

    filteredLancamentos.forEach((l) => {
      const v = parseFloat(l.valor) || 0;
      if (l.tipo === "RECEITA") {
        dailyRevenues[l.data] = (dailyRevenues[l.data] || 0) + v;
      } else {
        dailyExpenses[l.data] = (dailyExpenses[l.data] || 0) + v;
      }
    });

    const uniqueDates = Array.from(new Set(filteredLancamentos.map((l) => l.data))).sort();
    
    let runningBalance = 0;
    return uniqueDates.map((date) => {
      const rev = dailyRevenues[date] || 0;
      const exp = dailyExpenses[date] || 0;
      runningBalance += (rev - exp);
      return {
        date,
        label: date.split("-").reverse().slice(0, 2).join("/"), // DD/MM
        balance: runningBalance,
        revenue: rev,
        expense: exp,
      };
    });
  }, [filteredLancamentos]);

  // Clean filters
  const handleResetFilters = () => {
    setDataInicio("");
    setDataFim("");
  };

  const hasData = filteredLancamentos.length > 0;

  return (
    <div className="space-y-6">
      {/* Header and Secondary Navigation */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold font-display">Módulo Financeiro</h1>
          <p className="text-sm text-mm-muted">Visão consolidada e fluxo de caixa</p>
        </div>
        <Button asChild>
          <Link to="/finance/novo">
            <TrendingUp className="mr-2" size={16} /> Novo lançamento
          </Link>
        </Button>
      </div>

      {/* Module Navigation Tabs */}
      <div className="flex border-b border-mm-border mb-4">
        <Link
          to="/finance/dashboard"
          className={cn(
            "px-4 py-2 border-b-2 font-medium text-sm transition-all duration-200",
            location.pathname === "/finance/dashboard"
              ? "border-primary text-primary font-semibold"
              : "border-transparent text-mm-muted hover:text-foreground"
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
                : "border-transparent text-mm-muted hover:text-foreground"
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
                : "border-transparent text-mm-muted hover:text-foreground"
            )}
          >
            Relatórios
          </Link>
      </div>

      {/* Interactive Date Filter Bar */}
      <Card className="border-mm-border shadow-mm hover:shadow-mm-md transition-shadow">
        <CardContent className="pt-6">
          <div className="flex flex-wrap items-end gap-4">
            <div className="space-y-1.5 flex-1 min-w-[200px]">
              <label htmlFor="data_inicio" className="text-xs font-semibold text-mm-muted flex items-center gap-1.5">
                <Calendar size={14} /> Data Início
              </label>
              <Input
                id="data_inicio"
                type="date"
                value={dataInicio}
                onChange={(e) => setDataInicio(e.target.value)}
                className="w-full"
              />
            </div>
            <div className="space-y-1.5 flex-1 min-w-[200px]">
              <label htmlFor="data_fim" className="text-xs font-semibold text-mm-muted flex items-center gap-1.5">
                <Calendar size={14} /> Data Fim
              </label>
              <Input
                id="data_fim"
                type="date"
                value={dataFim}
                onChange={(e) => setDataFim(e.target.value)}
                className="w-full"
              />
            </div>
            <div className="flex gap-2">
              <Button
                variant="outline"
                onClick={handleResetFilters}
                disabled={!dataInicio && !dataFim}
                className="flex items-center gap-1.5"
              >
                <RotateCcw size={15} /> Limpar
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Main KPI metrics */}
      <div className="grid gap-4 md:grid-cols-3">
        {/* Receitas */}
        <Card className="border-l-4 border-l-green-500 shadow-mm hover:shadow-mm-lg transition-all duration-300">
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-semibold uppercase tracking-wider text-mm-muted">Receitas</CardTitle>
            <div className="p-2 bg-green-500/10 rounded-full">
              <TrendingUp className="size-5 text-green-600" />
            </div>
          </CardHeader>
          <CardContent>
            <div className="text-3xl font-extrabold text-green-600 tracking-tight">
              {formatBRL(metrics.receitas)}
            </div>
            <p className="text-xs text-mm-muted mt-1.5">
              Acumulado no período selecionado
            </p>
          </CardContent>
        </Card>

        {/* Despesas */}
        <Card className="border-l-4 border-l-rose-500 shadow-mm hover:shadow-mm-lg transition-all duration-300">
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-semibold uppercase tracking-wider text-mm-muted">Despesas</CardTitle>
            <div className="p-2 bg-rose-500/10 rounded-full">
              <TrendingDown className="size-5 text-rose-600" />
            </div>
          </CardHeader>
          <CardContent>
            <div className="text-3xl font-extrabold text-rose-600 tracking-tight">
              {formatBRL(metrics.despesas)}
            </div>
            <p className="text-xs text-mm-muted mt-1.5">
              Total gasto no período selecionado
            </p>
          </CardContent>
        </Card>

        {/* Saldo */}
        <Card className={cn(
          "border-l-4 shadow-mm hover:shadow-mm-lg transition-all duration-300",
          metrics.saldo >= 0 ? "border-l-primary text-primary" : "border-l-destructive"
        )}>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-semibold uppercase tracking-wider text-mm-muted">Saldo Líquido</CardTitle>
            <div className={cn(
              "p-2 rounded-full",
              metrics.saldo >= 0 ? "bg-primary/10 text-primary" : "bg-destructive/10 text-destructive"
            )}>
              <Wallet className="size-5" />
            </div>
          </CardHeader>
          <CardContent>
            <div className={cn(
              "text-3xl font-extrabold tracking-tight",
              metrics.saldo >= 0 ? "text-primary" : "text-destructive"
            )}>
              {formatBRL(metrics.saldo)}
            </div>
            <div className="text-xs mt-1.5 flex items-center gap-1.5 text-mm-muted">
              {metrics.saldo >= 0 ? (
                <>
                  <CheckCircle2 size={13} className="text-green-600" />
                  <span>Operação com saldo positivo</span>
                </>
              ) : (
                <>
                  <AlertCircle size={13} className="text-destructive" />
                  <span>Saldo total deficitário</span>
                </>
              )}
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <CashFlowChartCard hasData={hasData} chartData={chartData} />

        <PaymentMethodsCard hasData={hasData} porForma={metrics.porForma} />
      </div>

      <CategoriesAndRecentRow
        hasData={hasData}
        porCategoria={metrics.porCategoria}
        filteredLancamentos={filteredLancamentos}
        categorias={categorias}
      />
    </div>
  );
}