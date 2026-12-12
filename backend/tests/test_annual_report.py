"""Testes do relatório financeiro anual (serviço, exportadores HTML/CSV e rotas HTTP)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import create_access_token
from app.core.models import User
from app.db.session import get_session
from app.finance.annual_report_export import render_annual_csv, render_annual_html
from app.finance.annual_report_service import AnnualReportService
from app.main import app


def _make_mock_session_for_annual(
    years: list[int],
    events: list[SimpleNamespace],
    categories: list[SimpleNamespace],
    payments: list[SimpleNamespace],
) -> AsyncMock:
    session = AsyncMock(spec=AsyncSession)

    res_years = MagicMock()
    res_years.scalars.return_value.all.return_value = years

    res_events = MagicMock()
    res_events.all.return_value = events

    res_cats = MagicMock()
    res_cats.all.return_value = categories

    res_pay = MagicMock()
    res_pay.all.return_value = payments

    side_effects = [res_years, res_events]
    if events:
        side_effects.extend([res_cats, res_pay])
    session.execute.side_effect = side_effects
    return session


@pytest.mark.asyncio
async def test_annual_report_service_consolidates_events_and_months() -> None:
    events = [
        SimpleNamespace(
            id=10,
            nome="Retiro de Verão",
            data_inicio=datetime(2026, 2, 14, 12, 0, tzinfo=UTC),
            data_fim=datetime(2026, 2, 17, 18, 0, tzinfo=UTC),
            status="ENCERRADO",
            ativo=True,
            total_receitas=Decimal("10000.00"),
            total_despesas=Decimal("6000.00"),
            qtd_lancamentos=18,
        ),
        SimpleNamespace(
            id=11,
            nome="Encontro de Inverno",
            data_inicio=datetime(2026, 7, 10, 12, 0, tzinfo=UTC),
            data_fim=datetime(2026, 7, 12, 18, 0, tzinfo=UTC),
            status="EM_ANDAMENTO",
            ativo=True,
            total_receitas=Decimal("2000.00"),
            total_despesas=Decimal("3000.00"),
            qtd_lancamentos=7,
        ),
    ]
    categories = [
        SimpleNamespace(tipo="RECEITA", cat_nome="Inscrições", total=Decimal("12000.00")),
        SimpleNamespace(tipo="DESPESA", cat_nome="Alimentação", total=Decimal("9000.00")),
    ]
    payments = [
        SimpleNamespace(forma_pagamento="PIX", tipo="RECEITA", total=Decimal("12000.00")),
        SimpleNamespace(forma_pagamento="PIX", tipo="DESPESA", total=Decimal("9000.00")),
    ]

    session = _make_mock_session_for_annual([2026, 2025], events, categories, payments)
    report = await AnnualReportService.generate(session, ano=2026)

    assert report["ano"] == 2026
    assert report["incluir_inativos"] is True
    # Garante que eventos internos (ex.: __SISTEMA__) são filtrados nas queries SQL
    executed_sql = [str(call.args[0]) for call in session.execute.call_args_list[:2]]
    assert all("core_evento.nome NOT IN" in sql for sql in executed_sql)
    assert 2026 in report["anos_disponiveis"]
    assert 2025 in report["anos_disponiveis"]
    assert report["total_eventos"] == 2
    assert report["eventos_positivos"] == 1
    assert report["eventos_negativos"] == 1
    assert report["total_lancamentos"] == 25
    assert report["total_receitas"] == Decimal("12000.00")
    assert report["total_despesas"] == Decimal("9000.00")
    assert report["resultado_liquido"] == Decimal("3000.00")
    assert report["margem_percentual"] == 25.0
    assert report["ticket_medio_resultado"] == Decimal("1500.00")

    fev = report["por_mes"][1]
    jul = report["por_mes"][6]
    assert fev["mes_label"] == "Fev" and fev["qtd_eventos"] == 1 and fev["resultado_liquido"] == Decimal("4000.00")
    assert jul["mes_label"] == "Jul" and jul["qtd_eventos"] == 1 and jul["resultado_liquido"] == Decimal("-1000.00")
    assert len(report["receitas_por_categoria"]) == 1
    assert len(report["despesas_por_categoria"]) == 1
    assert report["por_forma_pagamento"][0]["total"] == Decimal("3000.00")


@pytest.mark.asyncio
async def test_annual_report_empty_year_handles_zero_events() -> None:
    session = _make_mock_session_for_annual([], [], [], [])
    report = await AnnualReportService.generate(session, ano=2024)

    assert report["ano"] == 2024
    assert report["total_eventos"] == 0
    assert report["resultado_liquido"] == Decimal("0.00")
    assert report["margem_percentual"] is None
    assert report["ticket_medio_resultado"] == Decimal("0.00")
    assert report["eventos"] == []
    assert len(report["por_mes"]) == 12


def test_annual_report_html_and_csv_escape_untrusted_values() -> None:
    sample = {
        "ano": 2026,
        "anos_disponiveis": [2026],
        "incluir_inativos": False,
        "total_eventos": 1,
        "eventos_positivos": 1,
        "eventos_negativos": 0,
        "total_lancamentos": 2,
        "total_receitas": Decimal("500.00"),
        "total_despesas": Decimal("100.00"),
        "resultado_liquido": Decimal("400.00"),
        "margem_percentual": 80.0,
        "ticket_medio_resultado": Decimal("400.00"),
        "eventos": [
            {
                "evento_id": 1,
                "nome": "=CMD|<script>alert(1)</script>",
                "data_inicio": datetime(2026, 3, 1, 12, 0, tzinfo=UTC),
                "data_fim": datetime(2026, 3, 3, 18, 0, tzinfo=UTC),
                "status": "ENCERRADO",
                "ativo": True,
                "total_receitas": Decimal("500.00"),
                "total_despesas": Decimal("100.00"),
                "resultado_liquido": Decimal("400.00"),
                "margem_percentual": 80.0,
                "qtd_lancamentos": 2,
            }
        ],
        "por_mes": [
            {
                "mes": 3,
                "mes_label": "Mar",
                "qtd_eventos": 1,
                "total_receitas": Decimal("500.00"),
                "total_despesas": Decimal("100.00"),
                "resultado_liquido": Decimal("400.00"),
            }
        ],
        "receitas_por_categoria": [{"categoria": "+Inscricao", "total": Decimal("500.00")}],
        "despesas_por_categoria": [{"categoria": "@Mercado", "total": Decimal("100.00")}],
        "por_forma_pagamento": [
            {
                "forma_pagamento": "PIX",
                "receitas": Decimal("500.00"),
                "despesas": Decimal("100.00"),
                "total": Decimal("400.00"),
            }
        ],
    }

    html_out = render_annual_html(sample)
    assert "<script>" not in html_out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out

    csv_out = render_annual_csv(sample)
    assert csv_out.startswith("\ufeff")
    assert "'=CMD|<script>alert(1)</script>" in csv_out
    assert "'+Inscricao" in csv_out
    assert "'@Mercado" in csv_out


@pytest.mark.asyncio
async def test_annual_report_http_auth_and_no_evento_header_required() -> None:
    session = _make_mock_session_for_annual([2026], [], [], [])
    finance_user = User(id=20, username="tesoureiro", is_active=True, is_superuser=False, is_staff=False)
    other_user = User(id=21, username="hospedagem", is_active=True, is_superuser=False, is_staff=False)

    async def fake_get(model: type, ident: int, **kwargs: object) -> object:
        if model is User and ident == 20:
            return finance_user
        if model is User and ident == 21:
            return other_user
        return None

    session.get = fake_get  # type: ignore[method-assign]

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r_unauth = await client.get("/api/v1/finance/relatorios/anual?ano=2026")
            assert r_unauth.status_code == 401

            token_no_fin = create_access_token(21, scopes=["lodging:read"])
            r_forb = await client.get(
                "/api/v1/finance/relatorios/anual?ano=2026",
                headers={"Authorization": f"Bearer {token_no_fin}"},
            )
            assert r_forb.status_code == 403

            token_fin = create_access_token(20, scopes=["finance:read"])
            # Não envia X-Evento-Id: relatório anual consolida todos os eventos do ano
            r_ok = await client.get(
                "/api/v1/finance/relatorios/anual?ano=2026",
                headers={"Authorization": f"Bearer {token_fin}"},
            )
            assert r_ok.status_code == 200
            body = r_ok.json()
            assert body["ano"] == 2026
            assert body["total_eventos"] == 0

            r_bad_year = await client.get(
                "/api/v1/finance/relatorios/anual?ano=1999",
                headers={"Authorization": f"Bearer {token_fin}"},
            )
            assert r_bad_year.status_code == 422
    finally:
        app.dependency_overrides.clear()
