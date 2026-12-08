"""Campanha HAILA: 100 especificações por configuração, sem auditor semântico/JEV.
Não é um ensaio isolado dos modelos nem validação semântica das questões.
"""
import argparse, fcntl, hashlib, json, os, subprocess, time
from pathlib import Path
import experimento_100_haila_jev_pareado as exp

POLICY = {'HAILA_JEV_ENABLED':'0','HAILA_DISTRACTOR_QUALITY_GATE':'0',
          'HAILA_LOCAL_SEMANTIC_GATE':'0'}
TERMINAL = {'GENERATION_COMPLETED','GENERATION_FAILED'}

def salvar(path, obj):
    tmp=path.with_suffix(path.suffix+'.tmp')
    with tmp.open('w',encoding='utf-8') as f:
        json.dump(obj,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
    tmp.replace(path)

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def ambiente():
    # Apenas campos selecionados; nunca exporta chaves nem o .env.
    keys=list(POLICY)+['HAILA_USE_CURATED_MEMORY','HAILA_USE_DETERMINISTIC_DISTRACTOR_RULES','HAILA_DISTRACTOR_MEMORY_DATASET',
      'HAILA_INCREMENTAL_MAX_NO_PROGRESS','HAILA_DISTRACTOR_BANK_MAX',
      'HAILA_SLM_TEMPERATURE','HAILA_SLM_TOP_P','HAILA_SLM_REPETITION_PENALTY',
      'HAILA_SLM_NO_REPEAT_NGRAM_SIZE','HAILA_SLM_MAX_INPUT_TOKENS',
      'HAILA_SMOLLM3_ENGINE','HAILA_SMOLLM3_MAX_NEW_TOKENS','HAILA_SMOLLM3_MAX_AMOSTRAS']
    code='import os,json; print(json.dumps({k:os.getenv(k) for k in '+repr(keys)+'}))'
    return json.loads(subprocess.check_output(
        ['docker','exec','haila-local-backend-1','python','-c',code],text=True))

def verificar(modelo):
    h=exp.http_json('GET','/health',timeout=30)
    if h.get('local_semantic_distractor_gate') is not False:raise SystemExit('Health ainda indica auditor semântico ativo.')
    if not h.get('slm_configured') or not h.get('slm_adapter_loaded'):raise SystemExit('Adapter não configurado.')
    if h.get('slm_backend')!=modelo:raise SystemExit('Modelo ativo diferente do solicitado.')
    if exp.http_json('GET','/settings/jev',timeout=30).get('enabled'):
        raise SystemExit('JEV deve estar desligado.')
    env=ambiente()
    if any(env.get(k)!=v for k,v in POLICY.items()):
        raise SystemExit('Política v2 ausente. Execute instalar.py e reinicie pelo iniciar.sh.')
    return h,env

def snapshot(root,modelo,health,env):
    nomes=['backend/haila/smollm3.py','backend/haila/orchestrator.py',
      'backend/haila/generator.py','backend/haila/hybrid.py',
      'haila-docker/overlay/smollm3_cpu.py','haila-docker/compose.yml',
      'haila-docker/compose.'+modelo+'.yml','comparar_slms_100_v2.py',
      'experimento_100_haila_jev_pareado.py','backend/fontes_rag.jsonl']
    dataset=env.get('HAILA_DISTRACTOR_MEMORY_DATASET')
    if dataset:
        d=Path(dataset)
        if str(d).startswith('/app/'):d=root/d.relative_to('/app')
        elif not d.is_absolute():d=root/'backend'/d
        if d.is_file():nomes.append(str(d.resolve()))
    adapter=Path(str(health.get('slm_adapter_path') or ''))
    if str(adapter).startswith('/app/'):
        adapter=root/adapter.relative_to('/app')
    for n in ['adapter_config.json','adapter_model.safetensors','haila_inferencia.json']:
        p=adapter/n
        if p.is_file():nomes.append(str(p.resolve()))
    hashes={n:sha(root/n) for n in nomes}
    images=subprocess.check_output(['docker','inspect','--format','{{.Image}}',
       'haila-local-backend-1'],text=True).strip()
    frozen={'policy':'v2-structural-only','modelo':modelo,'hashes':hashes,
            'ambiente_selecionado':env,'backend_image_id':images}
    return frozen

def estado(h):return (h.get('request') or {}).get('state')

def main():
    ap=argparse.ArgumentParser();ap.add_argument('modelo',choices=['qwen','smollm3'])
    ap.add_argument('--limite',type=int,default=100);ap.add_argument('--delay',type=float,default=45)
    a=ap.parse_args()
    if not 1<=a.limite<=100 or a.delay<0:raise SystemExit('Parâmetros inválidos.')
    root=Path(__file__).resolve().parent
    pasta=root/'evaluation/results/comparacao-slms-100-v2';pasta.mkdir(parents=True,exist_ok=True)
    lock=(pasta/'campanha.lock').open('a')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise SystemExit('Outra campanha v2 já está rodando.')
    health,env=verificar(a.modelo)
    casos=[{'case_id':c['case_id'],'area':c['area'],'payload':exp.payload_for(c)} for c in exp.cases_100()]
    for c in casos:c['payload']['solicitante_id']='comparacao-v2-'+a.modelo+'-'+c['case_id']
    # Solicitante identifica o braço; conteúdo pedagógico é idêntico.
    pedagogico=[{**c,'payload':{k:v for k,v in c['payload'].items() if k!='solicitante_id'}} for c in casos]
    matriz=pasta/'matriz.json'
    if matriz.exists() and json.loads(matriz.read_text())!=pedagogico:raise SystemExit('Matriz mudou; interrompido.')
    if not matriz.exists():salvar(matriz,pedagogico)
    comum={k:health.get(k) for k in ['distractor_memory','distractor_rules','generation_pipeline','red_flags','jev_enabled','local_semantic_distractor_gate']}
    comum['codigo_e_corpus']={n:sha(root/n) for n in ['backend/haila/generator.py','backend/haila/hybrid.py','backend/haila/orchestrator.py','backend/fontes_rag.jsonl','experimento_100_haila_jev_pareado.py']}
    cp=pasta/'politica_comum.json'
    if cp.exists() and json.loads(cp.read_text())!=comum:raise SystemExit('Política comum diverge entre configurações.')
    if not cp.exists():salvar(cp,comum)
    destino=pasta/a.modelo;destino.mkdir(exist_ok=True)
    congelado=snapshot(root,a.modelo,health,env);mp=destino/'configuracao.json'
    if mp.exists() and json.loads(mp.read_text())!=congelado:
        raise SystemExit('Código/configuração mudou desde o início. Não misture execuções; crie outra campanha.')
    if not mp.exists():salvar(mp,congelado)
    salvar(destino/f'health-{time.time_ns()}.json',health)
    print('Modelo:',a.modelo,'| Saída:',destino,flush=True)
    for i,c in enumerate(casos[:a.limite],1):
        p=destino/(c['case_id']+'.json')
        r=json.loads(p.read_text()) if p.exists() else {**c,'modelo':a.modelo,'tentativas':[]}
        if r.get('finalizado'):print(c['case_id'],r.get('estado'),'já registrado',flush=True);continue
        _,atual=verificar(a.modelo)
        if atual!=env:raise SystemExit('Ambiente mudou durante a campanha.')
        rid=r.get('request_id')
        if rid:
            h=exp.http_json('GET',f'/requests/{rid}',timeout=30)
            if estado(h) in TERMINAL:
                r.update(history=h,estado=estado(h),finalizado=True,recuperado_sem_regenerar=True)
                salvar(p,r);print(c['case_id'],estado(h),'recuperado',flush=True);continue
            # POST anterior pode continuar no backend: não dispara concorrente nem repete uso remoto.
            if r.get('tentativas'):
                r['history']=h;salvar(p,r)
                raise SystemExit('Solicitação anterior ainda não terminal. Inspecione antes de retomar: '+rid)
        else:
            rid=exp.http_json('POST','/requests',c['payload'],timeout=30)['id']
            r['request_id']=rid;salvar(p,r)
        print(f'[{i}/100] {c["case_id"]}: gerando — {rid}',flush=True)
        t={'inicio_unix':time.time(),'em_andamento':True};r['tentativas'].append(t);salvar(p,r)
        inicio=time.perf_counter()
        try:t['resposta']=exp.http_json('POST',f'/requests/{rid}/generate',timeout=1800)
        except Exception as exc:
            t['erro']={'tipo':type(exc).__name__,'mensagem':str(exc),'status':getattr(exc,'status',None)}
        finally:
            t.update(segundos=round(time.perf_counter()-inicio,4),em_andamento=False);salvar(p,r)
        h=exp.http_json('GET',f'/requests/{rid}',timeout=30)
        r.update(history=h,estado=estado(h),finalizado=estado(h) in TERMINAL);salvar(p,r)
        print(c['case_id'],r['estado'],t['segundos'],'s',flush=True)
        erro=t.get('erro') or {}
        # Falha terminal por esgotamento do pool é resultado; problemas técnicos pausam.
        esperada=erro.get('status')==409 and any(x in erro.get('mensagem','') for x in ['SLM local ficou sem progresso','SLM local produziu lotes, mas nenhum candidato novo foi aceito'])
        if (erro and not esperada) or not r['finalizado']:
            raise SystemExit('Pausado por erro técnico/estado não terminal. ID e tentativas preservados.')
        if i<a.limite:time.sleep(a.delay)
    print('Lote finalizado. Inclui sucessos e falhas; nenhuma aprovação semântica presumida.',flush=True)

if __name__=='__main__':main()
