import hashlib,json,time,shutil
from pathlib import Path
package=Path(__file__).resolve().parent
root=Path.cwd()
manifest=json.loads((package/'manifesto.json').read_text())
for name,digest in manifest['compatibilidade'].items():
 p=root/name
 if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=digest:
  raise SystemExit(f'Arquivo diferente da versão analisada: {name}. Nada alterado. Envie a versão atual para adaptar.')
for name,digest in manifest['payload'].items():
 p=package/'payload'/name
 if hashlib.sha256(p.read_bytes()).hexdigest()!=digest:raise SystemExit('Pacote alterado; nada instalado.')
 target=root/name
 if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() not in {digest, manifest.get('versoes_anteriores',{}).get(name)}:
  raise SystemExit(f'Já existe outra versão de {name}. Nada alterado.')
backup=root/'runtime/rag-slm-backups'/str(time.time_ns());backup.mkdir(parents=True)
for name in manifest['payload']:
 target=root/name
 if target.exists():
  b=backup/name;b.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(target,b)
 target.parent.mkdir(parents=True,exist_ok=True)
 tmp=target.with_name(target.name+'.rag-install.tmp');tmp.write_bytes((package/'payload'/name).read_bytes());tmp.replace(target)
print('Experimento instalado. Backup:',backup)
print('API, corpus original, configurações e resultados anteriores preservados.')
print('Piloto: bash haila-rag-slm/executar.sh --limit 3')
print('Não é necessário reiniciar os contêineres. SmolLM3 e JEV precisam estar acessíveis no backend.')
