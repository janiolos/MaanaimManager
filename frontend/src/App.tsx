import { lazy, Suspense, useEffect, useState, type ComponentType } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Toaster } from "sonner";
import { useQueryClient } from "@tanstack/react-query";

import { AppShell } from "@/components/app-shell";
import { ErrorBoundary } from "@/components/error-boundary";
import { refreshAccessToken } from "@/lib/api";
import { useAuthStore } from "@/stores/auth-store";
import { useEventoStore } from "@/stores/evento-store";

function lazyNamed<T extends Record<string, ComponentType<object>>, K extends keyof T>(
  loader: () => Promise<T>,
  exportName: K,
) {
  return lazy(async () => {
    const mod = await loader();
    return { default: mod[exportName] };
  });
}

const HomePage = lazyNamed(() => import("@/routes/home"), "HomePage");
const LoginPage = lazyNamed(() => import("@/routes/login"), "LoginPage");
const SelecionarEventoPage = lazyNamed(() => import("@/routes/selecionar-evento"), "SelecionarEventoPage");
const EventosListPage = lazyNamed(() => import("@/routes/core/eventos-list"), "EventosListPage");
const EventoFormPage = lazyNamed(() => import("@/routes/core/evento-form"), "EventoFormPage");
const ConfiguracoesPage = lazyNamed(() => import("@/routes/core/configuracoes"), "ConfiguracoesPage");
const AdminPage = lazyNamed(() => import("@/routes/core/admin"), "AdminPage");
const VoluntariosPage = lazyNamed(() => import("@/routes/voluntarios"), "VoluntariosPage");

const FinanceDashboardPage = lazyNamed(() => import("@/routes/finance/dashboard"), "FinanceDashboardPage");
const FinanceFormPage = lazyNamed(() => import("@/routes/finance/form"), "FinanceFormPage");
const FinanceListPage = lazyNamed(() => import("@/routes/finance/list"), "FinanceListPage");
const ReportsIndexPage = lazyNamed(() => import("@/routes/finance/reports-index"), "ReportsIndexPage");
const DREPage = lazyNamed(() => import("@/routes/finance/dre"), "DREPage");
const FluxoCaixaPage = lazyNamed(() => import("@/routes/finance/fluxo-caixa"), "FluxoCaixaPage");
const ConciliacaoPage = lazyNamed(() => import("@/routes/finance/conciliacao"), "ConciliacaoPage");
const OficialPage = lazyNamed(() => import("@/routes/finance/oficial"), "OficialPage");
const AnnualReportPage = lazyNamed(() => import("@/routes/finance/anual"), "AnnualReportPage");

const InventoryDashboardPage = lazyNamed(() => import("@/routes/inventory/dashboard"), "InventoryDashboardPage");
const ProdutosListPage = lazyNamed(() => import("@/routes/inventory/produtos-list"), "ProdutosListPage");
const ProdutoFormPage = lazyNamed(() => import("@/routes/inventory/produto-form"), "ProdutoFormPage");
const EntradaFormPage = lazyNamed(() => import("@/routes/inventory/entrada-form"), "EntradaFormPage");
const FornecedoresListPage = lazyNamed(() => import("@/routes/inventory/fornecedores-list"), "FornecedoresListPage");
const RequisicoesListPage = lazyNamed(() => import("@/routes/inventory/requisicoes-list"), "RequisicoesListPage");
const RequisicaoFormPage = lazyNamed(() => import("@/routes/inventory/requisicao-form"), "RequisicaoFormPage");
const CotacoesListPage = lazyNamed(() => import("@/routes/inventory/cotacoes-list"), "CotacoesListPage");
const CotacaoFormPage = lazyNamed(() => import("@/routes/inventory/cotacao-form"), "CotacaoFormPage");

const LodgingDashboardPage = lazyNamed(() => import("@/routes/lodging/dashboard"), "LodgingDashboardPage");
const ChalesListPage = lazyNamed(() => import("@/routes/lodging/chales-list"), "ChalesListPage");
const ChaleFormPage = lazyNamed(() => import("@/routes/lodging/chale-form"), "ChaleFormPage");
const ReservasListPage = lazyNamed(() => import("@/routes/lodging/reservas-list"), "ReservasListPage");
const ReservaFormPage = lazyNamed(() => import("@/routes/lodging/reserva-form"), "ReservaFormPage");
const AcoesListPage = lazyNamed(() => import("@/routes/lodging/acoes-list"), "AcoesListPage");
const AcaoFormPage = lazyNamed(() => import("@/routes/lodging/acao-form"), "AcaoFormPage");
const MapaPage = lazyNamed(() => import("@/routes/lodging/mapa"), "MapaPage");

