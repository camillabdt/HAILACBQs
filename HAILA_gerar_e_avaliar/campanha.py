"""Monta saídas já existentes e gera apenas os candidatos ausentes. Avaliação separada."""
import argparse,hashlib,json,re,unicodedata,random,time,fcntl,os
from pathlib import Path
import motor as m

def key(s):
 return re.sub(r'\W+','', ''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if not unicodedata.combining(c)))
def add(pool,text,origin,gold):
 if isinstance(text,str) and text.strip() and key(text) and key(text)!=key(gold) and key(text) not in {key(x['texto']) for x in pool}:
  pool.append({'texto':text.strip(),'origem':origin})
def harvest(r,gold):
 pool=[]
 for i,b in enumerate(r.get('batches',[])):
  for j,t in enumerate(b.get('provenance',{}).get('rastros_smollm3',[])):
   try:o=json.loads(t.get('resposta_bruta',''))
   except (ValueError,TypeError):continue
   ds=o.get('distratores',[]) if isinstance(o,dict) else []
   if not isinstance(ds,list):continue
   for d in ds:add(pool,d if isinstance(d,str) else d.get('texto') if isinstance(d,dict) else None,{'lote_original':i+1,'amostra':j+1},gold)
 for d in r.get('pool',[]):add(pool,d.get('texto'),{'campo':'pool_original'},gold)
 for d in r.get('rejected',[]):add(pool,d.get('text'),{'campo':'rejected_original'},gold)
 return pool

def assemble(f,pool):
 stem=f['stem'];alts=[(stem['resposta_correta'],None)]+[(d['texto'],i) for i,d in enumerate(pool[:4])]
 random.Random(f['case_id']).shuffle(alts)
 return {'exame':f['specification'].get('exame','ENADE'),'enunciado':stem['enunciado'],'alternativas':[x[0] for x in alts],'correta':next(i for i,x in enumerate(alts) if x[1] is None),'explicacao':stem['explicacao'],'rastreio_distratores':[{'indice_final':i,'distrator_origem':x[1]} for i,x in enumerate(alts) if x[1] is not None]}
def summary(out):
 result={}
 for arm in ('qwen','smollm3'):
  rs=[m.load(p) for p in (out/arm).glob('Q*.json')]
  result[arm]={'registros':len(rs),'questoes_montadas':sum('question'in r for r in rs),'pendentes':[r['case_id'] for r in rs if 'question'not in r],'avaliadas_jev':sum(bool(r.get('judgment')) for r in rs)}
 m.save(out/'resumo.json',result);print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)

