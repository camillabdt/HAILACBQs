"""Completa apenas questões ausentes, com o mesmo Smol+LoRA e prompt novo registrado."""
import argparse,copy,hashlib,json,os,sys,fcntl,signal,time,shutil,unicodedata,re
from pathlib import Path
import motor as m

def key(s):
 return re.sub(r'\W+','', ''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if not unicodedata.combining(c)))
def messages(stem,pool):
 return [
 {'role':'system','content':'/system_override /no_think\nVocê produz alternativas de questões de Computação em português. Responda somente JSON: {"distratores":["uma alternativa nova"]}. Não reescreva o enunciado ou o gabarito. Não forneça explicações fora do JSON.'},
 {'role':'user','content':json.dumps({'enunciado':stem.enunciado,'gabarito':stem.resposta_correta,'explicacao_do_gabarito':stem.explicacao,'alternativas_ja_usadas':[d['texto'] for d in pool], 'tarefa':'Produza uma única alternativa incorreta nova, plausível e da mesma categoria de resposta pedida pelo enunciado. Use outro conceito técnico reconhecido; não concatene opções anteriores, não invente siglas e não repita as opções já usadas ou o gabarito. Se a resposta é um nome, escreva outro nome. Se é uma explicação, escreva uma frase curta com uma hipótese diferente. Retorne somente o JSON solicitado.'},ensure_ascii=False)}]
def parse(raw):
 obj=json.loads(raw)
 if not isinstance(obj,dict):raise ValueError('objeto esperado')
 ds=obj.get('distratores')
 if ds is None and isinstance(obj.get('distrator'),str):ds=[obj['distrator']]
 if not isinstance(ds,list):raise ValueError('lista esperada')
 return [x.strip() for x in ds if isinstance(x,str) and x.strip()]
def absorb(r,ds,gold,attempt):
 seen={key(d['texto']) for d in r['pool']}|{key(gold)};added=[];excluded=[]
 for text in ds:
  k=key(text)
  if not k or k in seen:excluded.append({'texto':text,'motivo':'repeticao_ou_copia_literal_gabarito'});continue
  seen.add(k);r['pool'].append({'texto':text,'origem':{'complemento_v2':attempt}});added.append(text)
 return added,excluded

def assemble(f,pool):
 import random
 stem=f['stem'];alts=[(stem['resposta_correta'],None)]+[(d['texto'],i) for i,d in enumerate(pool[:4])]
 random.Random(f['case_id']).shuffle(alts)
 return {'exame':f['specification'].get('exame','ENADE'),'enunciado':stem['enunciado'],'alternativas':[v[0] for v in alts],'correta':next(i for i,v in enumerate(alts) if v[1] is None),'explicacao':stem['explicacao'],'rastreio_distratores':[{'indice_final':i,'distrator_origem':v[1]} for i,v in enumerate(alts) if v[1] is not None]}
def summary(out):
 result={}
 for arm in ('qwen','smollm3'):
  rs=[m.load(p) for p in sorted((out/arm).glob('Q*.json'))]
  result[arm]={'registros':len(rs),'questoes_montadas':sum('question'in r for r in rs),'pendentes':[r['case_id'] for r in rs if 'question'not in r]}
 m.save(out/'resumo_complemento.json',result);print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)
 if all(x['questoes_montadas']==100 for x in result.values()):
  m.save(out/'banco_200.json',{arm:[m.load(p)['question'] for p in sorted((out/arm).glob('Q*.json'))] for arm in ('qwen','smollm3')});print('BANCO FECHADO: 100 Qwen + 100 Smol. Qualidade ainda será avaliada.',flush=True)

def prepare(source,out):
 rows=[]
 for arm in ('qwen','smollm3'):
  for p in sorted((source/arm).glob('Q*.json')):
   r=m.load(p)
   if r['backend']!=arm or r['case_id']!=p.stem:raise ValueError('ID/modelo incompatível')
   if arm=='qwen' and 'question'not in r:raise ValueError('Qwen incompleto')
   rows.append({'path':str(p.relative_to(source)),'sha256':m.digest(p.read_bytes())})
 if len(rows)!=200:raise ValueError('Esperados 200 registros de origem')
 manifest={'source_records':rows,'protocol':'uma-alternativa-por-chamada-v2'}
 out.mkdir(parents=True,exist_ok=True);mp=out/'origem_complemento.json'
 if mp.exists() and m.load(mp)!=manifest:raise ValueError('Fonte mudou: use outra pasta')
 m.save(mp,manifest)
 for row in rows:
  src=source/row['path'];dst=out/row['path'];dst.parent.mkdir(exist_ok=True)
  if not dst.exists():shutil.copyfile(src,dst)
 return manifest

