"""Testa o parser sem baixar modelos nem chamar APIs."""
import json,hashlib,threading,types,sys
from pathlib import Path
from dataclasses import dataclass
@dataclass
class D:
    texto:str
class Empty(ValueError):
    def __init__(self,p):self.provenance=p
stub=types.ModuleType('haila.generator')
stub.chave_semantica_curta=lambda s:' '.join(s.casefold().split())
stub.resumir_feedback_distratores=lambda f:[]
stub.normalizar_distratores_parciais=lambda obj:([D(s) for s in obj['distratores']],[])
pkg=types.ModuleType('haila');pkg.__path__=[]
sys.modules['haila']=pkg;sys.modules['haila.generator']=stub
ns={'__name__':'haila.smollm3','__package__':'haila','json':json,'hashlib':hashlib,'os':__import__('os'),'SmolCandidateBatchError':Empty}
exec(Path(__file__).with_name('metodo.py').read_text(),ns)
def run(payload,avoid=()):
 g=types.SimpleNamespace(_lock=threading.RLock(),_model=True,_sample_counts={},model='teste',adapter_path=Path('/tmp/adapter'),config={'revisao':'teste'},device='cpu',quantizacao='teste')
 g._amostra=lambda *args:(json.dumps(payload),{'input_tokens':10,'output_tokens':5})
 return ns['generate_candidates'](g,types.SimpleNamespace(enunciado='teste',resposta_correta='certa'),[],avoid_texts=avoid,max_samples=1)
ds,p=run({'distratores':['a','b','a','c','d','certa']})
assert [d.texto for d in ds]==['a','b','c','d']
assert p['parser_version']=='lista-candidatos-v2'
assert p['token_usage_local']['total_tokens']==15
assert len(p['rastros_smollm3'][0]['rejeicoes'])==2
assert [d.texto for d in run({'distratores':['a','b']},['a'])[0]]==['b']
for payload in ({'distratores':[]},{'distratores':['a',2]},{'outra':['a']}):
 try:run(payload)
 except Empty as e:assert e.provenance['rastros_smollm3'][0]['erro']=='schema_invalido'
 else:raise AssertionError('Deveria rejeitar formato inválido')
print('OK: lista com seis opções; deduplicação; exclusão do gabarito/evitados; lista parcial; schema inválido; tokens preservados.')
