"""Testes de segurança, validação, autorização HTTP e regras corrigidas."""

from __future__ import annotations

import io
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import HTTPException, UploadFile
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import InvalidTokenError, create_access_token, decode_token
from app.auth.passwords import hash_password, verify_password
from app.auth.rate_limit import LoginRateLimiter
from app.config import Settings
from app.core.models import Evento, User
from app.core.services import _parse_audit_datetime
from app.db.session import get_session
from app.finance.reports_export import render_dre_csv, render_dre_html
from app.main import app
from app.pos.services import _quantize_money
from app.shared.security_utils import (
    _restricted_url_fetcher,
    escape_html,
    resolve_media_path,
    sanitize_csv_cell,
    validate_and_save_upload,
)


def test_password_hash_and_verify() -> None:
    hashed = hash_password("SenhaForte123!")
    assert hashed.startswith("pbkdf2_sha256$")
    assert verify_password("SenhaForte123!", hashed) is True
    assert verify_password("SenhaErrada", hashed) is False
    assert verify_password("qualquer", "formato-invalido") is False


def test_jwt_create_and_decode() -> None:
    token = create_access_token(42, scopes=["finance:read"], is_superuser=False)
    payload = decode_token(token)
    assert payload["sub"] == "42"
    assert payload["type"] == "access"
    assert payload["scopes"] == ["finance:read"]

    with pytest.raises(InvalidTokenError):
        decode_token("token.invalido.assinatura")


def test_settings_rejects_insecure_jwt_in_prod() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(ENVIRONMENT="prod", JWT_SECRET_KEY="changeme-default-secret-key-1234567890")

    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(ENVIRONMENT="prod", JWT_SECRET_KEY="short-key")

    valid = Settings(
        ENVIRONMENT="prod",
        JWT_SECRET_KEY="a" * 40,
        BACKEND_CORS_ORIGINS="http://localhost:8090,https://maanaim.example.com",  # type: ignore[arg-type]
    )
    assert valid.BACKEND_CORS_ORIGINS == ["http://localhost:8090", "https://maanaim.example.com"]


def test_login_rate_limiter_blocks_and_clears() -> None:
    limiter = LoginRateLimiter()
    for _ in range(10):
        limiter.record_failure("10.0.0.1", "admin")

    with pytest.raises(HTTPException) as exc:
        limiter.check("10.0.0.1", "admin")
    assert exc.value.status_code == 429

    limiter.clear_user("10.0.0.1", "admin")
    limiter.check("10.0.0.1", "admin")


def test_security_utils_html_csv_url_fetcher_and_path(tmp_path: Path) -> None:
    assert escape_html("<script>alert('x')</script>") == "&lt;script&gt;alert(&#x27;x&#x27;)&lt;/script&gt;"
    assert sanitize_csv_cell("=SUM(A1:A2)") == "'=SUM(A1:A2)"
    assert sanitize_csv_cell("+cmd|' /C calc'!A0") == "'+cmd|' /C calc'!A0"
    assert sanitize_csv_cell("Normal") == "Normal"
    assert sanitize_csv_cell(123.45) == 123.45

    with pytest.raises(ValueError, match="bloqueado"):
        _restricted_url_fetcher("file:///etc/passwd")

    safe = resolve_media_path(tmp_path, "pos/fechamento_1.pdf")
    assert safe == (tmp_path / "pos" / "fechamento_1.pdf").resolve()

    with pytest.raises(ValueError):
        resolve_media_path(tmp_path, "../etc/passwd")
    with pytest.raises(ValueError):
        resolve_media_path(tmp_path, "/etc/passwd")


@pytest.mark.asyncio
async def test_upload_validation_blocks_dangerous_and_oversized_files(tmp_path: Path) -> None:
    # 1. Extensão perigosa (.html)
    html_upload = UploadFile(filename="xss.html", file=io.BytesIO(b"<script>alert(1)</script>"))
    with pytest.raises(HTTPException) as exc:
        await validate_and_save_upload(html_upload, tmp_path, 1024 * 1024)
    assert exc.value.status_code == 400

    # 2. Magic bytes falsificados (.pdf contendo HTML)
    fake_pdf = UploadFile(filename="falso.pdf", file=io.BytesIO(b"<html>fake</html>"))
    with pytest.raises(HTTPException) as exc2:
        await validate_and_save_upload(fake_pdf, tmp_path, 1024 * 1024)
    assert exc2.value.status_code == 400

    # 3. Arquivo acima do limite
    big_pdf = UploadFile(filename="grande.pdf", file=io.BytesIO(b"%PDF-" + b"A" * 2048))
    with pytest.raises(HTTPException) as exc3:
        await validate_and_save_upload(big_pdf, tmp_path, 1024)
    assert exc3.value.status_code == 413

    # 4. PDF válido
    valid_pdf = UploadFile(filename="comprovante.pdf", file=io.BytesIO(b"%PDF-1.4 valid content"))
    saved_name = await validate_and_save_upload(valid_pdf, tmp_path, 1024 * 1024)
    assert saved_name.endswith(".pdf")
    assert (tmp_path / saved_name).is_file()


