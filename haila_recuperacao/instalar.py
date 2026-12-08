from pathlib import Path
import hashlib,shutil,datetime,sys
root=Path.cwd(); here=Path(__file__).resolve().parent
target=root/'backend/haila/orchestrator.py'
expected='8ce8fa0e160886ea9d795301a95cd92e1b9a3bd866a298d86a2b9a294a028f53'
if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest()!=expected:
 raise SystemExit('Código atual diferente do diagnóstico. Nada alterado; solicite atualização do pacote.')
helper=root/'backend/haila/haila_fallback.py'
if helper.exists(): raise SystemExit('Arquivo de recuperação já existe. Nada alterado.')
backup=root/'runtime'/'backup-recuperacao'/datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f');backup.mkdir(parents=True)
shutil.copy2(target,backup/'orchestrator.py');shutil.copy2(here/'orchestrator.py',target);shutil.copy2(here/'haila_fallback.py',helper)
print('Instalado. Backup:',backup)
print('Reinicie o backend/Docker. Teste uma nova questão; acompanhe fallback_llm em DISTRACTOR_BATCH.')
