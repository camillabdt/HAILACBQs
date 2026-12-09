"""Recupera somente valores completos no campo distratores de respostas salvas."""
import argparse,json,re,unicodedata,shutil,hashlib,random
from pathlib import Path
D=json.JSONDecoder()
def key(s):return re.sub(r'\W+','', ''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if not unicodedata.combining(c)))
def extract(raw):
 match=re.search(r'"distratores"\s*:',raw)
 if not match:return []
 try:v,_=D.raw_decode(raw[match.end():].lstrip())
 except ValueError:return []
 return [v] if isinstance(v,str) else [s for s in v if isinstance(s,str)] if isinstance(v,list) else []
def save(p,r):
 tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(r,ensure_ascii=False,indent=2));tmp.replace(p)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def run(source,nuclei,out):
 if out.resolve()==source.resolve() or source.resolve() in out.resolve().parents:raise ValueError('Saída deve ser outra pasta')
 sources=sorted(source.glob('*/Q*.json'))
 if len(sources)!=200:raise ValueError('Esperados 200 registros')
 manifest={str(p.relative_to(source)):digest(p) for p in sources};out.mkdir(parents=True,exist_ok=True)
 mp=out/'origem_recuperacao.json'
 if mp.exists() and json.loads(mp.read_text())!=manifest:raise ValueError('Fonte mudou; use outra saída')
 save(mp,manifest);recovered=[]
 for p in sources:
  dst=out/p.relative_to(source);dst.parent.mkdir(exist_ok=True)
  if not dst.exists():shutil.copyfile(p,dst)
  r=json.loads(dst.read_text())
  if 'question'in r:continue
  fp=nuclei/(r['case_id']+'.json')
  if digest(fp)!=r['input_sha256']:raise ValueError('Núcleo divergente')
  f=json.loads(fp.read_text());stem=f['stem'];gold=stem['resposta_correta'];seen={key(d['texto']) for d in r['pool']}|{key(gold)}
  for i,b in enumerate(r.get('supplement_batches',[])):
   for s in extract(b.get('raw','')):
    if not s.strip() or key(s) in seen:continue
    seen.add(key(s));r['pool'].append({'texto':s.strip(),'origem':{'recuperacao_offline':'valor_completo_distratores','supplement_batch':i+1}})
  if len(r['pool'])>=4:
   alts=[(gold,None)]+[(d['texto'],i) for i,d in enumerate(r['pool'][:4])];random.Random(r['case_id']).shuffle(alts)
   r['question']={'exame':f['specification'].get('exame','ENADE'),'enunciado':stem['enunciado'],'alternativas':[d[0] for d in alts],'correta':next(i for i,d in enumerate(alts) if d[1]is None),'explicacao':stem['explicacao'],'rastreio_distratores':[{'indice_final':i,'distrator_origem':d[1]} for i,d in enumerate(alts) if d[1]is not None]}
   r['completion_protocol']='recuperacao-offline-campo-distratores-v1';r.pop('judgment',None);recovered.append(r['case_id'])
  save(dst,r)
 summary={'recuperadas_nesta_execucao':recovered,'modelos':{}}
 for arm in ('qwen','smollm3'):
  rs=[json.loads(p.read_text()) for p in sorted((out/arm).glob('Q*.json'))]
  summary['modelos'][arm]={'montadas':sum('question'in r for r in rs),'pendentes':[r['case_id'] for r in rs if 'question'not in r]}
 save(out/'resumo_recuperacao.json',summary);print(json.dumps(summary,ensure_ascii=False,indent=2))
if __name__=='__main__':
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--fonte',type=Path,required=True);ap.add_argument('--nucleos',type=Path,required=True);ap.add_argument('--saida',type=Path,required=True);a=ap.parse_args();run(a.fonte,a.nucleos,a.saida)
