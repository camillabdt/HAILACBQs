"""Instalador com verificação da versão recebida e backup, sem tocar pesos/.env."""
from pathlib import Path
import hashlib,json,re,shutil,sys,time
root=Path.cwd(); pacote=Path(__file__).resolve().parent
if not (root/'backend/haila').is_dir():raise SystemExit('Execute a partir de ~/HAILA.')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
mapa=json.loads((pacote/'arquivos.json').read_text())
pendentes=[]
for nome,checks in mapa.items():
    dest=root/nome;src=pacote/'payload'/nome
    if sha(src)!=checks['depois']:raise SystemExit('Pacote alterado: '+nome)
    if not dest.exists() or sha(dest) not in {checks['antes'],checks['depois']}:
        raise SystemExit('Arquivo local mudou desde o diagnóstico. Nada aplicado: '+nome)
    if sha(dest)!=checks['depois']:pendentes.append((dest,src))
runner=root/'comparar_slms_100_v2.py';src=pacote/'payload'/runner.name
if runner.exists() and runner.read_bytes()!=src.read_bytes():raise SystemExit('Executor v2 local diferente; nada aplicado.')
compose=root/'haila-docker/compose.yml';texto=compose.read_text()
settings={'HAILA_JEV_ENABLED':'0','HAILA_DISTRACTOR_QUALITY_GATE':'0','HAILA_LOCAL_SEMANTIC_GATE':'0'}
for k,v in settings.items():
    pattern=rf'^      {k}:.*$'
    if re.search(pattern,texto,re.M):texto=re.sub(pattern,f'      {k}: "{v}"',texto,flags=re.M)
    else:
        alvo='      HAILA_DOCKER: "1"\n'
        if texto.count(alvo)!=1:raise SystemExit('Compose inesperado; nada aplicado.')
        texto=texto.replace(alvo,alvo+f'      {k}: "{v}"\n',1)
backup=root/'runtime/comparacao-v2-backups'/str(time.time_ns())
backup.mkdir(parents=True)
for dest,src in pendentes:
    b=backup/dest.relative_to(root);b.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(dest,b)
    shutil.copy2(src,dest)
shutil.copy2(compose,backup/'compose.yml');compose.write_text(texto)
shutil.copy2(pacote/'payload/comparar_slms_100_v2.py',runner)
print('Instalado. Backup:',backup)
print('Política comum: JEV e auditor semântico desligados; filtros estruturais preservados.')
print('Reinicie: bash haila-docker/iniciar.sh smollm3')
print('Piloto: python3 -u comparar_slms_100_v2.py smollm3 --limite 3')
