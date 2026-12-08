from pathlib import Path
import ast
p=Path(__file__).resolve().parent/'payload/backend/haila/jev_repair_experiment.py'
tree=ast.parse(p.read_text())
cls=next(x for x in tree.body if isinstance(x,ast.ClassDef) and x.name=='ExperimentOrchestrator')
method=next(x for x in cls.body if isinstance(x,ast.FunctionDef) and x.name=='_quality_gate_pool')
module=ast.Module(body=[ast.ClassDef(name='Subject',bases=[],keywords=[],body=[method],decorator_list=[])],type_ignores=[]);ast.fix_missing_locations(module)
class Item:
 def __init__(self,text):self.texto=text
 def to_dict(self):return {'texto':self.texto}
class Flag:
 def __init__(self,*a):self.args=a
 def to_dict(self):return {'codigo':self.args[0]}
class Repo:
 def __init__(self):self.artifacts=[];self.flags=[]
 def save_artifact(self,*a):self.artifacts.append(a)
 def record_flags(self,r,flags):self.flags.extend(flags)
 def save_distractor_pool(self,*a):pass
result_global=True
def judge(j,state,checks,threshold):
 assert 'conjunto_resposta_unica' in checks
 return {'criteria':{k:{'pass':result_global if k=='conjunto_resposta_unica' else True} for k in checks},'seconds':0}
ns={'judge_checks':judge,'RedFlag':Flag,'POLICY':'teste','_candidate_key':lambda x:x,'_candidate_flags':lambda *x:[]}
exec(compile(module,'teste','exec'),ns)
o=ns['Subject']();o.repo=Repo();o.judge=True;o.threshold=.8;o.max_repairs=0;o.timing={}
items=[Item(x) for x in ['a','b','c','d']];stem=Item('enunciado')
_,_,warnings,summary=o._quality_gate_pool('id',{'specification':{}},stem,None,items,[])
assert summary['verified'] and not warnings
result_global=False;o.repo=Repo();o.timing={}
_,_,warnings,summary=o._quality_gate_pool('id',{'specification':{}},stem,None,items,[])
assert not summary['verified'] and len(warnings)==4 and len(o.repo.flags)==4
assert any(a[1]=='JEV_CANDIDATE_REVIEW_REQUIRED' for a in o.repo.artifacts)
print('Passou: conjunto aprovado e conjunto ambíguo com alertas e verified=false.')
print('Verificado: sintaxe Python e registro de avaliação conjunta.')