const PDVPage = lazyNamed(() => import("@/routes/pos/pdv"), "PDVPage");
const PDVDashboardPage = lazyNamed(() => import("@/routes/pos/dashboard"), "PDVDashboardPage");
const VendasListPage = lazyNamed(() => import("@/routes/pos/vendas"), "VendasListPage");
const LocaisListPage = lazyNamed(() => import("@/routes/pos/locais-list"), "LocaisListPage");
const FamiliasListPage = lazyNamed(() => import("@/routes/pos/familias-list"), "FamiliasListPage");
const ProdutosLocalListPage = lazyNamed(() => import("@/routes/pos/produtos-local-list"), "ProdutosLocalListPage");
const PosEntradaFormPage = lazyNamed(() => import("@/routes/pos/entrada-form"), "EntradaFormPage");

function RouteLoader() {
  return (
    <div className="flex min-h-[240px] items-center justify-center text-sm text-mm-muted">
      Carregando...
    </div>
  );
}

interface ProtectedProps {
  children: React.ReactNode;
  requireEvento?: boolean;
}

function Protected({ children, requireEvento }: ProtectedProps) {
  const { user } = useAuthStore();
  const { eventoId } = useEventoStore();
  const location = useLocation();

  if (!user) return <Navigate to="/login" state={{ from: location.pathname }} replace />;

  if (requireEvento && eventoId === null && location.pathname !== "/selecionar-evento") {
    return <Navigate to="/selecionar-evento" replace />;
  }

  return (
    <AppShell>
      <Suspense fallback={<RouteLoader />}>{children}</Suspense>
    </AppShell>
  );
}

