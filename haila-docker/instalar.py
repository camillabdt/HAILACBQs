#!/usr/bin/env python3
"""Valida os arquivos locais e configura apenas o Compose."""
import argparse,os,shutil,sys
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--project',type=Path,default=Path(__file__).resolve().parent.parent);a=p.parse_args();root=a.project.resolve()
required=['backend/haila/api.py','frontend/server.py','frontend/public/studio.html','backend/fontes_rag.jsonl','.env']
missing=[n for n in required if not (root/n).is_file()]
if missing:raise SystemExit('Arquivos ausentes: '+', '.join(missing))
for name in ['runtime','dados']:(root/name).mkdir(exist_ok=True)
cache=Path(os.getenv('HF_HOME',str(Path.home()/'.cache/huggingface'))).expanduser().resolve();cache.mkdir(parents=True,exist_ok=True)
# .env do projeto e o banco não são alterados.
local=root/'haila-docker/local.env'
if not local.exists():local.write_text(f'HAILA_HOST_PROJECT_ROOT={root}\nHAILA_UID={os.getuid()}\nHAILA_GID={os.getgid()}\nHAILA_HF_CACHE={cache}\n');local.chmod(0o600)
print('Configuração Docker pronta. .env, banco e modelos preservados.')
if not shutil.which('docker'):print('Docker ainda não encontrado. Instale Docker Engine e o plugin Compose para Ubuntu antes de iniciar.')
print('SmolLM3:', 'convertido' if (root/'models/smollm3-cpu/manifesto.json').is_file() else 'ainda não convertido')
print('Use: bash haila-docker/iniciar.sh smollm3 ou bash haila-docker/iniciar.sh qwen')
