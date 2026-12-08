#!/usr/bin/env bash
# Inicia ou retoma a campanha completa após verificar que o piloto foi executado.
# Uso: cd ~/HAILA && bash ~/Downloads/HAILA_executar_100.sh
set -euo pipefail

if [[ $# -gt 1 || ( $# -eq 1 && "${1:-}" != "--verificar" ) ]]; then
  echo 'Uso: bash HAILA_executar_100.sh [--verificar]' >&2
  exit 2
fi

raiz="$(pwd -P)"
pasta="$raiz/runtime/haila-pareado"
if [[ ! -f "$pasta/campanha.py" || ! -f haila-docker/iniciar.sh ]]; then
  echo 'Execute em ~/HAILA com o pacote da campanha já extraído.' >&2
  exit 2
fi

exec 9>"$pasta/alternar-modelos.lock"
flock -n 9 || { echo 'Outra execução desta campanha está ativa.' >&2; exit 2; }

python3 - "$pasta/campanha.py" <<'PY'
import runpy
import sys
from pathlib import Path

script = Path(sys.argv[1])
app = runpy.run_path(str(script))
inputs = app["cases"]()
pilot = script.parent / "resultados" / "piloto"
messages = []
for arm in app["ARMS"]:
    count = approved = 0
    for cid in sorted(app["PILOT"]):
        path = pilot / arm / f"{cid}.json"
        if not path.is_file():
            raise SystemExit(f"Falta o piloto de {arm} {cid}.")
        record = app["load"](path)
        if (record.get("backend") != arm or record.get("case_id") != cid
            or record.get("input_sha256") != inputs[cid][0]):
            raise SystemExit(f"Registro do piloto não corresponde ao núcleo: {arm} {cid}.")
        if record.get("status") not in app["DONE"]:
            raise SystemExit(f"O piloto de {arm} {cid} está pendente: {record.get('status')}.")
        if not record.get("judgments"):
            raise SystemExit(f"O piloto de {arm} {cid} não registrou avaliação JEV.")
        count += len(record["judgments"])
        approved += record["status"] == "aprovada_jev"
    messages.append(f"{arm}: piloto técnico concluído, {count} avaliações JEV, {approved}/3 aprovações.")
print(f"{len(inputs)} núcleos conferidos por SHA-256.")
print(*messages, sep="\n")
PY

if [[ "${1:-}" == "--verificar" ]]; then
  exit 0
fi

for modelo in qwen smollm3; do
  bash haila-docker/iniciar.sh "$modelo"
  docker exec -w /app/backend -e PYTHONPATH=/app/backend haila-local-backend-1 \
    python -u /app/runtime/haila-pareado/campanha.py run --phase completo --arm "$modelo"
done
printf 'Resultados: %s\n' "$pasta/resultados/completo"
