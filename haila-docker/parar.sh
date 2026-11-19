#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mode="$(cat runtime/docker/modelo-ativo 2>/dev/null || echo smollm3)"
case "$mode" in qwen|smollm3) ;; *) exit 1;; esac
docker compose --project-name haila-local --project-directory "$PWD" --env-file haila-docker/local.env -f haila-docker/compose.yml -f "haila-docker/compose.$mode.yml" down --remove-orphans
echo 'Serviços parados. Dados e modelos preservados.'
