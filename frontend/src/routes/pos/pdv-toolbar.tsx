import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { openAuthenticatedFile } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { LocalVenda } from "@/routes/pos/types";

interface ApiErrorLike {
  response?: { data?: { detail?: string } };
}

interface PDVToolbarProps {
  locais: LocalVenda[] | undefined;
  localSelecionado: number | null;
  localAtual: LocalVenda | undefined;
  eventoId: number | null;
  cartCount: number;
  offlineCount: number;
  syncing: boolean;
  caixaBusy: boolean;
  hasResumoCaixa: boolean;
  onSelectLocal: (localId: number | null) => void;
  onAbrirCaixa: (localId: number) => Promise<unknown>;
  onFecharCaixa: (localId: number) => Promise<unknown>;
  onImprimirFechamento: () => void;
  onSincronizarOffline: () => void;
}

export function PDVToolbar({
  locais,
  localSelecionado,
  localAtual,
  eventoId,
  cartCount,
  offlineCount,
  syncing,
  caixaBusy,
  hasResumoCaixa,
  onSelectLocal,
  onAbrirCaixa,
  onFecharCaixa,
  onImprimirFechamento,
  onSincronizarOffline,
}: PDVToolbarProps) {
  const handleToggleCaixa = async () => {
    if (!localAtual) return;
    try {
      if (localAtual.caixa_aberto) {
        const turnoId = localAtual.caixa_atual_turno_id;
        await onFecharCaixa(localAtual.id);
        if (turnoId) {
          toast.success("Caixa fechado com sucesso!", {
            action: {
              label: "Ver PDF",
              onClick: () =>
                openAuthenticatedFile(`/pos/turnos/${turnoId}/relatorio-pdf`).catch(() =>
                  toast.error("Falha ao abrir PDF de fechamento")
                ),
            },
          });
        } else {
          toast.success("Caixa fechado com sucesso!");
        }
      } else {
        if (!eventoId) {
          toast.error("É obrigatório selecionar um evento ativo para abrir o caixa!");
          return;
        }
        await onAbrirCaixa(localAtual.id);
        toast.success("Caixa aberto");
      }
    } catch (err: unknown) {
      toast.error((err as ApiErrorLike)?.response?.data?.detail || "Erro ao atualizar caixa");
    }
  };

  return (
    <div className="mt-2 flex flex-wrap items-center gap-3 text-xs font-bold">
      <label className="flex items-center gap-2">
        Local
        <select
          className="h-8 rounded border border-slate-400 bg-white px-2 text-xs"
          value={localSelecionado ?? ""}
          onChange={(e) => onSelectLocal(Number(e.target.value) || null)}
        >
          <option value="">Selecione...</option>
          {locais?.filter((l) => l.modulo_pdv && l.ativo).map((l) => (
            <option key={l.id} value={l.id}>{l.nome}</option>
          ))}
        </select>
      </label>

      {localAtual?.caixa_aberto ? (
        <Badge className="border-emerald-200 bg-emerald-500/20 text-emerald-700">Caixa aberto</Badge>
      ) : (
        <Badge variant="destructive">Caixa fechado</Badge>
      )}

      {localAtual && (
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant={localAtual.caixa_aberto ? "outline" : "default"}
            className={cn("h-8 text-xs", !localAtual.caixa_aberto && "bg-mm-accent text-white")}
            onClick={handleToggleCaixa}
            disabled={caixaBusy}
          >
            {localAtual.caixa_aberto ? "Fechar caixa" : "Abrir caixa"}
          </Button>

          {localAtual.caixa_aberto && (
            <Button
              size="sm"
              variant="outline"
              className="h-8 text-xs border-slate-400 text-slate-800 bg-white hover:bg-slate-100"
              onClick={onImprimirFechamento}
              disabled={!hasResumoCaixa}
            >
              Relatório Turno
            </Button>
          )}
        </div>
      )}

      {offlineCount > 0 && (
        <Button
          size="sm"
          variant="destructive"
          className="h-8 text-xs bg-amber-600 hover:bg-amber-700 text-white animate-pulse"
          onClick={onSincronizarOffline}
          disabled={syncing}
        >
          {syncing ? "Sincronizando..." : `Sincronizar (${offlineCount}) Vendas Offline`}
        </Button>
      )}

      <span className="ml-auto text-slate-600">{cartCount} item(ns) no cupom</span>
    </div>
  );
}
