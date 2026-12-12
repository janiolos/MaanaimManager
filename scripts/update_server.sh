#!/usr/bin/env bash
set -euo pipefail

# Script to update cyclohub server to MaanaimManager v2 (FastAPI + React)
CLIENTS_DIR="/opt/cyclohub/clients"
SOURCE_DIR="/opt/cyclohub/source"

echo "Starting update to MaanaimManager v2..."

if [[ "$#" -ne 1 ]]; then
    echo "Usage: $0 <client_name>"
    echo "Example: $0 maanaim"
    exit 1
fi

CLIENT_NAME="$1"
CLIENT_PATH="${CLIENTS_DIR}/${CLIENT_NAME}"

if [[ ! -d "$CLIENT_PATH" ]]; then
    echo "[ERRO] Client directory not found: $CLIENT_PATH"
    exit 1
fi

# 1. Update source directory
echo "[INFO] Updating source directory at $SOURCE_DIR..."
cd "$SOURCE_DIR"
git pull

# 2. Stop legacy Django containers if present
if [[ -f "${CLIENT_PATH}/docker-compose.yml" ]]; then
    echo "[INFO] Stopping legacy Django containers for ${CLIENT_NAME}..."
    docker compose -f "${CLIENT_PATH}/docker-compose.yml" down || true
    mv "${CLIENT_PATH}/docker-compose.yml" "${CLIENT_PATH}/docker-compose.legacy.yml"
fi

# 3. Sync files from source to client directory
echo "[INFO] Syncing v2 files to ${CLIENT_NAME}..."
rsync -av --progress "${SOURCE_DIR}/" "${CLIENT_PATH}/" \
    --exclude '.git' \
    --exclude '.env' \
    --exclude '.venv/' \
    --exclude 'backups/' \
    --exclude 'lixeira/' \
    --exclude 'data/' \
    --exclude 'media/' \
    --exclude 'staticfiles/' \
    --exclude 'node_modules/' \
    --exclude '__pycache__/'

# 4. Update client's .env file with required v2 variables if missing
ENV_FILE="${CLIENT_PATH}/.env"
if [[ -f "$ENV_FILE" ]]; then
    echo "[INFO] Checking .env configuration..."
    if ! grep -q "^JWT_SECRET_KEY=" "$ENV_FILE"; then
        echo "[INFO] Generating JWT_SECRET_KEY..."
        JWT_SECRET=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')
        {
            echo ""
            echo "# --- Maanaim Manager v2 (FastAPI + React) Additions ---"
            echo "JWT_SECRET_KEY=${JWT_SECRET}"
        } >> "$ENV_FILE"
    fi

    if ! grep -q "^BACKEND_CORS_ORIGINS=" "$ENV_FILE"; then
        echo "[INFO] Adding BACKEND_CORS_ORIGINS..."
        DOMAIN=$(grep -m1 "^APP_ALLOWED_HOSTS=" "$ENV_FILE" | cut -d'=' -f2 | cut -d',' -f1 || true)
        DOMAIN="${DOMAIN:-localhost}"
        echo "BACKEND_CORS_ORIGINS=[\"http://${DOMAIN}\",\"https://${DOMAIN}\"]" >> "$ENV_FILE"
    fi
else
    echo "[ERRO] .env file not found for client! Please create it."
    exit 1
fi

# 5. Build and start the stack (entrypoint já executa alembic upgrade head)
echo "[INFO] Building and starting FastAPI + React stack..."
cd "$CLIENT_PATH"
docker compose -f docker-compose.v2.yml build
docker compose -f docker-compose.v2.yml up -d

# 6. Wait for backend healthcheck (up to 60s)
echo "[INFO] Waiting for backend healthcheck..."
for _ in $(seq 1 20); do
    if docker compose -f docker-compose.v2.yml exec -T backend curl -fsS http://localhost:8000/api/v1/health >/dev/null 2>&1; then
        echo "[OK] Backend healthy!"
        exit 0
    fi
    sleep 3
done

echo "[ERRO] Backend did not become healthy in time. Check logs:"
docker compose -f docker-compose.v2.yml logs --tail=50 backend
exit 1
