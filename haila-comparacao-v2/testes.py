import ast, importlib.util, json, os, shutil, subprocess, sys, tempfile, types, unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace as NS
ROOT=Path(__file__).resolve().parent
PAY=ROOT/'payload/backend/haila'
pkg=types.ModuleType('fakehaila');pkg.__path__=[];sys.modules['fakehaila']=pkg
fake=types.ModuleType('fakehaila.generator')
fake.chave_semantica_curta=lambda x:' '.join(x.casefold().split())
fake.resumir_feedback_distratores=lambda x:[]
fake.normalizar_distratores=lambda obj:([NS(texto=x) for x in obj['distratores']],[])
sys.modules['fakehaila.generator']=fake
spec=importlib.util.spec_from_file_location('fakehaila.smollm3',PAY/'smollm3.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
def method(name,extra):
    tree=ast.parse((PAY/'orchestrator.py').read_text())
    f=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name)
    g={'os':os,**extra};exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0),f],type_ignores=[])),'method','exec'),g)
    return g[name]
class Tests(unittest.TestCase):
    def gen(self,raw):
        g=mod.SmolLM3DistractorGenerator.__new__(mod.SmolLM3DistractorGenerator)
        import threading
        g._lock=threading.RLock();g._sample_counts={};g._model=True;g.config={'revisao':'fixed'}
        g.model='smol';g.adapter_path=Path('/tmp/a');g.device='cpu';g.quantizacao='test';seen=[]
        def sample(nuc,n):
            seen.append(n);return raw,{'input_tokens':1,'output_tokens':2,'amostra':n,'do_sample':n>1}
        g._amostra=sample;return g,seen
    def test_reposicao_nao_reinicia_greedy(self):
        g,seen=self.gen('{"distratores":["a","b","c","d"]}');n=NS(enunciado='e',resposta_correta='z')
        g.generate_candidates(n,[],target_count=1,max_samples=1)
        g.generate_candidates(n,[],target_count=1,avoid_texts=['a'],max_samples=1)
        g.generate_candidates(n,[],target_count=1,avoid_texts=['a'],max_samples=1)
        self.assertEqual(seen,[1,2,3])
    def test_primeira_reposicao_com_avoid_usa_sampling(self):
        g,s=self.gen('{"distratores":["a","b","c","d"]}')
        g.generate_candidates(NS(enunciado='e',resposta_correta='z'),[],avoid_texts=['a'],target_count=1,max_samples=1)
        self.assertEqual(s,[2])
    def test_json_invalido_preservado_no_erro(self):
        g,s=self.gen('INVALIDO')
        with self.assertRaises(mod.SmolCandidateBatchError) as cm:g.generate_candidates(NS(enunciado='e',resposta_correta='z'),[],max_samples=1)
        self.assertEqual(cm.exception.provenance['rastros_smollm3'][0]['resposta_bruta'],'INVALIDO')
    def test_todos_repetidos_preservam_motivos(self):
        g,s=self.gen('{"distratores":["a","b","c","d"]}')
        with self.assertRaises(mod.SmolCandidateBatchError) as cm:g.generate_candidates(NS(enunciado='e',resposta_correta='z'),[],avoid_texts=['a','b','c','d'],max_samples=1)
        self.assertEqual(len(cm.exception.provenance['rastros_smollm3'][0]['rejeicoes']),4)
    def test_gate_desligado_nao_aprova_semantica(self):
        fn=method('_quality_gate_pool',{'RedFlag':lambda *x:x})
        with patch.dict(os.environ,{'HAILA_DISTRACTOR_QUALITY_GATE':'0'}):
            pool,fb,w,p=fn(NS(),'',{},NS(),NS(),[],[])
        self.assertFalse(p['verified']);self.assertEqual(w[0][0],'auditoria_semantica_nao_executada')
    def test_orquestrador_preserva_erro_bruto(self):
        fn=method('_grow_pool',{})
        arts=[]
        repo=NS(increment_attempt=lambda *a:None,save_artifact=lambda *a:arts.append(a))
        obj=NS(repo=repo,_rejected_texts=lambda rid:[])
        def fail(*a,**k):raise mod.SmolCandidateBatchError({'rastros_smollm3':[{'resposta_bruta':'RAW'}]})
        with patch.dict(os.environ,{'HAILA_INCREMENTAL_MAX_NO_PROGRESS':'2'}):
            with self.assertRaises(RuntimeError):fn(obj,'r',{},NS(),NS(generate_candidates=fail),[],[])
        self.assertEqual(arts[0][3]['rastros_smollm3'][0]['resposta_bruta'],'RAW')
    def test_sintaxe(self):
        for p in ROOT.rglob('*.py'):ast.parse(p.read_text())
if __name__=='__main__':unittest.main()