def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--fonte',type=Path,required=True);ap.add_argument('--nucleos',type=Path,required=True);ap.add_argument('--saida',type=Path,required=True);ap.add_argument('--preparar',action='store_true');ap.add_argument('--tentativas',type=int,default=6);a=ap.parse_args()
 if not 1<=a.tentativas<=12:ap.error('tentativas entre 1 e 12')
 if a.saida.resolve()==a.fonte.resolve() or a.fonte.resolve() in a.saida.resolve().parents:ap.error('Use outra pasta')
 prepare(a.fonte,a.saida);summary(a.saida)
 if a.preparar:return
 with Path('/tmp/haila-slm-campaign-global.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  for p in Path('/proc').glob('[0-9]*/cmdline'):
   if p.parent.name==str(os.getpid()):continue
   try:parts=p.read_bytes().split(b'\0')
   except OSError:continue
   if any(x.endswith((b'/continuar.py',b'/campanha.py',b'/completar.py')) for x in parts):raise RuntimeError('Outra campanha ativa: encerre antes')
  import haila,importlib
  overlay='/opt/haila-overlay'
  if Path(overlay).is_dir():
   if overlay in haila.__path__:haila.__path__.remove(overlay)
   haila.__path__.insert(0,overlay);importlib.reload(importlib.import_module('haila.smollm3_cpu'))
  api=m.api_and_models('smollm3');gen=api['gen'];gen._load()
  if getattr(gen,'device','')!='cpu-llamacpp':raise RuntimeError('Este pacote requer SmolLM3 CPU/llamacpp já configurado')
  code=m.digest(Path(__file__).read_bytes())
  config={'slm':gen.model,'adapter_sha256':m.digest((api['path']/'adapter_model.safetensors').read_bytes()),'runner_sha256':code,'modules':{n:m.digest(Path(v.__file__).read_bytes()) for n,v in sys.modules.copy().items() if n.startswith('haila.') and getattr(v,'__file__',None) and Path(v.__file__).is_file()},'max_tokens':320,'use_lora':True,'tentativas_totais_complemento':a.tentativas}
  cp=a.saida/'configuracao_complemento.json'
  if cp.exists() and m.load(cp)!=config:raise RuntimeError('Configuração mudou: use outra saída')
  m.save(cp,config)
  def interrupted(*args):raise KeyboardInterrupt
  signal.signal(signal.SIGTERM,interrupted)
  try:
   for p in sorted((a.saida/'smollm3').glob('Q*.json')):
    r=m.load(p)
    if 'question'in r:continue
    f=m.load(a.nucleos/f'{r["case_id"]}.json')
    if m.digest((a.nucleos/f'{r["case_id"]}.json').read_bytes())!=r['input_sha256']:raise ValueError('Núcleo mudou')
    stem=api['NucleoQuestao'](**f['stem']);r.setdefault('supplement_batches',[])
    while len(r['pool'])<4 and len(r['supplement_batches'])<a.tentativas:
     n=len(r['supplement_batches'])+1;msg=messages(stem,r['pool']);started=time.perf_counter()
     print(f'{r["case_id"]}: solicitando alternativa nova {n}/{a.tentativas}; faltam {4-len(r["pool"])}',flush=True)
     try:raw,trace=gen._cpu.complete(msg,320,1000+n,True)
     except Exception as e:
      r.setdefault('supplement_errors',[]).append({'type':type(e).__name__,'seconds':round(time.perf_counter()-started,4)});m.save(p,r);raise
     b={'messages':msg,'prompt_sha256':m.digest(json.dumps(msg,ensure_ascii=False).encode()),'raw':raw,'trace':trace,'seconds':round(time.perf_counter()-started,4),'ordinal':1000+n}
     try:b['added'],b['excluded']=absorb(r,parse(raw),stem.resposta_correta,n)
     except ValueError:b['parse_error']=True
     r['supplement_batches'].append(b)
     if len(r['pool'])>=4:
      r['question']=assemble(f,r['pool']);r['completion_protocol']='uma-alternativa-por-chamada-v2'
      # Nenhum julgamento antigo é reutilizado para uma questão recém montada.
      r.pop('judgment',None)
     m.save(p,r);print(f'{r["case_id"]}: pool={len(r["pool"])}/4'+(' — questão montada' if 'question'in r else ''),flush=True)
  finally:summary(a.saida)
if __name__=='__main__':main()
