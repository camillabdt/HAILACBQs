#!/usr/bin/env python3
"""Instala backend com backup. A ativação exige teste registrado."""
import argparse,ast,datetime,hashlib,json,os,re,shutil,uuid
from pathlib import Path
from base_instalador import patches
P=Path(__file__).resolve().parent
KEYS={'HAILA_SLM_BACKEND':'smollm3','HAILA_SLM_BASE_MODEL':'HuggingFaceTB/SmolLM3-3B','HAILA_SLM_ADAPTER_PATH':'adapters/smollm3-haila-v3','HAILA_SMOLLM3_ENGINE':'llamacpp','HAILA_SMOLLM3_CPU_URL':'http://127.0.0.1:8089'}
def sha(b):return hashlib.sha256(b).hexdigest()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--project',type=Path,default=Path.home()/'HAILA');ap.add_argument('--activate',action='store_true');ap.add_argument('--restore-qwen',action='store_true');a=ap.parse_args();root=a.project.expanduser().resolve()
 changes={}
 if a.restore_qwen:
  values={'HAILA_SLM_BACKEND':'qwen','HAILA_SLM_BASE_MODEL':'Qwen/Qwen2.5-1.5B-Instruct','HAILA_SLM_ADAPTER_PATH':'adapters/qwen-distratores-enade-poscomp','HAILA_SMOLLM3_ENGINE':'transformers'}
 elif a.activate:
  stamp=json.loads((root/'runtime/smollm3-cpu-smoke.json').read_text());manifest=json.loads((root/'models/smollm3-cpu/manifesto.json').read_text())
  if not stamp.get('raw_schema_ok') or stamp.get('rastro',{}).get('adapter_gguf_sha256')!=manifest['adapter_gguf_sha256'] or stamp.get('rastro',{}).get('base_gguf_sha256')!=manifest['base_gguf_sha256']:raise SystemExit('Execute testar_cpu.sh antes de ativar. Nenhum .env foi alterado.')
  values=KEYS
 else:
  values=None;changes=patches(root)
  allowed=json.loads((P/'carregadores_conhecidos.json').read_text())
  for src in (P/'payload').glob('*.py'):
   dest=root/'backend/haila'/src.name;data=src.read_bytes()
   if dest.exists() and dest.read_bytes()!=data:
    if src.name!='smollm3.py' or sha(dest.read_bytes()) not in allowed:raise SystemExit('Arquivo local divergente preservado: '+str(dest))
   ast.parse(data.decode());changes[str(dest.relative_to(root))]=data
  for src in (P/'adapter').iterdir():
   if src.is_file():
    rel=Path('adapters/smollm3-haila-v3')/src.name;dest=root/rel
    if dest.exists() and dest.read_bytes()!=src.read_bytes():raise SystemExit('Adapter local diferente, preservado: '+str(dest))
    changes[str(rel)]=src.read_bytes()
 if values:
  env=root/'.env';s=env.read_text() if env.exists() else ''
  for key in values:s=re.sub(r'^\s*(?:export\s+)?'+re.escape(key)+r'\s*=.*(?:\n|$)','',s,flags=re.M)
  changes['.env']=(s.rstrip()+'\n\n'+''.join(f'{k}={v}\n' for k,v in values.items())).encode()
 changes={n:b for n,b in changes.items() if not (root/n).exists() or (root/n).read_bytes()!=b}
 if not changes:print('Já instalado.');return
 backup=root/'runtime/smollm3-cpu-backups'/(datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6]);backup.mkdir(parents=True);os.chmod(backup,0o700)
 state={}
 for n,b in changes.items():
  dest=root/n;old=dest.exists();state[n]={'existia':old,'sha_instalado':sha(b)}
  if old:
   p=backup/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(dest,p)
 (backup/'state.json').write_text(json.dumps(state,indent=2));done=[]
 try:
  for n,b in changes.items():
   dest=root/n;dest.parent.mkdir(parents=True,exist_ok=True);tmp=dest.with_name(dest.name+'.cpu-tmp');tmp.write_bytes(b);os.chmod(tmp,0o600 if n=='.env' else 0o644);tmp.replace(dest);done.append(n)
 except Exception:
  for n in reversed(done):
   if state[n]['existia']:shutil.copy2(backup/n,root/n)
   else:(root/n).unlink(missing_ok=True)
  raise
 print('Backup:',backup)
 print('Configuração alterada. Reinicie o backend.' if values else 'Backend CPU instalado. Qwen e configuração ativa preservados.')
if __name__=='__main__':main()
