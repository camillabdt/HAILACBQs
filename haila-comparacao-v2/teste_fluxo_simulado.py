import tempfile,shutil,json,subprocess,os
from pathlib import Path
src=Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as td:
 root=Path(td)
 for n in ['backend/haila/smollm3.py','backend/haila/orchestrator.py']:
  p=root/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src/'originais'/n,p)
 p=root/'haila-docker/compose.yml';p.parent.mkdir();p.write_text('services:\n  backend:\n    environment:\n      HAILA_DOCKER: "1"\n      HAILA_JEV_ENABLED: "0"\n')
 for _ in range(2):subprocess.run(['python3',str(src/'instalar.py')],cwd=root,check=True,capture_output=True)
 assert 'HAILA_LOCAL_SEMANTIC_GATE: "0"' in p.read_text()
 print('Instalador: aplicação e repetição idempotente OK')
 # Alteração local desconhecida deve bloquear antes de sobrescrever.
 q=root/'backend/haila/smollm3.py';original=q.read_text();q.write_text(original+'\n# local\n')
 r=subprocess.run(['python3',str(src/'instalar.py')],cwd=root,capture_output=True)
 assert r.returncode and q.read_text().endswith('# local\n');q.write_text(original)
 print('Instalador: proteção de alteração local OK')
 for n in ['backend/haila/generator.py','backend/haila/hybrid.py','haila-docker/overlay/smollm3_cpu.py','haila-docker/compose.smollm3.yml','backend/fontes_rag.jsonl']:
  p=root/n;p.parent.mkdir(parents=True,exist_ok=True);p.touch()
 fake='''
import json
from pathlib import Path
class Failure(Exception):
 status=409

def cases_100():return [{'case_id':f'Q{i:03d}','area':'A'} for i in range(1,101)]
def payload_for(c):return {'tema':'T','solicitante_id':'X'}
def http_json(method,path,payload=None,timeout=30):
 if path=='/health':return {'slm_backend':'smollm3','slm_configured':True,'slm_adapter_loaded':True,'local_semantic_distractor_gate':False}
 if path=='/settings/jev':return {'enabled':False}
 if path=='/requests':return {'id':payload['solicitante_id']}
 rid=path.split('/')[2];f=Path(rid+'.state')
 if method=='POST':
  if rid.endswith('Q002'):
   f.write_text('GENERATION_FAILED');raise Failure('SLM local ficou sem progresso')
  f.write_text('GENERATION_COMPLETED');return {'state':'GENERATION_COMPLETED'}
 return {'request':{'state':f.read_text() if f.exists() else 'REQUESTED'}}
'''
 (root/'experimento_100_haila_jev_pareado.py').write_text(fake)
 bindir=root/'bin';bindir.mkdir();docker=bindir/'docker';docker.write_text('#!/usr/bin/env python3\nimport sys\nif sys.argv[1]=="exec":exec(sys.argv[-1])\nelse:print("sha256:test")\n');docker.chmod(0o755)
 env={**os.environ,'PATH':str(bindir)+':'+os.environ['PATH'],'HAILA_JEV_ENABLED':'0','HAILA_DISTRACTOR_QUALITY_GATE':'0','HAILA_LOCAL_SEMANTIC_GATE':'0'}
 for limite in [2,3]:
  r=subprocess.run(['python3','comparar_slms_100_v2.py','smollm3','--limite',str(limite),'--delay','0'],cwd=root,env=env,capture_output=True,text=True)
  assert r.returncode==0,(r.stdout,r.stderr)
 d=root/'evaluation/results/comparacao-slms-100-v2/smollm3'
 assert json.loads((d/'Q002.json').read_text())['estado']=='GENERATION_FAILED'
 assert len(json.loads((d/'Q001.json').read_text())['tentativas'])==1
 assert (d/'Q003.json').is_file()
 print('Executor: falha terminal preservada, continuação e retomada sem duplicar OK')
 # Simula resposta perdida: histórico já terminal, flag local incompleta.
 p=d/'Q003.json';data=json.loads(p.read_text());data['finalizado']=False;p.write_text(json.dumps(data))
 r=subprocess.run(['python3','comparar_slms_100_v2.py','smollm3','--limite','3','--delay','0'],cwd=root,env=env,capture_output=True,text=True)
 assert r.returncode==0,r.stderr
 data=json.loads(p.read_text());assert data['recuperado_sem_regenerar'] and len(data['tentativas'])==1
 print('Executor: recuperação de resposta perdida sem POST adicional OK')
