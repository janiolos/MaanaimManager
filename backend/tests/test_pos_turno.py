"""Testes de turnos de caixa e consolidação financeira do PDV."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import Evento, User
from app.finance.models import CategoriaFinanceira, ContaCaixa, LancamentoFinanceiro
from app.pos.finance_integration import POSFinanceIntegration
from app.pos.models import LocalVenda, PagamentoVenda, TurnoCaixa, VendaMobile


@pytest.mark.asyncio
async def test_consolidar_turno_e_fechar_sucesso(tmp_path: Path) -> None:
    session = AsyncMock(spec=AsyncSession)

    local = LocalVenda(
        id=1,
        evento_id=1,
        nome="Cantina <Teste>",
        caixa_aberto=True,
        caixa_atual_turno_id=10,
    )
    turno = TurnoCaixa(
        id=10,
        local_id=1,
        evento_id=1,
        aberto_em=None,
        aberto_por_id=1,
        fechado=False,
    )
    turno.aberto_por = User(id=1, username="operador_abertura")

    venda1 = VendaMobile(id=1, total=Decimal("50.00"), turno_id=10)
    venda1.pagamentos = [PagamentoVenda(tipo="PIX", valor=Decimal("50.00"))]
    venda1.itens = []

    venda2 = VendaMobile(id=2, total=Decimal("30.00"), turno_id=10)
    venda2.pagamentos = [PagamentoVenda(tipo="DINHEIRO", valor=Decimal("30.00"))]
    venda2.itens = []

    categoria = CategoriaFinanceira(id=2, nome="Vendas PDV")
    conta = ContaCaixa(id=3, nome="Caixa PDV")

    mock_local_res = MagicMock()
    mock_local_res.scalar_one_or_none.return_value = local

    mock_vendas_res = MagicMock()
    mock_vendas_res.scalars.return_value.unique.return_value.all.return_value = [venda1, venda2]

    mock_items_res = MagicMock()
    mock_items_res.all.return_value = []

    session.execute.side_effect = [mock_local_res, mock_vendas_res, mock_items_res]

    async def mock_get(model: type, ident: int, **kwargs: object) -> object:
        if model is TurnoCaixa and ident == 10:
            return turno
        if model is Evento and ident == 1:
            return Evento(id=1, nome="Retiro <Segurança>")
        if model is User and ident == 9:
            return User(id=9, username="operador_fechamento")
        return None

    session.get = mock_get  # type: ignore[method-assign]

    captured_html: list[str] = []

    async def fake_render_pdf(html_str: str) -> bytes:
        captured_html.append(html_str)
        return b"%PDF-1.4 fake"

    with (
        patch("app.pos.finance_integration.render_html_to_pdf", side_effect=fake_render_pdf),
        patch.object(POSFinanceIntegration, "_get_or_create_categoria_receita", return_value=categoria),
        patch.object(POSFinanceIntegration, "_get_or_create_conta_caixa", return_value=conta),
        patch("app.pos.finance_integration.settings.MEDIA_DIR", str(tmp_path)),
    ):
        result_local = await POSFinanceIntegration.consolidar_turno_e_fechar(
            session=session,
            local_id=1,
            user_id=9,
        )

    assert result_local.caixa_aberto is False
    assert result_local.caixa_atual_turno_id is None
    assert turno.fechado is True
    assert turno.fechado_por_id == 9
    assert turno.valor_fechamento == Decimal("80.00")
    assert turno.relatorio_pdf == "pos/fechamento_10.pdf"
    assert (tmp_path / "pos" / "fechamento_10.pdf").read_bytes() == b"%PDF-1.4 fake"

    # Verifica escape HTML e presença do operador fechador real
    assert len(captured_html) == 1
    assert "Cantina &lt;Teste&gt;" in captured_html[0]
    assert "Retiro &lt;Segurança&gt;" in captured_html[0]
    assert "operador_fechamento" in captured_html[0]
    assert "operador_abertura" in captured_html[0]

    added_objs = [call.args[0] for call in session.add.call_args_list]
    lancamentos = [obj for obj in added_objs if isinstance(obj, LancamentoFinanceiro)]
    assert len(lancamentos) == 2
    assert all(lanc.evento_id == 1 for lanc in lancamentos)


@pytest.mark.asyncio
async def test_consolidar_turno_sem_evento_falha_antes_do_pdf(tmp_path: Path) -> None:
    session = AsyncMock(spec=AsyncSession)
    local = LocalVenda(id=1, evento_id=None, nome="Cantina", caixa_aberto=True, caixa_atual_turno_id=11)
    turno = TurnoCaixa(id=11, local_id=1, evento_id=None, aberto_em=None, aberto_por_id=1, fechado=False)

    mock_local_res = MagicMock()
    mock_local_res.scalar_one_or_none.return_value = local
    session.execute.return_value = mock_local_res
    session.get = AsyncMock(return_value=turno)

    with (
        patch("app.pos.finance_integration.render_html_to_pdf") as mock_pdf,
        patch("app.pos.finance_integration.settings.MEDIA_DIR", str(tmp_path)),
        pytest.raises(ValueError, match="não há evento associado"),
    ):
        await POSFinanceIntegration.consolidar_turno_e_fechar(session=session, local_id=1, user_id=9)

    mock_pdf.assert_not_called()
    assert not (tmp_path / "pos" / "fechamento_11.pdf").exists()
