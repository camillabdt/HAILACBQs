"""Continuação separada: casos SmolLM3 sem avaliação JEV."""
import argparse, copy, json, sys, hashlib
from pathlib import Path
import motor as m

def prepare(root,out,extra):
    if root.resolve()==out.resolve() or root.resolve() in out.resolve().parents:
        raise ValueError('Saída deve ficar fora da campanha original.')
    inputs=m.cases(root)
    selected=[]
    for cid,(sha,fixture) in inputs.items():
        p=root/'resultados/completo/smollm3'/f'{cid}.json'
        r=m.load(p)
        if r['backend']!='smollm3' or r['input_sha256']!=sha:
            raise ValueError(f'Entrada incompatível: {cid}')
        if not r['judgments']:
            if r['status']!='orcamento_encerrado':
                raise ValueError(f'{cid}: estado não terminal esperado: {r["status"]}')
            selected.append((cid,p,r))
    manifest={'extra_batches':extra,'selected':[{ 'case_id':cid,'source_sha256':m.digest(p.read_bytes()),'input_sha256':r['input_sha256']} for cid,p,r in selected]}
    out.mkdir(parents=True,exist_ok=True)
    mp=out/'manifesto_continuacao.json'
    if mp.exists() and m.load(mp)!=manifest:
        raise ValueError('Originais/seleção/orçamento mudaram; use outra pasta de saída.')
    m.save(mp,manifest)
    for cid,p,r in selected:
        dst=out/'smollm3'/f'{cid}.json';dst.parent.mkdir(exist_ok=True)
        if not dst.exists():
            clone=copy.deepcopy(r)
            clone['continuation']={'source_sha256':m.digest(p.read_bytes()),'original_protocol':copy.deepcopy(r['protocol']),'original_batches':len(r['batches']),'original_errors':len(r['errors']),'extra_batches':extra}
            clone['protocol']['batches']=len(r['batches'])+extra
            clone['status']='em_andamento'
            m.save(dst,clone)
    return inputs,selected

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--raiz',type=Path,required=True)
    ap.add_argument('--saida',type=Path,required=True)
    ap.add_argument('--extra',type=int,default=16)
    ap.add_argument('--preparar',action='store_true')
    a=ap.parse_args()
    if not 1<=a.extra<=64: ap.error('--extra deve ser entre 1 e 64')
    inputs,selected=prepare(a.raiz,a.saida,a.extra)
    print(f'{len(selected)} casos selecionados; originais preservados.',flush=True)
    if a.preparar:return
    import fcntl
    with (a.saida/'execucao.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        import haila, importlib
        overlay = "/opt/haila-overlay"
        if Path(overlay).is_dir():
            if overlay in haila.__path__:
                haila.__path__.remove(overlay)
            haila.__path__.insert(0, overlay)
            modulo = importlib.import_module("haila.smollm3_cpu")
            importlib.reload(modulo)
        api=m.api_and_models('smollm3');gen=api['gen'];judge=api['judge']
        # Compare código efetivamente importado, adaptador e configurações.
        for cid,p,original in selected:
            old=original['protocol']
            for name,expected in old['code_sha256'].items():
                module=sys.modules.get(name)
                if module is None or m.digest(Path(module.__file__).read_bytes())!=expected:
                    raise RuntimeError(f'Código mudou: {name}. Não misturar configurações.')
            for name,expected in old['adapter_sha256'].items():
                if m.digest((api['path']/name).read_bytes())!=expected:raise RuntimeError('Adaptador mudou.')
            import os
            if any(os.getenv(k)!=v for k,v in old['environment'].items()):raise RuntimeError('Ambiente mudou.')
            if gen.model!=old['slm'] or judge.model!=old['judge'] or m.THRESHOLD!=old['judge_threshold']:raise RuntimeError('Modelo ou limiar mudou.')
        # Altera apenas a interpretação da lista, após conferir o código original.
        import types
        patch_path = Path(__file__).with_name('metodo.py')
        patch_sha = m.digest(patch_path.read_bytes())
        namespace = dict(sys.modules[type(gen).__module__].__dict__)
        exec(compile(patch_path.read_text(), str(patch_path), 'exec'), namespace)
        gen.generate_candidates = types.MethodType(namespace['generate_candidates'], gen)
        for cid, _, _ in selected:
            dst = a.saida/'smollm3'/f'{cid}.json'
            r = m.load(dst)
            current = r['protocol'].get('parser_patch_sha256')
            if current is not None and current != patch_sha:
                raise RuntimeError('Parser mudou: use outra pasta.')
            if current is None and len(r['batches']) != r['continuation']['original_batches']:
                raise RuntimeError('Saída contém tentativas de outro protocolo.')
            r['protocol']['parser_patch_sha256'] = patch_sha
            r['protocol']['continuation_runner_sha256'] = m.digest(Path(__file__).read_bytes())
            r['protocol']['continuation_motor_sha256'] = m.digest(Path(m.__file__).read_bytes())
            m.save(dst, r)
        gen._load()
        try:
            for cid,p,original in selected:
                dst=a.saida/'smollm3'/f'{cid}.json'
                r=m.load(dst)
                print(cid, 'iniciando/retomando',flush=True)
                state=m.attempt(dst,inputs[cid][1],inputs[cid][0],r['protocol'],gen,judge,api)
                print(cid,state,flush=True)
        finally:
            rows=[m.load(a.saida/'smollm3'/f'{cid}.json') for cid,_,_ in selected]
            m.save(a.saida/'resumo.json',{'selecionados':len(rows),'chegaram_ao_jev':sum(bool(r['judgments']) for r in rows),'aprovados_jev':sum(bool(r['judgments']) and all(v['pass'] for v in r['judgments'][0]['criteria'].values()) for r in rows),'estados':dict(m.Counter(r['status'] for r in rows)),'nota':'Continuação com orçamento extra; reportar separadamente do experimento original.'})
if __name__=='__main__':main()
