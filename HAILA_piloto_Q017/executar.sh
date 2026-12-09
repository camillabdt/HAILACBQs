#!/usr/bin/env bash
set -euo pipefail
cd "$HOME/HAILA"
exec 9>"$PWD/runtime/haila-gerar-e-avaliar.lock"
flock -n 9 || { echo 'Outra campanha deste fluxo está ativa.';exit 2; }
saida="$PWD/runtime/haila-piloto-Q017-v1"
mkdir -p "$saida"
docker exec haila-local-backend-1 mkdir -p /tmp/haila-piloto017/pacote /tmp/haila-piloto017/saida
docker cp HAILA_piloto_Q017/. haila-local-backend-1:/tmp/haila-piloto017/pacote/
docker cp runtime/haila-questoes-recuperadas-v3/smollm3/Q017.json haila-local-backend-1:/tmp/haila-piloto017/registro.json
docker cp runtime/haila-pareado/nucleos/Q017.json haila-local-backend-1:/tmp/haila-piloto017/nucleo.json
docker cp "$saida/." haila-local-backend-1:/tmp/haila-piloto017/saida/
backup() { docker cp haila-local-backend-1:/tmp/haila-piloto017/saida/. "$saida/"; }
parar() {
 docker exec -i haila-local-backend-1 python - <<'STOP'
from pathlib import Path
import os,signal,time
for p in Path('/proc').glob('[0-9]*/cmdline'):
 try:
  if b'/tmp/haila-piloto017/pacote/piloto.py' in p.read_bytes().split(b'\0'):
   os.kill(int(p.parent.name),signal.SIGINT)
 except OSError:pass
time.sleep(1)
STOP
 exit 130
}
trap backup EXIT
trap parar INT TERM
docker exec -i -w /app/backend -e PYTHONPATH=/app/backend haila-local-backend-1 python -u /tmp/haila-piloto017/pacote/piloto.py --registro /tmp/haila-piloto017/registro.json --nucleo /tmp/haila-piloto017/nucleo.json --saida /tmp/haila-piloto017/saida
