import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn, formatBRL } from "@/lib/utils";
import {
  PAGAMENTO_COLORS,
  PAGAMENTO_LABELS,
  type PagamentoPayload,
  type ProdutoLocal,
} from "@/routes/pos/types";

export interface CartItem {
  produtoLocal: ProdutoLocal;
  quantidade: number;
  descontoPerc: number;
}

export type PagamentoTipo = "DINHEIRO" | "PIX" | "DÉBITO" | "CRÉDITO";

interface PDVCartPanelProps {
  cart: CartItem[];
  pagamentos: PagamentoPayload[];
  pagamentoTipo: PagamentoTipo;
  total: number;
  totalPagamentos: number;
  diferenca: number;
  troco: number;
  caixaAberto: boolean;
  isSubmitting: boolean;
  onUpdateQty: (idx: number, qty: number) => void;
  onUpdateDesconto: (idx: number, desc: number) => void;
  onSelectPagamentoTipo: (tipo: PagamentoTipo) => void;
  onAddPagamento: () => void;
  onUpdatePagamentoValor: (idx: number, valor: string) => void;
  onRemovePagamento: (idx: number) => void;
  onConfirmarVenda: () => void;
}

export function PDVCartPanel({
  cart,
  pagamentos,
  pagamentoTipo,
  total,
  totalPagamentos,
  diferenca,
  troco,
  caixaAberto,
  isSubmitting,
  onUpdateQty,
  onUpdateDesconto,
  onSelectPagamentoTipo,
  onAddPagamento,
  onUpdatePagamentoValor,
  onRemovePagamento,
  onConfirmarVenda,
}: PDVCartPanelProps) {
  return (
    <div className="flex min-w-0 flex-1 flex-col gap-2">
      <div className="min-h-0 flex-1 overflow-auto rounded-md border-2 border-slate-400 bg-white">
        <table className="w-full border-collapse text-xs">
          <thead className="sticky top-0 bg-slate-200">
            <tr>
              <th className="border border-slate-300 px-2 py-2 text-left">Item</th>
              <th className="border border-slate-300 px-2 py-2">Qtd</th>
              <th className="border border-slate-300 px-2 py-2">Unit.</th>
              <th className="border border-slate-300 px-2 py-2">Desc.</th>
              <th className="border border-slate-300 px-2 py-2 text-right">Total</th>
              <th className="border border-slate-300 px-2 py-2" />
            </tr>
          </thead>
          <tbody>
            {cart.length === 0 && (
              <tr>
                <td colSpan={6} className="px-4 py-16 text-center text-sm text-slate-500">
                  Cupom vazio
                </td>
              </tr>
            )}
            {cart.map((item, idx) => {
              const sub = Number(item.produtoLocal.preco_venda) * item.quantidade;
              const desc = sub * (item.descontoPerc / 100);
              return (
                <tr
                  key={item.produtoLocal.id}
                  className={idx === cart.length - 1 ? "bg-[#a8d5ff] font-semibold" : undefined}
                >
                  <td className="border border-slate-200 px-2 py-2">
                    <p className="max-w-64 truncate">{item.produtoLocal.produto_nome}</p>
                    <p className="text-[10px] text-slate-500">{item.produtoLocal.produto_sku}</p>
                  </td>
                  <td className="border border-slate-200 px-2 py-2">
                    <div className="flex items-center justify-center gap-1">
                      <Button size="sm" variant="outline" className="h-6 w-6 p-0" onClick={() => onUpdateQty(idx, item.quantidade - 1)}>-</Button>
                      <span className="w-7 text-center">{item.quantidade}</span>
                      <Button size="sm" variant="outline" className="h-6 w-6 p-0" onClick={() => onUpdateQty(idx, item.quantidade + 1)}>+</Button>
                    </div>
                  </td>
                  <td className="border border-slate-200 px-2 py-2 text-right">{formatBRL(Number(item.produtoLocal.preco_venda))}</td>
                  <td className="border border-slate-200 px-2 py-2">
                    <Input
                      type="number"
                      className="h-7 w-16 px-1 text-xs"
                      value={item.descontoPerc}
                      onChange={(e) => onUpdateDesconto(idx, Number(e.target.value))}
                      min={0}
                      max={100}
                    />
                  </td>
                  <td className="border border-slate-200 px-2 py-2 text-right font-bold">{formatBRL(sub - desc)}</td>
                  <td className="border border-slate-200 px-2 py-2 text-center">
                    <Button size="sm" variant="ghost" className="h-7 px-2 text-destructive" onClick={() => onUpdateQty(idx, 0)}>
                      x
                    </Button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="grid gap-2 rounded-md border border-slate-300 bg-white p-3 md:grid-cols-[1fr_210px]">
        <div className="space-y-2">
          <div className="flex flex-wrap gap-2">
            {(["DINHEIRO", "PIX", "DÉBITO", "CRÉDITO"] as const).map((t) => (
              <Button
                key={t}
                size="sm"
                variant={pagamentoTipo === t ? "default" : "outline"}
                onClick={() => onSelectPagamentoTipo(t)}
                className={cn("h-8 text-xs", pagamentoTipo === t && "bg-[#1c276a] text-white")}
              >
                {PAGAMENTO_LABELS[t]}
              </Button>
            ))}
            <Button size="sm" variant="outline" className="h-8" onClick={onAddPagamento} disabled={diferenca <= 0.01}>
              Adicionar restante
            </Button>
          </div>
          <div className="space-y-1">
            {pagamentos.length === 0 && (
              <p className="text-xs text-slate-500">Nenhum pagamento informado.</p>
            )}
            {pagamentos.map((p, i) => (
              <div key={`${p.tipo}-${i}`} className="flex items-center gap-2">
                <Badge className={cn("min-w-20 justify-center text-xs", PAGAMENTO_COLORS[p.tipo])}>
                  {PAGAMENTO_LABELS[p.tipo]}
                </Badge>
                <Input
                  type="number"
                  className="h-8 max-w-40"
                  value={p.valor}
                  onChange={(e) => onUpdatePagamentoValor(i, e.target.value)}
                  min={0}
                  step={0.01}
                />
                <Button size="sm" variant="ghost" className="h-8 px-2 text-destructive" onClick={() => onRemovePagamento(i)}>
                  x
                </Button>
              </div>
            ))}
          </div>
        </div>

        <div className="space-y-2">
          <div className="flex h-11 items-center justify-between rounded border-2 border-slate-800 bg-white px-3">
            <span className="text-sm font-black uppercase">Total</span>
            <span className="font-mono text-2xl font-black">{formatBRL(total)}</span>
          </div>
          <div className="flex h-10 items-center justify-between rounded border border-slate-400 bg-white px-3">
            <span className="text-xs font-bold uppercase">Pago</span>
            <span className="font-mono text-lg font-bold">{formatBRL(totalPagamentos)}</span>
          </div>
          <div className="flex h-10 items-center justify-between rounded border border-slate-400 bg-white px-3">
            <span className="text-xs font-bold uppercase">{diferenca > 0 ? "Falta" : "Troco"}</span>
            <span className={cn("font-mono text-lg font-bold", diferenca > 0.01 ? "text-destructive" : "text-emerald-700")}>
              {formatBRL(diferenca > 0 ? diferenca : troco)}
            </span>
          </div>
          {!caixaAberto && (
            <p className="text-center text-xs font-semibold text-destructive">Caixa fechado</p>
          )}
          <Button
            className="h-12 w-full bg-mm-accent text-white hover:bg-mm-accent/90"
            disabled={cart.length === 0 || diferenca > 0.01 || isSubmitting || !caixaAberto}
            onClick={onConfirmarVenda}
          >
            {isSubmitting ? "Processando..." : "Finalizar venda"}
          </Button>
        </div>
      </div>
    </div>
  );
}