def test_dre_html_and_csv_escape_malicious_payloads() -> None:
    data = {
        "data_inicio": "2026-07-01",
        "data_fim": "2026-07-31",
        "total_receitas": Decimal("100.00"),
        "total_despesas": Decimal("40.00"),
        "resultado_liquido": Decimal("60.00"),
        "receitas_por_categoria": [{"categoria": "=HYPERLINK(\"http://evil\")", "total": Decimal("100.00")}],
        "despesas_por_categoria": [{"categoria": "<img src=file:///etc/passwd>", "total": Decimal("40.00")}],
    }
    html = render_dre_html(data, "<script>x</script>")
    assert "<script>x</script>" not in html
    assert "&lt;script&gt;x&lt;/script&gt;" in html
    assert "&lt;img src=file:///etc/passwd&gt;" in html

    csv_text = render_dre_csv(data, "Retiro", "2026-07-01", "2026-07-31")
    assert "'=HYPERLINK" in csv_text


def test_audit_date_parser_and_money_quantization() -> None:
    dt_start = _parse_audit_datetime("2026-07-15", end_of_day=False)
    dt_end = _parse_audit_datetime("2026-07-15", end_of_day=True)
    assert dt_start.tzinfo is not None
    assert dt_end > dt_start

    with pytest.raises(ValueError):
        _parse_audit_datetime("data-invalida")

    # 10% de desconto em R$ 3,33 => R$ 0,33 de desconto => R$ 3,00
    preco_bruto = _quantize_money(Decimal("3.33") * Decimal("1"))
    desconto = _quantize_money(preco_bruto * (Decimal("10") / Decimal("100")))
    assert preco_bruto - desconto == Decimal("3.00")


@pytest.mark.asyncio
async def test_http_scopes_and_user_governance_protection() -> None:
    mock_session = AsyncMock(spec=AsyncSession)
    operador = User(id=7, username="op_lodging", is_active=True, is_superuser=False, is_staff=False)
    admin_nao_super = User(id=8, username="admin_normal", is_active=True, is_superuser=False, is_staff=True)

    async def fake_get(model: type, ident: int, **kwargs: object) -> object:
        if model is User and ident == 7:
            return operador
        if model is User and ident == 8:
            return admin_nao_super
        if model is Evento and ident == 1:
            return Evento(id=1, nome="Retiro 2026", ativo=True, fechado=False, status="EM_ANDAMENTO")
        return None

    mock_session.get = fake_get  # type: ignore[method-assign]

    async def override_session():
        yield mock_session

    app.dependency_overrides[get_session] = override_session
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Sem token -> 401
            r_unauth = await client.get("/api/v1/finance/dashboard", headers={"X-Evento-Id": "1"})
            assert r_unauth.status_code == 401

            # 2. Usuário só com lodging:read tentando ler financeiro -> 403
            token_lodging = create_access_token(7, scopes=["lodging:read"])
            r_forb = await client.get(
                "/api/v1/finance/dashboard",
                headers={"Authorization": f"Bearer {token_lodging}", "X-Evento-Id": "1"},
            )
            assert r_forb.status_code == 403

            # 3. Admin não-superuser tentando criar superuser -> 403
            token_admin = create_access_token(8, scopes=["admin:write"])
            r_esc = await client.post(
                "/api/v1/core/users",
                headers={"Authorization": f"Bearer {token_admin}"},
                json={
                    "username": "novo_super",
                    "password": "Password123!",
                    "is_superuser": True,
                },
            )
            assert r_esc.status_code == 403

            # 4. Admin tentando desativar a si mesmo -> 400
            r_self = await client.delete(
                "/api/v1/core/users/8",
                headers={"Authorization": f"Bearer {token_admin}"},
            )
            assert r_self.status_code == 400

            # 5. GET /core/evento-atual/{evento_id} lê path param
            mock_res = MagicMock()
            mock_res.scalar_one_or_none.return_value = Evento(
                id=1,
                nome="Retiro 2026",
                ativo=True,
                fechado=False,
                status="EM_ANDAMENTO",
                data_inicio="2026-07-01T08:00:00Z",
                data_fim="2026-07-05T18:00:00Z",
                taxa_base=Decimal("50.00"),
                taxa_trabalhador=Decimal("25.00"),
                adicional_chale=Decimal("100.00"),
                prev_participantes=100,
                prev_trabalhadores=20,
                observacoes="",
            )
            mock_session.execute.return_value = mock_res
            r_evt = await client.get(
                "/api/v1/core/evento-atual/1",
                headers={"Authorization": f"Bearer {token_lodging}"},
            )
            assert r_evt.status_code == 200
            assert r_evt.json()["id"] == 1
    finally:
        app.dependency_overrides.clear()
