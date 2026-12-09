"""Geração apenas das oito pendentes, sem avaliação JEV."""
import json,sys,os,fcntl,argparse,time,random,re,shutil,hashlib
from pathlib import Path
import motor as m
import util
IDS=('Q008','Q017','Q020','Q040','Q068','Q070','Q086','Q100')
TASKS={
'Q008':'Escreva oito afirmações curtas e diferentes sobre garantias de atomicidade, bloqueio e compensação nos protocolos de transação 2PC e SAGA. Uma afirmação por linha.',
'Q017':'Liste oito nomes diferentes de algoritmos de busca e exploração de grafos. Um nome por linha, sem combinar algoritmos e sem explicações.',
'Q020':'Liste oito mecanismos ou protocolos diferentes de coordenação de transações em sistemas distribuídos. Um nome por linha.',
'Q040':'Liste oito alterações diferentes em componentes de um sistema de memória virtual com paginação e TLB. Uma alteração curta por linha.',
'Q068':'Liste oito mecanismos ou protocolos diferentes de coordenação e confirmação de transações distribuídas. Um nome por linha.',
'Q070':'Liste oito etapas ou atividades diferentes de processamento de uma linguagem por um compilador. Um nome por linha.',
'Q086':'Liste oito classificações diferentes de requisitos de software. Uma classificação por linha. Não combine rótulos com a palavra e.',
'Q100':'Escreva oito afirmações curtas e diferentes sobre as funções da TLB e as operações realizadas em um TLB miss. Uma afirmação por linha.'}
def canon(s):
 s=util.key(s)
 for x in ('buscaemprofundidadedfs','buscaemprofundidade','depthfirstsearch','dfs'):
  if s==x:return 'dfs'
 for x in ('buscaemlargurabfs','buscaporlargurabfs','buscaemlargura','buscaporlargura','breadthfirstsearch','bfs'):
  if s==x:return 'bfs'
 return s