def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--raiz',type=Path,required=True);ap.add_argument('--saida',type=Path,required=True);ap.add_argument('--gerar',action='store_true');ap.add_argument('--avaliar',action='store_true');ap.add_argument('--max-lotes',type=int,default=4);a=ap.parse_args()
 if not 1<=a.max_lotes<=16:ap.error('--max-lotes entre 1 e 16')
 root=a.raiz.resolve();out=a.saida.resolve()
 if out==root or root in out.parents:ap.error('Saída deve ficar fora da campanha original')
 out.mkdir(parents=True,exist_ok=True);inputs=m.cases(root)
 with (out/'execucao.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  for arm in ('qwen','smollm3'):
   (out/arm).mkdir(exist_ok=True)
   for cid,(sha,f) in inputs.items():
    src=root/'resultados/completo'/arm/f'{cid}.json';raw=src.read_bytes();orig=m.load(src);dst=out/arm/f'{cid}.json'
    if orig['input_sha256']!=sha or orig['backend']!=arm:raise ValueError(f'Entrada incompatível {arm} {cid}')
    if dst.exists():
     r=m.load(dst)
     if r['source_sha256']!=m.digest(raw):raise ValueError('Fonte mudou')
     continue
    r={'case_id':cid,'backend':arm,'input_sha256':sha,'source_sha256':m.digest(raw),'protocol':'montar-depois-avaliar-v1','original_protocol':orig['protocol'],'pool':[],'new_batches':[],'original_flags':orig.get('stem_flags',[]),'original_rejected':orig.get('rejected',[])}
    if orig.get('judgments'):
     r['question']=orig['judgments'][0]['question'];r['judgment']=orig['judgments'][0];r['origin']='primeiro_item_original'
    else:
     r['pool']=harvest(orig,f['stem']['resposta_correta']);r['origin']='respostas_brutas_originais_sem_bloqueio_qualidade'
     if len(r['pool'])>=4:r['question']=assemble(f,r['pool'])
    m.save(dst,r)
  summary(out)
  if not (a.gerar or a.avaliar):return
  # Trava comum às novas execuções e conferência de campanhas antigas ativas.
  with Path('/tmp/haila-slm-campaign-global.lock').open('a') as global_lock:
   fcntl.flock(global_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
   for p in Path('/proc').glob('[0-9]*/cmdline'):
    if p.parent.name==str(os.getpid()):continue
    try:parts=p.read_bytes().split(b'\0')
    except OSError:continue
    if any(x.endswith(b'/continuar.py') or x.endswith(b'/campanha.py') for x in parts):raise RuntimeError('Outra campanha ativa; encerre antes de iniciar.')
   import haila,importlib,sys
   overlay='/opt/haila-overlay'
   if Path(overlay).is_dir():
    if overlay in haila.__path__:haila.__path__.remove(overlay)
    haila.__path__.insert(0,overlay);importlib.reload(importlib.import_module('haila.smollm3_cpu'))
   api=m.api_and_models('smollm3');gen=api['gen'];judge=api['judge']
   # Registra configuração atual, sem alegar igualdade com protocolo antigo.
   observed={'slm':gen.model,'judge':judge.model,'code_sha256':{n:m.digest(Path(v.__file__).read_bytes()) for n,v in sys.modules.copy().items() if n.startswith('haila.') and getattr(v,'__file__',None) and Path(v.__file__).is_file()},'adapter_sha256':m.digest((api['path']/'adapter_model.safetensors').read_bytes()),'runner_sha256':m.digest(Path(__file__).read_bytes())}
   manifest=out/'configuracao_nova.json'
   if manifest.exists() and m.load(manifest)!=observed:raise RuntimeError('Configuração mudou; use outra saída.')
   m.save(manifest,observed)
   if a.gerar:gen._load()
   try:
    for cid,(sha,f) in inputs.items():
     dst=out/'smollm3'/f'{cid}.json';r=m.load(dst);stem=api['NucleoQuestao'](**f['stem']);gold=stem.resposta_correta
     while a.gerar and 'question'not in r and len(r['new_batches'])<a.max_lotes:
      ordinal=8+len(r['new_batches']);api['seed_batch'](stem,sha,ordinal);started=time.perf_counter()
      # Preserva o prompt original; lê a resposta bruta antes do filtro de qualidade.
      raw,trace=gen._amostra(stem,ordinal+1,[d['texto'] for d in r['pool']][-6:]);trace['resposta_bruta']=raw
      batch={'seconds':round(time.perf_counter()-started,4),'trace':trace,'accepted_new':0}
      before=len(r['pool'])
      try:
       obj=json.loads(raw);ds=obj.get('distratores') if isinstance(obj,dict) else None
       if not isinstance(ds,list):raise ValueError('schema_invalido')
       for d in ds:add(r['pool'],d if isinstance(d,str) else d.get('texto') if isinstance(d,dict) else None,{'novo_lote':len(r['new_batches'])+1},gold)
      except ValueError:batch['erro']='json_ou_schema_invalido'
      batch['accepted_new']=len(r['pool'])-before;r['new_batches'].append(batch)
      if len(r['pool'])>=4:r['question']=assemble(f,r['pool'])
      m.save(dst,r);print(f'{cid}: lote novo {len(r["new_batches"])}/{a.max_lotes}; candidatos distintos={len(r["pool"])}/4',flush=True)
     if a.avaliar and 'question'in r and not r.get('judgment'):
      q=r['question'];ds=[api['DistratorGerado'](d['texto'],'','') for d in r['pool'][:4]]
      r['deterministic_flags']=[v.to_dict() for v in api['avaliar_distratores'](stem,ds)+api['avaliar_item'](q)];m.save(dst,r)
      r['judgment']=m.record_eval(judge,api['judge_checks'],f,q);m.save(dst,r);print(cid,'avaliada; aprovação não exigida para salvar',flush=True)
   finally:summary(out)
if __name__=='__main__':main()
