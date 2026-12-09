#!/usr/bin/env bash
set -euo pipefail
cd "$HOME/HAILA"
pacote="$PWD/HAILA_completar_11"
fonte="$PWD/runtime/haila-questoes-100-v1"
saida="$PWD/runtime/haila-questoes-100-complemento-v2"
exec 9>"$PWD/runtime/haila-gerar-e-avaliar.lock"
flock -n 9 || { echo 'Outra campanha deste fluxo está ativa.';exit 2; }
python3 "$pacote/completar.py" --fonte "$fonte" --nucleos "$PWD/runtime/haila-pareado/nucleos" --saida "$saida" --preparar
docker exec haila-local-backend-1 mkdir -p /tmp/haila-completar11/pacote /tmp/haila-completar11/fonte /tmp/haila-completar11/saida
docker cp "$pacote/." haila-local-backend-1:/tmp/haila-completar11/pacote/
docker cp "$PWD/runtime/haila-pareado/nucleos" haila-local-backend-1:/tmp/haila-completar11/
for modelo in qwen smollm3; do
 docker cp "$fonte/$modelo" haila-local-backend-1:/tmp/haila-completar11/fonte/
done
docker cp "$saida/." haila-local-backend-1:/tmp/haila-completar11/saida/
backup() { docker cp haila-local-backend-1:/tmp/haila-completar11/saida/. "$saida/"; }
parar() {
 docker exec -i haila-local-backend-1 python - <<'PY'
import os,signal,time
from pathlib import Path
script=b'/tmp/haila-completar11/pacote/completar.py'
pids=[]
for p in Path('/proc').glob('[0-9]*/cmdline'):
 try:
  if script in p.read_bytes().split(b'\0'):
   pid=int(p.parent.name);os.kill(pid,signal.SIGTERM);pids.append(pid)
 except OSError:pass
for _ in range(50):
 if not any(Path('/proc',str(pid)).exists() for pid in pids):break
 time.sleep(.2)
print('Interrupção solicitada somente à campanha completar11.')
PY
 exit 130
}
trap backup EXIT
trap parar INT TERM
docker exec -i -w /app/backend -e PYTHONPATH=/app/backend haila-local-backend-1 python -u /tmp/haila-completar11/pacote/completar.py --fonte /tmp/haila-completar11/fonte --nucleos /tmp/haila-completar11/nucleos --saida /tmp/haila-completar11/saida
