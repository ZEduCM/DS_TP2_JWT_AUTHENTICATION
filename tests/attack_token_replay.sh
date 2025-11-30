#!/usr/bin/env bash
set -e

BASE_URL="http://localhost:8080/api"

if ! command -v jq >/dev/null 2>&1; then
  echo "[ERRO] Este script precisa do jq instalado."
  echo "Instale com: sudo apt install jq (ou equivalente)."
  exit 1
fi

echo "[*] Login inicial..."
TOKENS=$(curl -s -X POST "${BASE_URL}/login" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=admin&password=admin123")

echo "[*] Resposta do login:"
echo "$TOKENS" | jq

ACCESS=$(echo "$TOKENS" | jq -r .access_token)
REFRESH=$(echo "$TOKENS" | jq -r .refresh_token)

if [ -z "$ACCESS" ] || [ "$ACCESS" = "null" ]; then
  echo "[ERRO] Não foi possível obter access_token. Verifique se a API está rodando."
  exit 1
fi

echo
echo "[*] Fazendo logout (tokens serão invalidados / blacklistados)..."
curl -s -X POST "${BASE_URL}/logout" \
  -H "Content-Type: application/json" \
  -d "{\"access_token\":\"$ACCESS\",\"refresh_token\":\"$REFRESH\"}" | jq
echo

echo "[*] Tentando acessar /protected com o MESMO access token (replay esperado)..."
curl -i "${BASE_URL}/protected?token=${ACCESS}"
echo
echo

echo "[*] Métricas após o ataque (espera-se contador de tokens inválidos / replay subir):"
curl -s "${BASE_URL}/metrics" | jq
echo

echo "[*] Logs recentes da API (via Redis expostos pelo endpoint /logs):"
curl -s "${BASE_URL}/logs?limit=10" | jq
