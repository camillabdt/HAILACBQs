#!/usr/bin/env bash
set -euo pipefail
cd "$HOME/HAILA"
exec 9>"$PWD/runtime/haila-gerar-e-avaliar.lock"
flock -n 9 || { echo 'Outra campanha está ativa.';exit 2; }
saida="$PWD/runtime/haila-banco-200-v4"
mkdir -p "$saida"
docker exec haila-local-backend-1 mkdir -p /tmp/haila-gerar8/pacote /tmp/haila-gerar8/fonte /tmp/haila-gerar8/saida
docker cp HAILA_gerar_8/. haila-local-backend-1:/tmp/haila-gerar8/pacote/
for modelo in qwen smollm3; do
 docker cp "runtime/haila-questoes-recuperadas-v3/$modelo" haila-local-backend-1:/tmp/haila-gerar8/fonte/
done
docker cp runtime/haila-pareado/nucleos haila-local-backend-1:/tmp/haila-gerar8/
docker cp "$saida/." haila-local-backend-1:/tmp/haila-gerar8/saida/
backup() { docker cp haila-local-backend-1:/tmp/haila-gerar8/saida/. "$saida/"; }
parar() {
 docker exec -i haila-local-backend-1 python - <<'PY'
import os,signal,time
from pathlib import Path
for p in Path('/proc').glob('[0-9]*/cmdline'):
 try:
  if b'/tmp/haila-gerar8/pacote/gerar.py' in p.read_bytes().split(b'\0'):os.kill(int(p.parent.name),signal.SIGINT)
 except OSError:pass
time.sleep(1)
PY
 exit 130
}
trap backup EXIT
trap parar INT TERM
docker exec -i -w /app/backend -e PYTHONPATH=/app/backend haila-local-backend-1 python -u /tmp/haila-gerar8/pacote/gerar.py --fonte /tmp/haila-gerar8/fonte --nucleos /tmp/haila-gerar8/nucleos --saida /tmp/haila-gerar8/saida
