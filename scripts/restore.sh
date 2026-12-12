#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

[[ -f .env ]] || { echo "[ERRO] Arquivo .env não encontrado."; exit 1; }
set -a
source .env
set +a

AUTO_YES="false"
BACKUP_FILE=""
for arg in "$@"; do
  case "$arg" in
    --yes|-y) AUTO_YES="true" ;;
    *) BACKUP_FILE="$arg" ;;
  esac
done

if [[ -z "$BACKUP_FILE" ]]; then
  echo "Uso: $0 [--yes] <caminho_do_backup.sql.gz>"
  exit 1
fi

if [[ ! -f "$BACKUP_FILE" ]]; then
  echo "[ERRO] Arquivo de backup não encontrado: $BACKUP_FILE"
  exit 1
fi

if [[ "$AUTO_YES" != "true" ]]; then
  echo "[ATENÇÃO] Esta operação vai APAGAR e recriar o banco '${POSTGRES_DB}' com o dump '${BACKUP_FILE}'."
  read -r -p "Digite 'RESTAURAR' para confirmar: " confirm
  if [[ "$confirm" != "RESTAURAR" ]]; then
    echo "[CANCELADO] Restauração abortada pelo operador."
    exit 1
  fi
fi

echo "[INFO] Parando backend temporariamente para evitar escritas concorrentes..."
docker compose -f docker-compose.v2.yml stop backend || true

echo "[INFO] Recriando banco de dados (${POSTGRES_DB})..."
docker compose -f docker-compose.v2.yml exec -T db dropdb -U "$POSTGRES_USER" --force --if-exists "$POSTGRES_DB"
docker compose -f docker-compose.v2.yml exec -T db createdb -U "$POSTGRES_USER" "$POSTGRES_DB"

echo "[INFO] Importando dados de $BACKUP_FILE (ON_ERROR_STOP=1, normalizando owner/privilégios)..."
gunzip -c "$BACKUP_FILE" \
  | awk '
      /^COPY .* FROM stdin;$/ { in_copy = 1; print; next }
      in_copy && /^\\\.$/ { in_copy = 0; print; next }
      in_copy { print; next }
      /^ALTER [A-Z]+ .* OWNER TO [^;]+;$/ { next }
      /^ALTER DEFAULT PRIVILEGES / { next }
      /^(GRANT|REVOKE) / { next }
      /^SET (ROLE|SESSION AUTHORIZATION) / { next }
      { print }
    ' \
  | docker compose -f docker-compose.v2.yml exec -T db psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"

echo "[INFO] Subindo backend e validando migrações Alembic..."
docker compose -f docker-compose.v2.yml start backend
docker compose -f docker-compose.v2.yml exec -T backend alembic upgrade head

echo "[OK] Restauração concluída com sucesso!"