def parse(raw):
 try:
  obj=json.loads(raw);v=obj.get('distratores',obj.get('alternativas',obj.get('itens',[]))) if isinstance(obj,dict) else obj
  if isinstance(v,str):return [v]
  if isinstance(v,list):return [x.strip() for x in v if isinstance(x,str) and x.strip()]
 except ValueError:pass
 recovered=util.extract(raw)
 if recovered:return recovered
 if raw.lstrip().startswith(('{','[')):return []
 return [s for line in raw.splitlines() if (s:=re.sub(r'^\s*(?:[-*•]|\d+[.)])\s*','',line).strip()) and len(s)<600]
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--fonte',type=Path,required=True);ap.add_argument('--nucleos',type=Path,required=True);ap.add_argument('--saida',type=Path,required=True);a=ap.parse_args()
 if a.saida.resolve()==a.fonte.resolve():raise ValueError('Use outra pasta')
 a.saida.mkdir(parents=True,exist_ok=True)
 with Path('/tmp/haila-slm-campaign-global.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  for p in Path('/proc').glob('[0-9]*/cmdline'):
   if p.parent.name==str(os.getpid()):continue
   try:parts=p.read_bytes().split(b'\0')
   except OSError:continue
   if any(x.endswith((b'/continuar.py',b'/campanha.py',b'/completar.py',b'/piloto.py',b'/gerar.py')) for x in parts):raise RuntimeError('Outra campanha ativa')
  manifest={}
  for arm in ('qwen','smollm3'):
   for p in sorted((a.fonte/arm).glob('Q*.json')):
    rel=p.relative_to(a.fonte);manifest[str(rel)]=m.digest(p.read_bytes())
  if len(manifest)!=200:raise ValueError('Esperados200 registros')
  mp=a.saida/'origem_8.json'
  if mp.exists() and m.load(mp)!=manifest:raise ValueError('Fonte mudou')
  m.save(mp,manifest)
  for rel in manifest:
   dst=a.saida/rel;dst.parent.mkdir(exist_ok=True)
   if not dst.exists():shutil.copyfile(a.fonte/rel,dst)
  import haila,importlib
  overlay='/opt/haila-overlay'
  if Path(overlay).is_dir():
   if overlay in haila.__path__:haila.__path__.remove(overlay)
   haila.__path__.insert(0,overlay);importlib.reload(importlib.import_module('haila.smollm3_cpu'))
  api=m.api_and_models('smollm3');gen=api['gen'];gen._load()
  if gen.device!='cpu-llamacpp':raise ValueError('Requer CPU llama.cpp')
  config={'protocol':'categoria-8-v1','model':gen.model,'runner_sha256':m.digest(Path(__file__).read_bytes()),'adapter_sha256':m.digest((api['path']/'adapter_model.safetensors').read_bytes()),'manifest':gen._cpu.manifest,'temperature':.85,'top_p':.95,'repeat_penalty':1.15,'lora_scale':1.0,'max_tokens':320,'calls_per_case':2,'tasks':TASKS}
  cp=a.saida/'protocolo_8.json'
  if cp.exists() and m.load(cp)!=config:raise ValueError('Configuração mudou')
  m.save(cp,config);request=gen._cpu.request
  def varied(path,data=None):
   if path=='/completion':
    data=dict(data);data.update(temperature=.85,top_p=.95,repeat_penalty=1.15)
    if data.get('lora')!=[{'id':0,'scale':1.0}]:raise RuntimeError('LoRA desligado')
   return request(path,data)
  gen._cpu.request=varied
  try:
   for cid in IDS:
    p=a.saida/'smollm3'/f'{cid}.json';r=m.load(p)
    if 'question'in r:continue
    fp=a.nucleos/f'{cid}.json'
    if m.digest(fp.read_bytes())!=r['input_sha256']:raise ValueError('Núcleo mudou')
    f=m.load(fp);stem=f['stem'];gold=stem['resposta_correta'];r.setdefault('category_batches',[])
    while len(r['category_batches'])<2 and 'question'not in r:
     n=len(r['category_batches'])+1;msg=[{'role':'system','content':'/system_override /no_think\nResponda em português, apenas com a lista solicitada. Sem introdução ou conclusão.'},{'role':'user','content':TASKS[cid]}]
     print(cid,f'gerando {n}/2',flush=True);started=time.perf_counter();raw,trace=gen._cpu.complete(msg,320,6000+int(cid[1:])*2+n,True)
     seen={canon(d['texto']) for d in r['pool']}|{canon(gold)};added=[]
     for s in parse(raw):
      if not canon(s) or canon(s) in seen:continue
      seen.add(canon(s));r['pool'].append({'texto':s,'origem':{'categoria_8_v1':n}});added.append(s)
     r['category_batches'].append({'messages':msg,'raw':raw,'trace':trace,'sampling_overrides':{k:config[k] for k in ('temperature','top_p','repeat_penalty')},'seconds':round(time.perf_counter()-started,4),'added':added})
     if len(r['pool'])>=4:
      alts=[(gold,None)]+[(d['texto'],i) for i,d in enumerate(r['pool'][:4])];random.Random(cid).shuffle(alts)
      r['question']={'exame':f['specification'].get('exame','ENADE'),'enunciado':stem['enunciado'],'alternativas':[x[0] for x in alts],'correta':next(i for i,x in enumerate(alts) if x[1]is None),'explicacao':stem['explicacao'],'rastreio_distratores':[{'indice_final':i,'distrator_origem':x[1]} for i,x in enumerate(alts) if x[1]is not None]};r['completion_protocol']='categoria-8-v1';r.pop('judgment',None)
     m.save(p,r);print(cid,'MONTADA' if 'question'in r else f'pendente: pool={len(r["pool"])}/4',flush=True)
  finally:
   result={};bank={}
   for arm in ('qwen','smollm3'):
    rs=[m.load(p) for p in sorted((a.saida/arm).glob('Q*.json'))];result[arm]={'montadas':sum('question'in r for r in rs),'pendentes':[r['case_id'] for r in rs if 'question'not in r]};bank[arm]=[{'case_id':r['case_id'],'question':r['question']} for r in rs if 'question'in r]
   m.save(a.saida/'resumo_8.json',result);m.save(a.saida/'banco_questoes.json',bank);print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)
if __name__=='__main__':main()
