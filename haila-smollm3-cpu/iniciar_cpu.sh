#!/usr/bin/env bash
set -euo pipefail
CPU_PROJECT="${HAILA_PROJECT_DIR:-$HOME/HAILA}"
cd "$CPU_PROJECT"
python3 - <<'PY'
from pathlib import Path
import json,socket
p=Path('models/smollm3-cpu/manifesto.json');m=json.loads(p.read_text())
s=socket.socket()
try:s.bind(('127.0.0.1',8089))
except OSError:raise SystemExit('A porta 8089 já está ocupada. Não iniciaremos outro servidor.')
finally:s.close()
info=dict((l.split(':')[0],l.split(':')[1].strip()) for l in Path('/proc/meminfo').read_text().splitlines())
if int(info['MemAvailable'].split()[0])*1024<4*1024**3:raise SystemExit('Libere memória antes de iniciar. Recomendamos ao menos 4 GiB disponíveis, fechando o backend Qwen e aplicativos pesados.')
PY
CPU_SERVER="$(python3 -c 'import json; print(json.load(open("models/smollm3-cpu/manifesto.json"))["server"])')"
CPU_ALIAS="$(python3 -c 'import json; print("haila-smollm3-"+json.load(open("models/smollm3-cpu/manifesto.json"))["base_gguf_sha256"][:12])')"
mkdir -p runtime
exec "$CPU_SERVER" -m "$PWD/models/smollm3-cpu/base-Q4_K_M.gguf" --lora "$PWD/models/smollm3-cpu/adapter-F16.gguf" --lora-init-without-apply --host 127.0.0.1 --port 8089 --alias "$CPU_ALIAS" -c 4096 -np 1 -t 4 -tb 4 -ngl 0 --no-warmup 2>&1 | tee runtime/smollm3-cpu-server.log
