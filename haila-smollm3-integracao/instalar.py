#!/usr/bin/env python3
"""Aplica somente patches ancorados. Backup e rollback verificado por hash."""
import argparse,ast,datetime,hashlib,json,os,re,shutil,sys,uuid
from pathlib import Path
P=Path(__file__).resolve().parent
MARK='# HAILA_SMOLLM3_V3'

def once(s,old,new):
    if s.count(old)!=1:raise ValueError('Arquivo divergente: não foi possível aplicar uma alteração com segurança. Nenhum arquivo foi alterado.')
    return s.replace(old,new,1)
def patches(root):
    g=(root/'backend/haila/generator.py').read_text(encoding='utf-8')
    c=(root/'backend/haila/slm_config.py').read_text(encoding='utf-8')
    if MARK not in c:
        c=once(c,'    return os.getenv("HAILA_SLM_BASE_MODEL", default).strip() or default',
            '    '+MARK+'\n    if backend == "smollm3":\n        default = "HuggingFaceTB/SmolLM3-3B"\n    return os.getenv("HAILA_SLM_BASE_MODEL", default).strip() or default')
        c=once(c,'        return None\n    path = Path(texto).expanduser()',
            '        if backend == "smollm3":\n            return (PROJECT_ROOT / "adapters/smollm3-haila-v3").resolve()\n        return None\n    path = Path(texto).expanduser()')
        c=once(c,'elif backend == "tinyllama":','elif backend in {"tinyllama", "smollm3"}:')
    if MARK not in g:
        pos=g.index('def slm_generator_from_env(');head,body=g[:pos],g[pos:]
        anchor='    base_model = slm_base_model(backend)\n'
        branch='''
    # HAILA_SMOLLM3_V3
    if backend == "smollm3":
        from .smollm3 import SmolLM3DistractorGenerator
        if not adapter_is_complete(path):
            raise RuntimeError(f"adapter SmolLM3 ausente ou incompleto: {path}")
        use_memory = os.getenv("HAILA_USE_CURATED_MEMORY", "1") == "1"
        use_rules = os.getenv("HAILA_USE_DETERMINISTIC_DISTRACTOR_RULES", "1") == "1"
        cache_key = (backend, base_model, str(path), use_memory, use_rules)
        if cache_key not in _LOCAL_SLM_CACHE:
            slm = SmolLM3DistractorGenerator(base_model, path)
            _LOCAL_SLM_CACHE[cache_key] = HybridDistractorGenerator(slm, use_memory=use_memory, use_rules=use_rules)
        return BestOfNDistractorGenerator(_LOCAL_SLM_CACHE[cache_key], DeterministicPoolSelector())
'''
        g=head+once(body,anchor,anchor+branch)
    ast.parse(g);ast.parse(c)
    return {'backend/haila/generator.py':g.encode(),'backend/haila/slm_config.py':c.encode()}
def digest(b):return hashlib.sha256(b).hexdigest()
def main():
    a=argparse.ArgumentParser();a.add_argument('--project',default=str(Path.home()/'HAILA'));a.add_argument('--activate',action='store_true');a.add_argument('--rollback',type=Path);args=a.parse_args()
    root=Path(args.project).expanduser().resolve()
    if args.rollback:
        backup=args.rollback.resolve();state=json.loads((backup/'state.json').read_text())
        if state['project']!=str(root):raise ValueError('Backup pertence a outro projeto.')
        for n,v in state['files'].items():
            dest=root/n
            if not dest.is_file() or digest(dest.read_bytes())!=v['installed_sha256']:
                raise ValueError(f'{n} mudou desde a instalação. Rollback interrompido para preservar suas alterações.')
        for n,v in state['files'].items():
            dest=root/n
            if v['existed']:shutil.copy2(backup/'files'/n,dest)
            else:dest.unlink()
        print('Backup restaurado. Reinicie o backend para usar a configuração anterior.');return
    if not (root/'backend/haila/generator.py').is_file():raise ValueError('Projeto HAILA não encontrado em '+str(root))
    changes=patches(root)
    for src in (P/'payload').rglob('*'):
        if src.is_file():
            rel=src.relative_to(P/'payload')
            n=str(Path('adapters/smollm3-haila-v3')/rel.relative_to('adapter')) if rel.parts[0]=='adapter' else str(Path('backend/haila')/rel)
            data=src.read_bytes()
            if n.startswith('adapters/') and (root/n).exists() and (root/n).read_bytes()!=data:
                raise ValueError('Já existe um adapter diferente em '+n+'; nada foi alterado.')
            changes[n]=data
    if args.activate:
        env=root/'.env';s=env.read_text(encoding='utf-8') if env.exists() else ''
        values={'HAILA_SLM_BACKEND':'smollm3','HAILA_SLM_BASE_MODEL':'HuggingFaceTB/SmolLM3-3B','HAILA_SLM_ADAPTER_PATH':'adapters/smollm3-haila-v3'}
        for k in values:s=re.sub(r'^\s*(?:export\s+)?'+re.escape(k)+r'\s*=.*(?:\n|$)','',s,flags=re.M)
        changes['.env']=(s.rstrip()+'\n\n'+''.join(f'{k}={v}\n' for k,v in values.items())).encode()
    changes={n:b for n,b in changes.items() if not (root/n).is_file() or (root/n).read_bytes()!=b}
    if not changes:print('Integração já instalada. Nenhuma alteração necessária.');return
    backup=root/'runtime/smollm3-backups'/(datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    backup.mkdir(parents=True);os.chmod(backup,0o700)
    state={'project':str(root),'files':{}}
    for n,b in changes.items():
        dest=root/n;exists=dest.is_file()
        if exists:
            bkp=backup/'files'/n;bkp.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(dest,bkp)
        state['files'][n]={'existed':exists,'installed_sha256':digest(b)}
    (backup/'state.json').write_text(json.dumps(state,indent=2))
    applied=[]
    try:
        for n,b in changes.items():
            dest=root/n;dest.parent.mkdir(parents=True,exist_ok=True)
            mode=dest.stat().st_mode & 0o777 if dest.exists() else (0o600 if n=='.env' else 0o644)
            temp=dest.with_name(dest.name+'.smollm3-tmp');temp.write_bytes(b);os.chmod(temp,mode);os.replace(temp,dest);applied.append(n)
    except Exception:
        for n in reversed(applied):
            if state['files'][n]['existed']:shutil.copy2(backup/'files'/n,root/n)
            else:(root/n).unlink(missing_ok=True)
        raise
    print('Integração instalada. Qwen e seu adapter foram preservados.')
    print('SmolLM3 ativado no .env.' if args.activate else 'A configuração ativa não foi alterada. Primeiro execute o teste local.')
    print('Backup:',backup)
    print('Rollback: python3',P/'instalar.py','--project',root,'--rollback',backup)
if __name__=='__main__':
    try:main()
    except Exception as e:sys.exit('Não foi possível instalar: '+str(e))