function App() {
  const queryClient = useQueryClient();
  const { eventoId } = useEventoStore();
  const { user, accessToken } = useAuthStore();
  const [bootstrapping, setBootstrapping] = useState<boolean>(() => Boolean(user && !accessToken));

  useEffect(() => {
    if (eventoId !== null) {
      queryClient.invalidateQueries();
    }
  }, [eventoId, queryClient]);

  useEffect(() => {
    if (!user || accessToken) {
      setBootstrapping(false);
      return;
    }
    let active = true;
    setBootstrapping(true);
    refreshAccessToken()
      .catch(() => {
        if (active) useAuthStore.getState().logout();
      })
      .finally(() => {
        if (active) setBootstrapping(false);
      });
    return () => {
      active = false;
    };
  }, [user, accessToken]);

  if (bootstrapping) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-mm-bg text-sm text-mm-muted">
        Restaurando sessão...
      </div>
    );
  }

  return (
    <ErrorBoundary>
      <Suspense fallback={<RouteLoader />}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />

          <Route path="/" element={<Protected requireEvento><HomePage /></Protected>} />
          <Route path="/selecionar-evento" element={<Protected><SelecionarEventoPage /></Protected>} />

          <Route path="/core/eventos" element={<Protected requireEvento><EventosListPage /></Protected>} />
          <Route path="/core/eventos/novo" element={<Protected requireEvento><EventoFormPage /></Protected>} />
          <Route path="/core/eventos/:id/editar" element={<Protected requireEvento><EventoFormPage /></Protected>} />

          <Route path="/finance" element={<Protected requireEvento><FinanceListPage /></Protected>} />
          <Route path="/finance/dashboard" element={<Protected requireEvento><FinanceDashboardPage /></Protected>} />
          <Route path="/finance/novo" element={<Protected requireEvento><FinanceFormPage /></Protected>} />
          <Route path="/finance/:id/editar" element={<Protected requireEvento><FinanceFormPage /></Protected>} />
          <Route path="/finance/relatorios" element={<Protected requireEvento><ReportsIndexPage /></Protected>} />
          <Route path="/finance/relatorios/dre" element={<Protected requireEvento><DREPage /></Protected>} />
          <Route path="/finance/relatorios/fluxo-caixa" element={<Protected requireEvento><FluxoCaixaPage /></Protected>} />
          <Route path="/finance/relatorios/conciliacao" element={<Protected requireEvento><ConciliacaoPage /></Protected>} />
          <Route path="/finance/relatorios/oficial" element={<Protected requireEvento><OficialPage /></Protected>} />
          <Route path="/finance/relatorios/anual" element={<Protected><AnnualReportPage /></Protected>} />

          <Route path="/inventory" element={<Protected requireEvento><InventoryDashboardPage /></Protected>} />
          <Route path="/inventory/produtos" element={<Protected requireEvento><ProdutosListPage /></Protected>} />
          <Route path="/inventory/produtos/novo" element={<Protected requireEvento><ProdutoFormPage /></Protected>} />
          <Route path="/inventory/produtos/:id/editar" element={<Protected requireEvento><ProdutoFormPage /></Protected>} />
          <Route path="/inventory/entradas/novo" element={<Protected requireEvento><EntradaFormPage /></Protected>} />
          <Route path="/inventory/fornecedores" element={<Protected requireEvento><FornecedoresListPage /></Protected>} />
          <Route path="/inventory/requisicoes" element={<Protected requireEvento><RequisicoesListPage /></Protected>} />
          <Route path="/inventory/requisicoes/novo" element={<Protected requireEvento><RequisicaoFormPage /></Protected>} />
          <Route path="/inventory/requisicoes/:id/editar" element={<Protected requireEvento><RequisicaoFormPage /></Protected>} />
          <Route path="/inventory/cotacoes" element={<Protected requireEvento><CotacoesListPage /></Protected>} />
          <Route path="/inventory/cotacoes/novo" element={<Protected requireEvento><CotacaoFormPage /></Protected>} />
          <Route path="/inventory/cotacoes/:id/editar" element={<Protected requireEvento><CotacaoFormPage /></Protected>} />

          <Route path="/lodging" element={<Protected requireEvento><LodgingDashboardPage /></Protected>} />
          <Route path="/lodging/chales" element={<Protected requireEvento><ChalesListPage /></Protected>} />
          <Route path="/lodging/chales/novo" element={<Protected requireEvento><ChaleFormPage /></Protected>} />
          <Route path="/lodging/chales/:id/editar" element={<Protected requireEvento><ChaleFormPage /></Protected>} />
          <Route path="/lodging/reservas" element={<Protected requireEvento><ReservasListPage /></Protected>} />
          <Route path="/lodging/reservas/novo" element={<Protected requireEvento><ReservaFormPage /></Protected>} />
          <Route path="/lodging/reservas/:id/editar" element={<Protected requireEvento><ReservaFormPage /></Protected>} />
          <Route path="/lodging/acoes" element={<Protected requireEvento><AcoesListPage /></Protected>} />
          <Route path="/lodging/acoes/novo" element={<Protected requireEvento><AcaoFormPage /></Protected>} />
          <Route path="/lodging/acoes/:id/editar" element={<Protected requireEvento><AcaoFormPage /></Protected>} />
          <Route path="/lodging/mapa" element={<Protected requireEvento><MapaPage /></Protected>} />

          <Route path="/pos" element={<Protected requireEvento><PDVPage /></Protected>} />
          <Route path="/pos/dashboard" element={<Protected requireEvento><PDVDashboardPage /></Protected>} />
          <Route path="/pos/vendas" element={<Protected requireEvento><VendasListPage /></Protected>} />
          <Route path="/pos/locais" element={<Protected requireEvento><LocaisListPage /></Protected>} />
          <Route path="/pos/locais/:id/familias" element={<Protected requireEvento><FamiliasListPage /></Protected>} />
          <Route path="/pos/locais/:id/produtos" element={<Protected requireEvento><ProdutosLocalListPage /></Protected>} />
          <Route path="/pos/entradas/novo" element={<Protected requireEvento><PosEntradaFormPage /></Protected>} />

          <Route path="/configuracoes" element={<Protected requireEvento><ConfiguracoesPage /></Protected>} />
          <Route path="/admin" element={<Protected requireEvento><AdminPage /></Protected>} />
          <Route path="/voluntarios" element={<Protected requireEvento><VoluntariosPage /></Protected>} />

          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>

      <Toaster richColors position="top-right" />
    </ErrorBoundary>
  );
}

export default App;
