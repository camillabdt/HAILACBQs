from pathlib import Path
import hashlib, json, os, shutil, time
root=Path.cwd(); package=Path(__file__).resolve().parent
expected=json.loads((package/'arquivos.json').read_text())
for name,sha in expected.items():
 path=root/name
 if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=sha:
  raise SystemExit(f'Arquivo ausente ou diferente: {name}. Nenhuma alteração foi aplicada.')
backup=root/'runtime'/'correcao-estudio-jev-backups'/str(time.time_ns())
for name in expected:
 dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,dest)
changed=[]
try:
 for name in expected:
  target=root/name;tmp=target.with_name(target.name+'.haila-tmp')
  shutil.copy2(package/'payload'/name,tmp);os.replace(tmp,target);changed.append(name)
except Exception:
 for name in changed:shutil.copy2(backup/name,root/name)
 raise
print('Instalado. Backup:',backup)
print('A recuperação por LLM registra a origem e pode consumir cota Groq.')
print('Reinicie: bash haila-docker/iniciar.sh smollm3')
