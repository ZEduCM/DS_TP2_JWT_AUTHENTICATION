#!/usr/bin/env bash
set -e

echo "[TP2] Iniciando setup do ambiente..."

if [ ! -f .env ]; then
  echo "[TP2] Arquivo .env não encontrado na raiz do projeto."
  echo "Crie um .env baseado no .env.example antes de rodar este script."
  exit 1
fi

echo "[TP2] Buildando imagens..."
docker compose build

echo "[TP2] Subindo containers em segundo plano..."
docker compose up -d

echo "[TP2] Estado atual dos containers:"
docker compose ps

echo "[TP2] Aguardando API responder..."
# tenta algumas vezes o /metrics básico
BASE_URL="http://localhost:8080/api"
for i in $(seq 1 10); do
  if curl -s "${BASE_URL}/metrics" >/dev/null 2>&1; then
    echo "[TP2] API respondeu com sucesso."
    break
  else
    echo "[TP2] Tentativa $i: API ainda não respondeu, aguardando..."
    sleep 2
  fi
done

echo "[TP2] Logs recentes da API:"
docker compose logs -n 20 api || true

echo "[TP2] Teste rápido de login com credenciais inválidas (para gerar métrica de brute force)..."
curl -s -o /dev/null -w "HTTP: %{http_code}\n" \
  -X POST "${BASE_URL}/login" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=admin&password=senha_errada"

echo "[TP2] Checando métricas em JSON:"
curl -s "${BASE_URL}/metrics" || echo "Não foi possível obter métricas."

echo "[TP2] Setup concluído."
