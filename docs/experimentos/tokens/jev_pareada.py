"""Uso: python jev_pareada.py runtime/haila-pareado/resultados/completo"""
import json
import sys
from pathlib import Path

base = Path(sys.argv[1])
if not base.is_dir():
    raise SystemExit(f'Pasta não encontrada: {base}')
summary = {}
for model in ('qwen', 'smollm3'):
    files = sorted((base / model).glob('Q[0-9][0-9][0-9].json'))
    rows = [json.loads(p.read_text(encoding='utf8')) for p in files]
    total = count = ti = to = 0
    for r in rows:
        for judgment in r['judgments']:
            total += 1
            usage = judgment.get('usage') or {}
            i, o = usage.get('input_tokens'), usage.get('output_tokens')
            if all(type(n) is int and n >= 0 for n in (i,o)):
                count += 1
                ti += i
                to += o
    summary[model] = dict(casos=len(rows), avaliacoes=total, avaliacoes_com_tokens=count,
                          entrada=ti if count else None, saida=to if count else None)
if not all(summary[m]['casos'] for m in summary):
    raise SystemExit('São necessários os JSONs por questão nas pastas qwen e smollm3.')
print(json.dumps(summary, indent=2, ensure_ascii=False))
