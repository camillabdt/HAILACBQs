#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 - "$@" <<'PY'
import fcntl
from pathlib import Path
import subprocess
import sys

handles = []
for path in [Path('evaluation/results/comparacao-slms-100-v2/campanha.lock'),
             Path('runtime/jev-repair-tests/experimento.lock'),
             Path('runtime/rag-slm-tests/experimento.lock')]:
    if 'evaluation' in path.parts and not path.parent.exists():
        continue
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open('a')
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit('Campanha ou outro teste em execução. Aguarde a conclusão ou pausa antes do experimento.')
    handles.append(handle)
command = ['docker','exec','-i','haila-local-backend-1','python','-u','-m',
           'haila.rag_slm_experiment',*sys.argv[1:]]
try:
    raise SystemExit(subprocess.call(command))
except KeyboardInterrupt:
    print('Cliente interrompido. Confira os arquivos e processos do teste antes de repetir.')
    raise SystemExit(130)
PY
