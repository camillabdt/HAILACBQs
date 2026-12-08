from pathlib import Path
import hashlib, shutil, datetime
root=Path.cwd(); folder=Path(__file__).resolve().parent
api=root/'backend/haila/api.py'; experiment=root/'backend/haila/jev_repair_experiment.py'; compose=root/'haila-docker/compose.yml'
expected_api='dd1ecb16eb9b753a1048fba509f0c80f57f7a20d51f1ddb9b87c1c7136e6e58d'; expected_exp='098b1351646f190194a29bbbf68884d49703fdc44376bd9bb2e6e075a078e15b'
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
if digest(api)!=expected_api or digest(experiment)!=expected_exp: raise SystemExit('Arquivos diferentes dos diagnosticados; nenhuma alteração realizada.')
text=compose.read_text(encoding='utf-8'); anchor='      HAILA_JEV_ENABLED: "1"\n'
if text.count(anchor)!=1 or 'HAILA_JEV_REPAIR_ENABLED:' in text: raise SystemExit('Configuração do JEV diferente do esperado; nenhuma alteração realizada.')
new=text.replace(anchor,anchor+'      HAILA_JEV_REPAIR_ENABLED: "1"\n      HAILA_JEV_REPAIR_THRESHOLD: "0.8"\n      HAILA_JEV_REPAIR_MAX: "2"\n',1)
backup=root/'runtime/jev-reparo-backups'/datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f');backup.mkdir(parents=True)
shutil.copy2(api,backup/'api.py');shutil.copy2(compose,backup/'compose.yml')
try:
 shutil.copy2(folder/'api.py',api);compose.write_text(new,encoding='utf-8')
except Exception:
 shutil.copy2(backup/'api.py',api);shutil.copy2(backup/'compose.yml',compose);raise
print('Instalado. Backup:',backup)
print('Reinicie o Docker para aplicar e teste uma nova solicitação.')
