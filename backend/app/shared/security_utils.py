"""Utilitários compartilhados de segurança (PDF, HTML, CSV, uploads e media paths)."""

from __future__ import annotations

import asyncio
import html
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

ALLOWED_ATTACHMENT_EXTENSIONS: frozenset[str] = frozenset({".pdf", ".png", ".jpg", ".jpeg", ".webp"})

_MAGIC_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    ".pdf": (b"%PDF-",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".webp": (b"RIFF",),
}

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_UPLOAD_CHUNK_SIZE = 64 * 1024


def escape_html(value: object) -> str:
    """Escapa texto dinâmico antes de interpolar em HTML para PDF/templates."""
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def sanitize_csv_cell(value: object) -> object:
    """Previne CSV/Excel formula injection em células textuais."""
    if isinstance(value, str) and value and value[0] in _CSV_FORMULA_PREFIXES:
        return f"'{value}"
    return value


def _restricted_url_fetcher(url: str, *args: object, **kwargs: object) -> dict[str, object]:
    """Bloqueia qualquer acesso externo ou de filesystem local pelo WeasyPrint (anti-SSRF/LFR)."""
    raise ValueError(f"Carregamento externo/local bloqueado na geração de PDF: {url}")


async def render_html_to_pdf(html_str: str) -> bytes:
    """Renderiza HTML em PDF via WeasyPrint em thread separada com url_fetcher restritivo."""
    from weasyprint import HTML  # type: ignore[import-untyped]

    def _render() -> bytes:
        result: bytes = HTML(string=html_str, url_fetcher=_restricted_url_fetcher).write_pdf()
        return result

    return await asyncio.to_thread(_render)


def resolve_media_path(media_dir: Path, rel_path: str) -> Path:
    """Resolve caminho de mídia garantindo contenção dentro de media_dir (anti path traversal)."""
    if not rel_path or rel_path.startswith("/") or "\\" in rel_path:
        raise ValueError("Caminho de arquivo inválido")
    base = media_dir.resolve()
    target = (base / rel_path).resolve()
    if not target.is_relative_to(base):
        raise ValueError("Caminho de arquivo fora do diretório de mídia permitido")
    return target


def _matches_magic_bytes(ext: str, header: bytes) -> bool:
    signatures = _MAGIC_SIGNATURES.get(ext, ())
    if not signatures:
        return False
    if ext == ".webp":
        return len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    return any(header.startswith(sig) for sig in signatures)


async def validate_and_save_upload(
    upload: UploadFile,
    media_dir: Path,
    max_bytes: int,
    *,
    prefix: str = "anexo",
) -> str:
    """Valida extensão, magic bytes e tamanho do upload e persiste fora do event loop."""
    original_name = Path(upload.filename or "").name
    ext = Path(original_name).suffix.lower()
    if ext not in ALLOWED_ATTACHMENT_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_ATTACHMENT_EXTENSIONS))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tipo de arquivo não permitido ({ext or 'sem extensão'}). Permitidos: {allowed}",
        )

    chunks: list[bytes] = []
    total_size = 0
    while True:
        chunk = await upload.read(_UPLOAD_CHUNK_SIZE)
        if not chunk:
            break
        total_size += len(chunk)
        if total_size > max_bytes:
            max_mb = max_bytes // (1024 * 1024)
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Arquivo excede o tamanho máximo permitido de {max_mb} MB",
            )
        chunks.append(chunk)

    if total_size == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Arquivo vazio não é permitido")

    content = b"".join(chunks)
    if not _matches_magic_bytes(ext, content[:16]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Conteúdo do arquivo não corresponde à extensão informada",
        )

    unique_filename = f"{prefix}_{uuid.uuid4().hex}{ext}"

    def _write_file() -> None:
        media_dir.mkdir(parents=True, exist_ok=True)
        dest = resolve_media_path(media_dir, unique_filename)
        dest.write_bytes(content)

    await asyncio.to_thread(_write_file)
    return unique_filename
