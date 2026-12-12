import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  useLocais,
  useProdutosLocal,
  useCriarVenda,
  useFamilias,
  useAbrirCaixa,
  useFecharCaixa,
  usePosLocalAtual,
  useCaixaAtual,
} from "@/routes/pos/hooks";
import type { PagamentoPayload, ProdutoLocal, VendaOut, VendaPayload } from "@/routes/pos/types";
import { cn, formatBRL } from "@/lib/utils";
import { api } from "@/lib/api";
import { POSNav } from "./pos-nav";
import { PDVCartPanel, type CartItem, type PagamentoTipo } from "./pdv-cart-panel";
import { imprimirExtratoVenda, imprimirRelatorioTurno } from "./pdv-print";
import { PDVToolbar } from "./pdv-toolbar";
import { useEventoStore } from "@/stores/evento-store";

export function PDVPage() {
  const { data: locais } = useLocais();
  const { localId: localSelecionado, setLocalId: setLocalSelecionado } = usePosLocalAtual();
  const { data: produtos } = useProdutosLocal(localSelecionado ?? 0);
  const { data: familias } = useFamilias(localSelecionado ?? 0);
  const criarVenda = useCriarVenda();
  const abrirCaixa = useAbrirCaixa();
  const fecharCaixa = useFecharCaixa();
  const barcodeRef = useRef<HTMLInputElement>(null);
  const eventoId = useEventoStore((s) => s.eventoId);

  const localAtual = useMemo(
    () => locais?.find((l) => l.id === localSelecionado),
    [locais, localSelecionado]
  );

  const { data: resumoCaixa } = useCaixaAtual(localSelecionado ?? 0);

  const [offlineVendas, setOfflineVendas] = useState<VendaPayload[]>(() => {
    try {
      const stored = localStorage.getItem("maanaim-offline-vendas");
      return stored ? JSON.parse(stored) : [];
    } catch {
      return [];
    }
  });
  const [syncing, setSyncing] = useState(false);

  useEffect(() => {
    localStorage.setItem("maanaim-offline-vendas", JSON.stringify(offlineVendas));
  }, [offlineVendas]);

  const [cart, setCart] = useState<CartItem[]>([]);
  const [searchTerm, setSearchTerm] = useState("");
  const [barcodeTerm, setBarcodeTerm] = useState("");
  const [familiaFiltro, setFamiliaFiltro] = useState<string>("");
  const [pagamentos, setPagamentos] = useState<PagamentoPayload[]>([]);
  const [pagamentoTipo, setPagamentoTipo] = useState<PagamentoTipo>("DINHEIRO");
  const [clock, setClock] = useState(() => new Date());

  const total = useMemo(() => {
    return cart.reduce((acc, item) => {
      const preco = Number(item.produtoLocal.preco_venda) * item.quantidade;
      const desc = preco * (item.descontoPerc / 100);
      return acc + (preco - desc);
    }, 0);
  }, [cart]);

  const totalPagamentos = useMemo(
    () => pagamentos.reduce((acc, p) => acc + Number(p.valor), 0),
    [pagamentos]
  );

  const diferenca = total - totalPagamentos;
  const troco = Math.max(0, totalPagamentos - total);
  const itemAtivo = cart.at(-1);

  const produtosFiltrados = useMemo(() => {
    if (!produtos) return [];
    return produtos.filter(
      (p) =>
        p.ativo &&
        (p.produto_nome.toLowerCase().includes(searchTerm.toLowerCase()) ||
          p.produto_sku.toLowerCase().includes(searchTerm.toLowerCase())) &&
        (familiaFiltro === "" || p.familia_nome === familiaFiltro)
    );
  }, [produtos, searchTerm, familiaFiltro]);

  const addToCart = useCallback(
    (pl: ProdutoLocal) => {
      setCart((prev) => {
        const idx = prev.findIndex((c) => c.produtoLocal.id === pl.id);
        if (idx >= 0) {
          const next = [...prev];
          next[idx] = { ...next[idx], quantidade: next[idx].quantidade + 1 };
          return next;
        }
        return [...prev, { produtoLocal: pl, quantidade: 1, descontoPerc: 0 }];
      });
    },
    []
  );

  const buscarPorBarcode = useCallback(
    (codigo: string) => {
      if (!produtos || !codigo.trim()) return;
      const encontrado = produtos.find(
        (p) =>
          p.ativo &&
          (p.produto_sku.toLowerCase() === codigo.toLowerCase() ||
            String(p.produto_id) === codigo)
      );
      if (encontrado) {
        addToCart(encontrado);
        setBarcodeTerm("");
        barcodeRef.current?.focus();
      } else {
        toast.error("Produto não encontrado");
      }
    },
    [produtos, addToCart]
  );

  const updateQty = useCallback((idx: number, qty: number) => {
    setCart((prev) => {
      if (qty <= 0) return prev.filter((_, i) => i !== idx);
      const next = [...prev];
      next[idx] = { ...next[idx], quantidade: qty };
      return next;
    });
  }, []);

  const updateDesconto = useCallback((idx: number, desc: number) => {
    setCart((prev) => {
      const next = [...prev];
      next[idx] = { ...next[idx], descontoPerc: desc };
      return next;
    });
  }, []);

  const addPagamento = useCallback(() => {
    if (diferenca <= 0) return;
    setPagamentos((prev) => [
      ...prev,
      { tipo: pagamentoTipo, valor: diferenca.toFixed(2) },
    ]);
  }, [diferenca, pagamentoTipo]);

  const limparVenda = useCallback(() => {
    setCart([]);
    setPagamentos([]);
    setSearchTerm("");
    setBarcodeTerm("");
    barcodeRef.current?.focus();
  }, []);

  const removePagamento = useCallback((idx: number) => {
    setPagamentos((prev) => prev.filter((_, i) => i !== idx));
  }, []);

  const updatePagamentoValor = useCallback((idx: number, valor: string) => {
    setPagamentos((prev) => {
      const next = [...prev];
      next[idx] = { ...next[idx], valor };
      return next;
    });
  }, []);

  const imprimirExtrato = useCallback(
    (venda: VendaOut) => {
      const localNome = locais?.find((l) => l.id === localSelecionado)?.nome ?? "PDV";
      imprimirExtratoVenda(venda, localNome);
    },
    [locais, localSelecionado]
  );

  const sincronizarOffline = useCallback(async () => {
    if (offlineVendas.length === 0 || syncing) return;
    setSyncing(true);
    let sucessos = 0;
    const falhas: VendaPayload[] = [];

    for (const venda of offlineVendas) {
      try {
        await api.post("/pos/vendas", venda);
        sucessos++;
      } catch {
        falhas.push(venda);
      }
    }

    setOfflineVendas(falhas);
    setSyncing(false);

    if (sucessos > 0) {
      toast.success(`${sucessos} venda(s) offline sincronizada(s) com sucesso!`);
    }
    if (falhas.length > 0) {
      toast.error(`Falha ao sincronizar ${falhas.length} venda(s). Verifique sua conexão.`);
    }
  }, [offlineVendas, syncing]);

  const imprimirFechamento = useCallback(() => {
    if (!resumoCaixa) return;
    const localNome = locais?.find((l) => l.id === localSelecionado)?.nome ?? "PDV";
    imprimirRelatorioTurno(resumoCaixa, localNome);
  }, [resumoCaixa, locais, localSelecionado]);

  const confirmarVenda = useCallback(async () => {
    if (cart.length === 0) return toast.error("Carrinho vazio");
    if (diferenca > 0.01) return toast.error("Pagamentos não conferem com o total");

    let restante = total;
    const pagamentosEfetivos = pagamentos
      .map((p) => {
        const valorInformado = Number(p.valor);
        const valorEfetivo = Math.min(valorInformado, Math.max(restante, 0));
        restante -= valorEfetivo;
        return { tipo: p.tipo, valor: valorEfetivo.toFixed(2) };
      })
      .filter((p) => Number(p.valor) > 0);

    const payload: import("@/routes/pos/types").VendaPayload = {
      local_id: localSelecionado,
      id_referencia: crypto.randomUUID(),
      itens: cart.map((c) => ({
        produto_local_id: c.produtoLocal.id,
        nome_produto: c.produtoLocal.produto_nome,
        codigo_produto: c.produtoLocal.produto_sku,
        familia_produto: c.produtoLocal.familia_nome,
        quantidade: c.quantidade,
        preco_unitario: c.produtoLocal.preco_venda,
        desconto_perc: String(c.descontoPerc),
      })),
      pagamentos: pagamentosEfetivos,
    };

    try {
      const venda = await criarVenda.mutateAsync(payload);
      toast.success(`Venda #${payload.id_referencia.slice(0, 8)} confirmada!`);
      imprimirExtrato(venda);
      setCart([]);
      setPagamentos([]);
    } catch (err: any) {
      const isNetworkError = !err.response || err.code === "ERR_NETWORK" || !navigator.onLine;
      if (isNetworkError) {
        setOfflineVendas((prev) => [...prev, payload]);
        toast.warning(`Sem conexão com o servidor. Venda #${payload.id_referencia.slice(0, 8)} salva offline.`);
        setCart([]);
        setPagamentos([]);
      } else {
        toast.error(err?.response?.data?.detail || "Erro ao registrar venda");
      }
    }
  }, [cart, pagamentos, diferenca, total, localSelecionado, criarVenda, imprimirExtrato]);

  useEffect(() => {
    if (localSelecionado) {
      barcodeRef.current?.focus();
    }
  }, [localSelecionado]);

  useEffect(() => {
    const timer = window.setInterval(() => setClock(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  return (
    <div className="space-y-4">
      <POSNav />
      <div className="min-h-[calc(100vh-13rem)] overflow-hidden rounded-md border border-slate-300 bg-[#e8ebef] p-2 text-slate-950 shadow-mm">
        <div className="flex items-stretch justify-between gap-3">
          <div className="flex min-h-12 flex-1 items-center justify-center rounded-br-2xl border-b-2 border-r-2 border-white bg-[#1c276a] px-4">
            <h1 className="text-center text-lg font-black uppercase text-[#d62828] [text-shadow:1px_1px_2px_#000]">
              PDV Maanaim
            </h1>
          </div>
          <div className="flex min-w-44 items-center justify-center rounded-bl-2xl border-b-2 border-l-2 border-white bg-[#1c276a] px-5">
            <span className="font-mono text-xl font-black text-[#ffcc00]">
              {clock.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}
            </span>
          </div>
        </div>

        <PDVToolbar
          locais={locais}
          localSelecionado={localSelecionado}
          localAtual={localAtual}
          eventoId={eventoId}
          cartCount={cart.length}
          offlineCount={offlineVendas.length}
          syncing={syncing}
          caixaBusy={abrirCaixa.isPending || fecharCaixa.isPending}
          hasResumoCaixa={Boolean(resumoCaixa)}
          onSelectLocal={(id) => {
            setLocalSelecionado(id);
            limparVenda();
          }}
          onAbrirCaixa={(id) => abrirCaixa.mutateAsync(id)}
          onFecharCaixa={(id) => fecharCaixa.mutateAsync(id)}
          onImprimirFechamento={imprimirFechamento}
          onSincronizarOffline={sincronizarOffline}
        />

        <div className="mt-2 flex min-h-[520px] flex-col gap-3 lg:flex-row">
          <div className="flex min-w-0 flex-1 flex-col gap-2">
            <div className="flex min-h-20 overflow-hidden rounded-md border-2 border-white bg-[#1c276a] text-white">
              <div className="flex w-24 items-center justify-center border-r-2 border-white text-3xl font-black">
                {itemAtivo?.quantidade ?? 0}
              </div>
              <div className="flex flex-1 items-center px-4 text-2xl font-black uppercase">
                {itemAtivo?.produtoLocal.produto_nome ?? "Aguardando produto"}
              </div>
            </div>

            <div className="grid gap-3 rounded-md border border-slate-300 bg-white p-3 md:grid-cols-[1fr_1fr_180px]">
              <div className="space-y-1">
                <Label className="text-xs font-bold uppercase text-slate-700">Codigo / SKU / ID</Label>
                <Input
                  ref={barcodeRef}
                  className="h-11 border-2 border-slate-400 text-base font-semibold"
                  placeholder="Leia o codigo ou digite o ID"
                  value={barcodeTerm}
                  onChange={(e) => setBarcodeTerm(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      buscarPorBarcode(barcodeTerm);
                    }
                  }}
                  disabled={!localSelecionado}
                />
              </div>
              <div className="space-y-1">
                <Label className="text-xs font-bold uppercase text-slate-700">Buscar produto</Label>
                <Input
                  className="h-11 border-2 border-slate-400 text-base"
                  placeholder="Nome ou SKU"
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  disabled={!localSelecionado}
                />
              </div>
              <div className="space-y-1">
                <Label className="text-xs font-bold uppercase text-slate-700">Familia</Label>
                <select
                  className="h-11 w-full rounded-md border-2 border-slate-400 bg-white px-3 text-sm"
                  value={familiaFiltro}
                  onChange={(e) => setFamiliaFiltro(e.target.value)}
                  disabled={!localSelecionado}
                >
                  <option value="">Todas</option>
                  {familias?.map((f) => (
                    <option key={f.id} value={f.nome}>{f.nome}</option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid flex-1 auto-rows-min grid-cols-2 gap-2 overflow-y-auto rounded-md border border-slate-300 bg-white p-2 md:grid-cols-3 xl:grid-cols-4">
              {!localSelecionado && (
                <p className="col-span-full py-10 text-center text-sm text-slate-500">
                  Selecione um local para carregar produtos.
                </p>
              )}
              {localSelecionado && produtosFiltrados.length === 0 && (
                <p className="col-span-full py-10 text-center text-sm text-slate-500">
                  Nenhum produto encontrado.
                </p>
              )}
              {produtosFiltrados.map((pl) => {
                const estAtual = Number(pl.estoque_atual);
                const estMin = Number(pl.estoque_minimo);
                const isEstoqueBaixo = estAtual > 0 && estAtual <= estMin;

                return (
                  <button
                    key={pl.id}
                    onClick={() => addToCart(pl)}
                    className={cn(
                      "relative min-h-28 rounded border border-slate-300 bg-[#f8fafc] p-2 text-left transition hover:border-[#1c276a] hover:bg-[#eef6ff]",
                      estAtual <= 0 && "cursor-not-allowed opacity-40"
                    )}
                    disabled={estAtual <= 0}
                  >
                    {isEstoqueBaixo && (
                      <span className="absolute right-1 top-1 rounded bg-amber-500 px-1 py-0.5 text-[9px] font-bold text-white uppercase shadow-sm">
                        Baixo
                      </span>
                    )}
                    <p className="truncate text-sm font-bold pr-8">{pl.produto_nome}</p>
                    <p className="mt-1 text-xs text-slate-500">{pl.produto_sku}</p>
                    <p className="mt-2 text-base font-black text-[#1c276a]">{formatBRL(Number(pl.preco_venda))}</p>
                    <p className="text-xs text-slate-500">Estoque: {pl.estoque_atual}</p>
                  </button>
                );
              })}
            </div>

            <div className="grid grid-cols-3 gap-2">
              <Button variant="outline" className="h-11 border-[#1c276a] bg-[#1c276a] text-white hover:bg-[#25338b]" onClick={limparVenda}>
                Nova venda
              </Button>
              <Button variant="outline" className="h-11" onClick={() => barcodeRef.current?.focus()}>
                Focar codigo
              </Button>
              <Button variant="outline" className="h-11" onClick={() => setSearchTerm("")}>
                Limpar busca
              </Button>
            </div>
          </div>

          <PDVCartPanel
            cart={cart}
            pagamentos={pagamentos}
            pagamentoTipo={pagamentoTipo}
            total={total}
            totalPagamentos={totalPagamentos}
            diferenca={diferenca}
            troco={troco}
            caixaAberto={Boolean(localAtual?.caixa_aberto)}
            isSubmitting={criarVenda.isPending}
            onUpdateQty={updateQty}
            onUpdateDesconto={updateDesconto}
            onSelectPagamentoTipo={setPagamentoTipo}
            onAddPagamento={addPagamento}
            onUpdatePagamentoValor={updatePagamentoValor}
            onRemovePagamento={removePagamento}
            onConfirmarVenda={confirmarVenda}
          />
        </div>
      </div>
    </div>
  );
}
