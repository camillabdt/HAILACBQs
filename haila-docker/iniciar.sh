#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mode="${1:-smollm3}"
case "$mode" in qwen|smollm3) ;; *) echo 'Use: iniciar.sh qwen ou iniciar.sh smollm3'; exit 1;; esac
command -v docker >/dev/null || { echo 'Docker não está instalado ou não está no PATH.'; exit 1; }
docker compose version >/dev/null
python3 haila-docker/instalar.py
python3 haila-docker/preflight.py "$mode"
compose=(docker compose --project-name haila-local --project-directory "$PWD" --env-file haila-docker/local.env -f haila-docker/compose.yml)
# Valida sem imprimir segredos da configuração resolvida.
"${compose[@]}" -f "haila-docker/compose.$mode.yml" config --quiet
# Mesmo projeto e um único backend. down não remove bind mounts, banco, modelos ou cache.
old="$mode"
if [[ -f runtime/docker/modelo-ativo ]]; then old="$(cat runtime/docker/modelo-ativo)"; fi
case "$old" in qwen|smollm3) ;; *) echo 'Registro de modo inválido. Nenhum serviço encerrado.'; exit 1;; esac
"${compose[@]}" -f "haila-docker/compose.$old.yml" down --remove-orphans
python3 haila-docker/preflight.py "$mode" --ports
"${compose[@]}" -f "haila-docker/compose.$mode.yml" up --build -d --wait --wait-timeout 600
mkdir -p runtime/docker
printf '%s\n' "$mode" > runtime/docker/modelo-ativo
python3 haila-docker/registrar_execucao.py "$mode"
printf 'HAILA com %s: http://127.0.0.1:4173/studio.html\n' "$mode"
echo 'Logs: bash haila-docker/logs.sh'
