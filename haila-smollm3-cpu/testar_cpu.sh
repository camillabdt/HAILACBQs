#!/usr/bin/env bash
set -euo pipefail
cd "${HAILA_PROJECT_DIR:-$HOME/HAILA}"
export HAILA_SMOLLM3_ENGINE=llamacpp
export USE_TF=0
export TRANSFORMERS_NO_TF=1
PYTHONPATH=backend .venv/bin/python - <<'PY'
from types import SimpleNamespace
from pathlib import Path
import json
from haila.smollm3 import SmolLM3DistractorGenerator
root=Path.cwd()
g=SmolLM3DistractorGenerator('HuggingFaceTB/SmolLM3-3B',root/'adapters/smollm3-haila-v3');g._load()
n=SimpleNamespace(enunciado='Uma fila utiliza a política FIFO. Em que ordem os elementos são removidos?',resposta_correta='Na mesma ordem em que foram inseridos.',explicacao='FIFO remove primeiro o elemento inserido primeiro.')
raw,trace=g._amostra(n,1)
try:
 obj=json.loads(raw);ds=obj.get('distratores');ok=isinstance(ds,list) and len(ds)==4 and all(isinstance(x,str) and x.strip() for x in ds)
except (ValueError,AttributeError):ok=False
result={'raw_schema_ok':ok,'resposta':raw,'rastro':trace,'semantica':'nao_avaliada'}
p=root/'runtime/smollm3-cpu-smoke.json';p.write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(raw);print('Registro:',p)
if not ok:raise SystemExit('Servidor respondeu, mas o schema ainda falhou. Não ativado. Envie o registro para diagnóstico.')
print('Servidor e LoRA acessíveis. Formato JSON validado. Conteúdo ainda exige avaliação.')
PY
