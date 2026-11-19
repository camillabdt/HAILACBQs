"""Registra configuração e código sem capturar .env ou segredos."""
import argparse,datetime,hashlib,json,subprocess
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('modelo',choices=['qwen','smollm3']);a=p.parse_args();root=Path(__file__).resolve().parent.parent
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ');out=root/'runtime/docker'/('sessao-'+stamp+'.json');hashes={}
for folder in ['backend/haila','haila-docker']:
 for f in sorted((root/folder).rglob('*.py')):hashes[str(f.relative_to(root))]=hashlib.sha256(f.read_bytes()).hexdigest()
images={}
for tag in ['haila-backend:cpu-v1','haila-frontend:cpu-v1']+(['haila-smollm3:cpu-v1'] if a.modelo=='smollm3' else []):
 r=subprocess.run(['docker','image','inspect','--format','{{.Id}}',tag],capture_output=True,text=True)
 if r.returncode==0:images[tag]=r.stdout.strip()
record={'modelo_selecionado':a.modelo,'data_utc':stamp,'hashes_codigo':hashes,'imagens':images,'limite':'Registro de inicialização. A origem real dos candidatos deve ser consultada na rastreabilidade de cada questão.'}
if a.modelo=='smollm3':record['modelo_cpu']=json.loads((root/'models/smollm3-cpu/manifesto.json').read_text())
out.write_text(json.dumps(record,ensure_ascii=False,indent=2));print('Configuração registrada:',out)
