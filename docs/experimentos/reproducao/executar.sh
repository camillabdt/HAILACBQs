#!/usr/bin/env bash
set -euo pipefail
pasta="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$pasta/../.."
raiz="$(pwd -P)"
if [[ "$pasta" != "$raiz/runtime/haila-pareado" || ! -f haila-docker/iniciar.sh ]]; then
  echo 'Extraia o pacote em ~/HAILA/runtime antes de executar.'
  exit 2
fi
fase="${1:-piloto}"
case "$fase" in piloto|completo) ;; *) echo 'Use piloto ou completo.'; exit 2 ;; esac
exec 9>"$pasta/alternar-modelos.lock"
flock -n 9 || { echo 'Outra execução deste pacote está ativa.'; exit 2; }
python3 "$pasta/campanha.py" verify
if [[ "$fase" == completo ]]; then
  python3 "$pasta/campanha.py" check-pilot
fi
for modelo in qwen smollm3; do
  bash haila-docker/iniciar.sh "$modelo"
  docker exec -w /app/backend -e PYTHONPATH=/app/backend haila-local-backend-1 \
    python -u /app/runtime/haila-pareado/campanha.py run --phase "$fase" --arm "$modelo"
done
