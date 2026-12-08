from pathlib import Path
import hashlib,json,os,shutil,time
root=Path.cwd(); pkg=Path(__file__).resolve().parent
expected=json.loads((pkg/'arquivos.json').read_text())
for name,sha in expected.items():
 path=root/name
 if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=sha:
  raise SystemExit(f'Arquivo ausente ou diferente da versão analisada: {name}. Nada alterado.')
backup=root/'runtime'/'jev-conjunto-backups'/str(time.time_ns())
for name in expected:
 out=backup/name;out.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,out)
changed=[]
try:
 for name in expected:
  path=root/name;tmp=path.with_name(path.name+'.tmp-haila');shutil.copy2(pkg/'payload'/name,tmp);os.replace(tmp,path);changed.append(name)
except Exception:
 for name in changed:shutil.copy2(backup/name,root/name)
 raise
print('Instalado. Backup:',backup)
print('Reinicie: bash haila-docker/iniciar.sh smollm3')
