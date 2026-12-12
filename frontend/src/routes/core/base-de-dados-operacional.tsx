import { useState } from "react";
import { toast } from "sonner";
import { Plus, Trash2, X, ChevronLeft, ChevronRight, Store } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { cn, formatBRL, formatDateTime } from "@/lib/utils";
import {
  useAdminLocaisVenda,
  useCriarLocalVenda,
  useAtualizarLocalVenda,
  useAdminFamilias,
  useCriarFamilia,
  useDeletarFamilia,
  useAuditLogs,
  useOrdensCompra,
} from "@/routes/core/hooks";

interface ApiErrorLike {
  response?: { data?: { detail?: string } };
}

function getErrorDetail(err: unknown, fallback: string): string {
  return (err as ApiErrorLike)?.response?.data?.detail || fallback;
}

export function LocaisVendaCrud() {
  const { data: items, isLoading } = useAdminLocaisVenda();
  const criar = useCriarLocalVenda();
  const atualizar = useAtualizarLocalVenda();

  const [modoAdd, setModoAdd] = useState(false);
  const [novoNome, setNovoNome] = useState("");
  const [localFamilias, setLocalFamilias] = useState<number | null>(null);

  const handleCriar = async () => {
    if (!novoNome.trim()) return toast.error("Nome é obrigatório");
    try {
      await criar.mutateAsync({ nome: novoNome.trim() });
      setModoAdd(false);
      setNovoNome("");
      toast.success("Local criado");
    } catch (err: unknown) {
      toast.error(getErrorDetail(err, "Erro ao criar"));
    }
  };

  const toggleAtivo = async (id: number, ativo: boolean) => {
    try {
      await atualizar.mutateAsync({ id, payload: { ativo } });
      toast.success(ativo ? "Ativado" : "Desativado");
    } catch (err: unknown) {
      toast.error(getErrorDetail(err, "Erro"));
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <Button size="sm" variant={modoAdd ? "outline" : "default"} onClick={() => setModoAdd(!modoAdd)}>
          {modoAdd ? <X className="h-4 w-4 mr-1" /> : <Plus className="h-4 w-4 mr-1" />}
          {modoAdd ? "Cancelar" : "Novo Local"}
        </Button>
      </div>

      {modoAdd && (
        <Card>
          <CardHeader><CardTitle className="text-base">Novo Local de Venda</CardTitle></CardHeader>
          <CardContent className="flex gap-2 max-w-md">
            <Input
              placeholder="Nome do local (ex: Cantina)"
              value={novoNome}
              onChange={(e) => setNovoNome(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleCriar()}
            />
            <Button onClick={handleCriar} disabled={criar.isPending} className="bg-mm-accent text-white">
              <Plus className="h-4 w-4 mr-1" /> Criar
            </Button>
          </CardContent>
        </Card>
      )}

      {isLoading && <p className="text-sm text-mm-muted">Carregando...</p>}

      {localFamilias !== null ? (
        <FamiliasSubTab localId={localFamilias} onVoltar={() => setLocalFamilias(null)} />
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
          {items?.map((item) => (
            <Card key={item.id} className={cn(!item.ativo && "opacity-60")}>
              <CardContent className="py-4">
                <div className="flex items-center gap-2">
                  <Store className="h-4 w-4 text-mm-muted" />
                  <p className="font-medium">{item.nome}</p>
                </div>
                <div className="mt-2 text-xs text-mm-muted space-y-1">
                  <p>Escopo: global/perene</p>
                  <p className="flex items-center gap-2">
                    Status:{" "}
                    <button
                      type="button"
                      onClick={() => toggleAtivo(item.id, !item.ativo)}
                      className={cn(
                        "text-xs px-2 py-0.5 rounded-full border",
                        item.ativo ? "border-emerald-300 text-emerald-600" : "border-destructive/30 text-destructive"
                      )}
                    >
                      {item.ativo ? "Ativo" : "Inativo"}
                    </button>
                  </p>
                </div>
                <div className="mt-3 pt-3 border-t flex gap-2">
                  <Button size="sm" variant="outline" className="text-xs h-7" onClick={() => setLocalFamilias(item.id)}>
                    Famílias
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

function FamiliasSubTab({ localId, onVoltar }: { localId: number; onVoltar: () => void }) {
  const { data: items, isLoading } = useAdminFamilias(localId);
  const criar = useCriarFamilia();
  const deletar = useDeletarFamilia();
  const [novoNome, setNovoNome] = useState("");

  const handleCriar = async () => {
    if (!novoNome.trim()) return toast.error("Nome é obrigatório");
    try {
      await criar.mutateAsync({ localId, nome: novoNome.trim() });
      setNovoNome("");
      toast.success("Família criada");
    } catch (err: unknown) {
      toast.error(getErrorDetail(err, "Erro ao criar"));
    }
  };

  const handleDeletar = async (familiaId: number) => {
    if (!confirm("Excluir esta família?")) return;
    try {
      await deletar.mutateAsync({ localId, familiaId });
      toast.success("Excluída");
    } catch (err: unknown) {
      toast.error(getErrorDetail(err, "Erro ao excluir"));
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <Button size="sm" variant="ghost" onClick={onVoltar}>
          <ChevronLeft className="h-4 w-4 mr-1" /> Voltar
        </Button>
        <h3 className="text-lg font-semibold">Famílias do Local #{localId}</h3>
      </div>

      <div className="flex gap-2 max-w-md">
        <Input
          placeholder="Nome da família"
          value={novoNome}
          onChange={(e) => setNovoNome(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && handleCriar()}
        />
        <Button size="sm" onClick={handleCriar} disabled={criar.isPending} className="bg-mm-accent text-white">
          <Plus className="h-4 w-4 mr-1" /> Adicionar
        </Button>
      </div>

      {isLoading && <p className="text-sm text-mm-muted">Carregando...</p>}

      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-2">
        {items?.map((f: { id: number; nome: string }) => (
          <Card key={f.id}>
            <CardContent className="py-3 flex items-center justify-between">
              <span className="font-medium text-sm">{f.nome}</span>
              <Button
                size="sm"
                variant="ghost"
                className="text-destructive h-7 w-7 p-0"
                onClick={() => handleDeletar(f.id)}
                disabled={deletar.isPending}
              >
                <Trash2 className="h-3.5 w-3.5" />
              </Button>
            </CardContent>
          </Card>
        ))}
        {items?.length === 0 && !isLoading && (
          <p className="text-sm text-mm-muted col-span-full text-center py-8">Nenhuma família cadastrada.</p>
        )}
      </div>
    </div>
  );
}

export function AuditoriaCrud() {
  const [page, setPage] = useState(1);
  const [methodFilter, setMethodFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const pageSize = 50;

  const filters: { page: number; page_size: number; method?: string; status_code?: number } = {
    page,
    page_size: pageSize,
  };
  if (methodFilter) filters.method = methodFilter;
  if (statusFilter) filters.status_code = Number(statusFilter);

  const { data, isLoading } = useAuditLogs(filters);

  return (
    <div className="space-y-4">
      <div className="flex gap-3 items-end">
        <div className="space-y-1">
          <Label className="text-xs">Método</Label>
          <select
            className="flex h-9 w-28 rounded-md border border-input bg-background px-3 py-1 text-sm"
            value={methodFilter}
            onChange={(e) => { setMethodFilter(e.target.value); setPage(1); }}
          >
            <option value="">Todos</option>
            <option value="GET">GET</option>
            <option value="POST">POST</option>
            <option value="PATCH">PATCH</option>
            <option value="DELETE">DELETE</option>
          </select>
        </div>
        <div className="space-y-1">
          <Label className="text-xs">Status</Label>
          <select
            className="flex h-9 w-28 rounded-md border border-input bg-background px-3 py-1 text-sm"
            value={statusFilter}
            onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }}
          >
            <option value="">Todos</option>
            <option value="200">200 OK</option>
            <option value="201">201 Criado</option>
            <option value="204">204 Sucesso</option>
            <option value="400">400 Erro</option>
            <option value="401">401 Não auth</option>
            <option value="403">403 Proibido</option>
            <option value="404">404 Não encontrado</option>
            <option value="422">422 Validação</option>
            <option value="500">500 Erro</option>
          </select>
        </div>
      </div>

      {isLoading && <p className="text-sm text-mm-muted">Carregando...</p>}

      <div className="space-y-1">
        {data?.items.map((log) => (
          <Card key={log.id} className="py-0">
            <CardContent className="py-2">
              <div className="flex items-center gap-3 text-sm">
                <Badge
                  className={cn(
                    "text-[10px] font-mono",
                    log.method === "GET" && "bg-blue-100 text-blue-700",
                    log.method === "POST" && "bg-emerald-100 text-emerald-700",
                    log.method === "PATCH" && "bg-amber-100 text-amber-700",
                    log.method === "DELETE" && "bg-red-100 text-red-700",
                  )}
                >
                  {log.method}
                </Badge>
                <Badge
                  variant={log.status_code >= 400 ? "destructive" : "secondary"}
                  className="text-[10px] font-mono"
                >
                  {log.status_code}
                </Badge>
                <span className="text-xs text-mm-muted font-mono flex-1 truncate max-w-[400px]">
                  {log.path}
                </span>
                <span className="text-xs text-mm-muted whitespace-nowrap">
                  {log.user_name || "—"}
                </span>
                <span className="text-[10px] text-mm-muted whitespace-nowrap">
                  {formatDateTime(log.created_at)}
                </span>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      {data && data.total > pageSize && (
        <div className="flex items-center justify-center gap-4">
          <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
            <ChevronLeft className="h-4 w-4" /> Anterior
          </Button>
          <span className="text-sm text-mm-muted">
            Página {data.page} de {Math.ceil(data.total / pageSize)}
          </span>
          <Button
            size="sm"
            variant="outline"
            disabled={page >= Math.ceil(data.total / pageSize)}
            onClick={() => setPage((p) => p + 1)}
          >
            Próximo <ChevronRight className="h-4 w-4" />
          </Button>
        </div>
      )}
    </div>
  );
}

export function OrdensCompraCrud() {
  const [page, setPage] = useState(1);
  const pageSize = 50;
  const { data, isLoading } = useOrdensCompra(page, pageSize);

  const statusLabel: Record<string, string> = {
    PENDENTE: "Pendente",
    ENVIADA: "Enviada",
    FALHA: "Falha",
  };

  const statusColor: Record<string, string> = {
    PENDENTE: "text-amber-600 bg-amber-50",
    ENVIADA: "text-emerald-600 bg-emerald-50",
    FALHA: "text-destructive bg-destructive/10",
  };

  return (
    <div className="space-y-4">
      {isLoading && <p className="text-sm text-mm-muted">Carregando...</p>}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b text-xs text-mm-muted">
              <th className="text-left py-2 px-2 font-medium">N°</th>
              <th className="text-left py-2 px-2 font-medium">Fornecedor</th>
              <th className="text-left py-2 px-2 font-medium">Cotação</th>
              <th className="text-right py-2 px-2 font-medium">Valor Total</th>
              <th className="text-left py-2 px-2 font-medium">Status</th>
              <th className="text-left py-2 px-2 font-medium">Criado por</th>
              <th className="text-left py-2 px-2 font-medium">Data</th>
            </tr>
          </thead>
          <tbody>
            {data?.items.map((oc) => (
              <tr key={oc.id} className="border-b hover:bg-muted/30">
                <td className="py-2 px-2 font-medium">{oc.numero}</td>
                <td className="py-2 px-2">{oc.fornecedor_nome}</td>
                <td className="py-2 px-2 text-mm-muted">#{oc.cotacao_id}</td>
                <td className="py-2 px-2 text-right font-mono">{formatBRL(oc.valor_total)}</td>
                <td className="py-2 px-2">
                  <span className={cn("text-xs px-2 py-0.5 rounded-full", statusColor[oc.status_envio] || "")}>
                    {statusLabel[oc.status_envio] || oc.status_envio}
                  </span>
                </td>
                <td className="py-2 px-2 text-mm-muted">{oc.criado_por_nome}</td>
                <td className="py-2 px-2 text-mm-muted text-xs">{formatDateTime(oc.criado_em)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {data && data.total > pageSize && (
        <div className="flex items-center justify-center gap-4">
          <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
            <ChevronLeft className="h-4 w-4" /> Anterior
          </Button>
          <span className="text-sm text-mm-muted">
            Página {data.page} de {Math.ceil(data.total / pageSize)}
          </span>
          <Button
            size="sm"
            variant="outline"
            disabled={page >= Math.ceil(data.total / pageSize)}
            onClick={() => setPage((p) => p + 1)}
          >
            Próximo <ChevronRight className="h-4 w-4" />
          </Button>
        </div>
      )}
    </div>
  );
}
