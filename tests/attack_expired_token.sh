#!/usr/bin/env bash
set -e

BASE_URL="http://localhost:8080/api"

if ! command -v jq >/dev/null 2>&1; then
  echo "[ERRO] Este script precisa do jq instalado."
  exit 1
fi

echo "[*] Login para obter access token..."
TOKENS=$(curl -s -X POST "${BASE_URL}/login" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=admin&password=admin123")

echo "[*] Resposta do login:"
echo "$TOKENS" | jq

ACCESS=$(echo "$TOKENS" | jq -r .access_token)

if [ -z "$ACCESS" ] || [ "$ACCESS" = "null" ]; then
  echo "[ERRO] Não foi possível obter access_token."
  exit 1
fi

# Ajuste esse valor dependendo do ACCESS_TOKEN_EXPIRE_SECONDS do seu .env
ESPERA=20

echo
echo "[*] Aguardando ${ESPERA}s para o token expirar..."
sleep "$ESPERA"

echo
echo "[*] Tentando acessar /protected com token possivelmente expirado..."
curl -i "${BASE_URL}/protected?token=${ACCESS}"
echo
echo

echo "[*] Métricas após uso de token expirado:"
curl -s "${BASE_URL}/metrics" | jq
echo

echo "[*] Logs recentes relacionados ao token inválido/expirado:"
curl -s "${BASE_URL}/logs?limit=10" | jq
