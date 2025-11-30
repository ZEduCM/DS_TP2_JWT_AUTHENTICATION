#!/usr/bin/env bash
set -e

BASE_URL="http://localhost:8080/api"

TENTATIVAS=20

echo "[*] Iniciando ataque de brute force com ${TENTATIVAS} tentativas de login inválido..."

for i in $(seq 1 "$TENTATIVAS"); do
  STATUS=$(curl -s -o /dev/null -w "%{http_code}" \
    -X POST "${BASE_URL}/login" \
    -H "Content-Type: application/x-www-form-urlencoded" \
    -d "username=admin&password=senha_errada_${i}")
  echo "Tentativa ${i}: HTTP ${STATUS}"
done

echo
echo "[*] Métricas após brute force (procure por 'metrics:bruteforce_attempts_total'):"
if command -v jq >/dev/null 2>&1; then
  curl -s "${BASE_URL}/metrics" | jq
else
  curl -s "${BASE_URL}/metrics"
fi
echo

echo "[*] Logs recentes de falha de login:"
curl -s "${BASE_URL}/logs?limit=20" | jq 2>/dev/null || curl -s "${BASE_URL}/logs?limit=20"
