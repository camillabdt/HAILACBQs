from pathlib import Path
from datetime import datetime
import hashlib, shutil
root=Path.cwd(); source=Path(__file__).resolve().parent/'jev_repair_experiment.py'; dest=root/'backend/haila/jev_repair_experiment.py'
expected='098b1351646f190194a29bbbf68884d49703fdc44376bd9bb2e6e075a078e15b'
if not dest.is_file() or hashlib.sha256(dest.read_bytes()).hexdigest()!=expected:
 raise SystemExit('Arquivo atual diferente da versão analisada. Nada alterado.')
backup=root/'runtime/jev-nucleo-backups'/datetime.now().strftime('%Y%m%d-%H%M%S-%f');backup.mkdir(parents=True)
shutil.copy2(dest,backup/'jev_repair_experiment.py');shutil.copy2(source,dest)
print('Instalado. Backup:',backup)
