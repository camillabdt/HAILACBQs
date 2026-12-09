import sys,json,tempfile,shutil,hashlib
from pathlib import Path
from types import SimpleNamespace
import completar as c
stem=SimpleNamespace(enunciado='Enunciado',resposta_correta='Correta',explicacao='Explicação')
r={'pool':[{'texto':'Uma'}]}
added,excluded=c.absorb(r,c.parse('{"distratores":["Uma","Nova","Correta"]}'),'Correta',1)
assert added==['Nova'] and len(excluded)==2
msg=c.messages(stem,r['pool']);assert json.loads(msg[1]['content'])['enunciado']=='Enunciado'
f={'case_id':'Q001','stem':{'enunciado':'E','resposta_correta':'C','explicacao':'X'},'specification':{}}
q=c.assemble(f,[{'texto':str(i)} for i in range(4)])
assert len(q['alternativas'])==5 and q['alternativas'][q['correta']]=='C'
with tempfile.TemporaryDirectory() as t:
 source=Path(t)/'source';out=Path(t)/'out'
 for arm in ('qwen','smollm3'):
  (source/arm).mkdir(parents=True)
  for i in range(1,101):
   d={'backend':arm,'case_id':f'Q{i:03}'}
   if arm=='qwen' or i<=89:d['question']=q
   (source/arm/f'Q{i:03}.json').write_text(json.dumps(d))
 c.prepare(source,out);c.prepare(source,out)
 assert all(p.read_bytes()==(out/p.relative_to(source)).read_bytes() for p in source.glob('*/*.json'))
print('OK: repetições/gabarito excluídos; prompt preserva núcleo; montagem de cinco opções; cópia dos 200 registros intacta e retomável. Sem chamadas de modelos/JEV.')
