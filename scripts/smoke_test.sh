#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${1:-http://127.0.0.1:8090}"

echo "[INFO] Running post-deploy smoke test against ${BASE_URL}..."

# 1. Healthcheck API + DB
health_status=$(curl -sS -o /tmp/mm_health.json -w "%{http_code}" "${BASE_URL}/api/v1/health")
if [[ "$health_status" != "200" ]]; then
  echo "[FAIL] /api/v1/health retornou HTTP ${health_status}: $(cat /tmp/mm_health.json)"
  exit 1
fi
echo "[OK] /api/v1/health -> 200 ($(cat /tmp/mm_health.json))"

# 2. Frontend SPA root
root_status=$(curl -sS -o /dev/null -w "%{http_code}" "${BASE_URL}/")
if [[ "$root_status" != "200" ]]; then
  echo "[FAIL] / retornou HTTP ${root_status}"
  exit 1
fi
echo "[OK] / (SPA) -> 200"

# 3. Endpoints protegidos devem rejeitar requisições anônimas (401)
fin_status=$(curl -sS -o /dev/null -w "%{http_code}" "${BASE_URL}/api/v1/finance/dashboard")
if [[ "$fin_status" != "401" ]]; then
  echo "[FAIL] /api/v1/finance/dashboard anônimo retornou HTTP ${fin_status} (esperado 401)"
  exit 1
fi
echo "[OK] /api/v1/finance/dashboard anônimo bloqueado (401)"

# 4. /media/* público deve estar bloqueado (403)
media_status=$(curl -sS -o /dev/null -w "%{http_code}" "${BASE_URL}/media/teste.pdf")
if [[ "$media_status" != "403" ]]; then
  echo "[FAIL] /media/teste.pdf retornou HTTP ${media_status} (esperado 403)"
  exit 1
fi
echo "[OK] /media/* público bloqueado (403)"

rm -f /tmp/mm_health.json
echo "[OK] Smoke test concluído com sucesso!"
