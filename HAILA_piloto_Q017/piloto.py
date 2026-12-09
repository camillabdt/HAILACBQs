"""Piloto Q017: gerar nomes de algoritmos com Smol+LoRA, sem JEV."""
import argparse,json,hashlib,re,unicodedata,time,sys,fcntl,random
from pathlib import Path
import motor as m

def key(s):return re.sub(r'\W+','', ''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if not unicodedata.combining(c)))
def candidates(raw):
 try:
  obj=json.loads(raw)
  value=obj.get('distratores',obj.get('algoritmos',[])) if isinstance(obj,dict) else obj
  if isinstance(value,str):return [value]
  if isinstance(value,list):return [s for s in value if isinstance(s,str)]
 except ValueError:pass
 if raw.lstrip().startswith(('{','[')):return []
 result=[]
 for line in raw.splitlines():
  line=re.sub(r'^\s*(?:[-*•]|\d+[.)])\s*','',line).strip()
  if line and len(line)<=100 and len(line.split())<=12 and not any(c in line for c in '{}[]:'):result.append(line)
 return result

def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--registro',type=Path,required=True);ap.add_argument('--nucleo',type=Path,required=True);ap.add_argument('--saida',type=Path,required=True);a=ap.parse_args()
 source=m.load(a.registro);f=m.load(a.nucleo)
 if source['case_id']!='Q017' or source['backend']!='smollm3' or f['case_id']!='Q017':raise ValueError('Este piloto é exclusivamente Q017 Smol')
 if m.digest(a.nucleo.read_bytes())!=source['input_sha256']:raise ValueError('Núcleo divergente')
 a.saida.mkdir(parents=True,exist_ok=True)
 with Path('/tmp/haila-slm-campaign-global.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  import os
  for p in Path('/proc').glob('[0-9]*/cmdline'):
   if p.parent.name==str(os.getpid()):continue
   try:parts=p.read_bytes().split(b'\0')
   except OSError:continue
   if any(x.endswith((b'/continuar.py',b'/campanha.py',b'/completar.py',b'/piloto.py')) for x in parts):raise RuntimeError('Outra campanha ativa')
  target=a.saida/'Q017.json';source_sha=m.digest(a.registro.read_bytes())
  config={'protocol':'piloto-categoria-algoritmos-v1','source_sha256':source_sha,'runner_sha256':m.digest(Path(__file__).read_bytes()),'sampling':{'temperature':.85,'top_p':.95,'repeat_penalty':1.15},'lora_scale':1.0,'max_tokens':192,'max_calls':2}
  mp=a.saida/'protocolo.json'
  if mp.exists() and m.load(mp)!=config:raise ValueError('Protocolo mudou')
  m.save(mp,config)
  r=m.load(target) if target.exists() else {**source,'pilot_batches':[],'pilot_source_sha256':source_sha}
  if r.get('pilot_source_sha256')!=source_sha:raise ValueError('Fonte mudou')
  if 'question'in r:print('Questão do piloto já montada; nenhuma chamada repetida.');return
  import haila,importlib
  overlay='/opt/haila-overlay'
  if Path(overlay).is_dir():
   if overlay in haila.__path__:haila.__path__.remove(overlay)
   haila.__path__.insert(0,overlay);importlib.reload(importlib.import_module('haila.smollm3_cpu'))
  api=m.api_and_models('smollm3');gen=api['gen'];gen._load()
  if gen.device!='cpu-llamacpp':raise ValueError('Requer CPU llama.cpp')
  observed={'slm':gen.model,'adapter_sha256':m.digest((api['path']/'adapter_model.safetensors').read_bytes()),'manifest':gen._cpu.manifest}
  obs=a.saida/'modelo.json'
  if obs.exists() and m.load(obs)!=observed:raise ValueError('Modelo/manifesto mudou')
  m.save(obs,observed)
  request=gen._cpu.request
  def diversified(path,data=None):
   if path=='/completion':
    data=dict(data);data.update(config['sampling'])
    if data.get('lora')!=[{'id':0,'scale':1.0}]:raise RuntimeError('LoRA não está ativo')
   return request(path,data)
  gen._cpu.request=diversified
  gold=f['stem']['resposta_correta']
  while len(r['pool'])<4 and len(r['pilot_batches'])<2:
   n=len(r['pilot_batches'])+1
   # Elicitação por categoria: sem fornecer nomes de alternativas ao modelo.
   msg=[{'role':'system','content':'/system_override /no_think\nVocê responde a solicitações técnicas em português de forma curta.'},{'role':'user','content':'Liste oito nomes diferentes de algoritmos de busca ou exploração de grafos. Escreva apenas um nome por linha, sem definições, sem repetir nomes e sem combinar dois algoritmos na mesma linha.'}]
   print(f'Q017: chamada curta {n}/2, Smol+LoRA ativo.',flush=True);started=time.perf_counter()
   raw,trace=gen._cpu.complete(msg,192,5000+n,True)
   seen={key(d['texto']) for d in r['pool']}|{key(gold)};added=[]
   for s in candidates(raw):
    s=s.strip()
    if not key(s) or key(s) in seen:continue
    seen.add(key(s));added.append(s);r['pool'].append({'texto':s,'origem':{'piloto_categoria_v1':n}})
   r['pilot_batches'].append({'messages':msg,'raw':raw,'trace':trace,'sampling_overrides':config['sampling'],'seconds':round(time.perf_counter()-started,4),'added':added})
   if len(r['pool'])>=4:
    stem=f['stem'];alts=[(gold,None)]+[(d['texto'],i) for i,d in enumerate(r['pool'][:4])];random.Random('Q017').shuffle(alts)
    r['question']={'enunciado':stem['enunciado'],'alternativas':[x[0] for x in alts],'correta':next(i for i,x in enumerate(alts) if x[1]is None),'explicacao':stem['explicacao'],'exame':f['specification'].get('exame','ENADE'),'rastreio_distratores':[{'indice_final':i,'distrator_origem':x[1]} for i,x in enumerate(alts) if x[1]is not None]};r['completion_protocol']=config['protocol'];r.pop('judgment',None)
   m.save(target,r);print('Saída bruta:',raw,flush=True);print('Novos candidatos:',added,flush=True)
  m.save(a.saida/'resumo.json',{'case_id':'Q017','montada':'question'in r,'pool':len(r['pool']),'chamadas':len(r['pilot_batches']),'jev_executado':False,'nota':'Novidade textual, não qualidade semântica. Protocolo experimental diferente; não substitui arquivos originais.'})
  if 'question'in r:print(json.dumps(r['question'],ensure_ascii=False,indent=2),flush=True)
  else:print('Piloto não completou Q017. Não ampliar para os oito casos.',flush=True)
if __name__=='__main__':main()
