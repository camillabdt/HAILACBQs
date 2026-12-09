#!/usr/bin/env bash
set -euo pipefail
cd "$HOME/HAILA"
pacote="$PWD/HAILA_smoll_parser_v2"
origem="$PWD/runtime/haila-pareado"
saida="$PWD/runtime/haila-smollm3-parser-v2-extra16"
python3 "$pacote/continuar.py" --raiz "$origem" --saida "$saida" --preparar
# Não reinicia contêineres nem troca o modelo durante uma campanha.
docker exec haila-local-backend-1 mkdir -p /tmp/haila-parser-v2/original/resultados/completo /tmp/haila-parser-v2/pacote /tmp/haila-parser-v2/saida
docker cp "$pacote/." haila-local-backend-1:/tmp/haila-parser-v2/pacote/
docker cp "$origem/nucleos" haila-local-backend-1:/tmp/haila-parser-v2/original/
docker cp "$origem/manifesto.json" haila-local-backend-1:/tmp/haila-parser-v2/original/
docker cp "$origem/resultados/completo/smollm3" haila-local-backend-1:/tmp/haila-parser-v2/original/resultados/completo/
docker cp "$saida/." haila-local-backend-1:/tmp/haila-parser-v2/saida/
backup() { docker cp haila-local-backend-1:/tmp/haila-parser-v2/saida/. "$saida/"; }
trap backup EXIT
docker exec -i -w /app/backend -e PYTHONPATH=/app/backend haila-local-backend-1 python -u /tmp/haila-parser-v2/pacote/continuar.py --raiz /tmp/haila-parser-v2/original --saida /tmp/haila-parser-v2/saida --extra 16
