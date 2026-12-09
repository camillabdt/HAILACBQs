#!/usr/bin/env bash
set -euo pipefail
cd "$HOME/HAILA"
fase="${1:-montar}"
case "$fase" in montar) opcoes=();; gerar) opcoes=(--gerar);; avaliar) opcoes=(--avaliar);; *) echo 'Use montar, gerar ou avaliar';exit 2;; esac
pacote="$PWD/HAILA_gerar_e_avaliar"
origem="$PWD/runtime/haila-pareado"
saida="$PWD/runtime/haila-questoes-100-v1"
mkdir -p "$saida"
exec 9>"$PWD/runtime/haila-gerar-e-avaliar.lock"
flock -n 9 || { echo 'Esta execução já está ativa.';exit 2; }
python3 "$pacote/campanha.py" --raiz "$origem" --saida "$saida"
if [[ "$fase" == montar ]]; then exit 0; fi
docker exec haila-local-backend-1 mkdir -p /tmp/haila-questoes100/original/resultados/completo /tmp/haila-questoes100/pacote /tmp/haila-questoes100/saida
docker cp "$pacote/." haila-local-backend-1:/tmp/haila-questoes100/pacote/
docker cp "$origem/nucleos" haila-local-backend-1:/tmp/haila-questoes100/original/
docker cp "$origem/manifesto.json" haila-local-backend-1:/tmp/haila-questoes100/original/
for modelo in qwen smollm3; do
 docker cp "$origem/resultados/completo/$modelo" haila-local-backend-1:/tmp/haila-questoes100/original/resultados/completo/
done
docker cp "$saida/." haila-local-backend-1:/tmp/haila-questoes100/saida/
backup() { docker cp haila-local-backend-1:/tmp/haila-questoes100/saida/. "$saida/"; }
trap backup EXIT
docker exec -i -w /app/backend -e PYTHONPATH=/app/backend haila-local-backend-1 python -u /tmp/haila-questoes100/pacote/campanha.py --raiz /tmp/haila-questoes100/original --saida /tmp/haila-questoes100/saida "${opcoes[@]}"
