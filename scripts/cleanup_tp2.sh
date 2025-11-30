#!/usr/bin/env bash
set -e

VOLUMES_FLAG=""

if [ "$1" = "-v" ]; then
  VOLUMES_FLAG="-v"
  echo "[TP2] Removendo volumes (inclui dados do banco)."
fi

echo "[TP2] Derrubando containers..."
docker compose down $VOLUMES_FLAG

echo "[TP2] Cleanup concluído."
