import ast, sys, types
from pathlib import Path
p=Path(__file__).resolve().parent/'payload/backend/haila/jev_repair_experiment.py'
module=ast.parse(p.read_text());c=next(x for x in module.body if isinstance(x,ast.ClassDef) and x.name=='ExperimentOrchestrator')
f=next(x for x in c.body if isinstance(x,ast.FunctionDef) and x.name=='_load_or_generate_stem')
module=ast.Module(body=[ast.ClassDef(name='Subject',bases=[ast.Name(id='Base',ctx=ast.Load())],keywords=[],body=[f],decorator_list=[])],type_ignores=[]);ast.fix_missing_locations(module)
class Stem:
 def __init__(self,text):self.text=text
 def to_dict(self):return {'enunciado':self.text}
class Flag:
 def __init__(self,*a):self.args=a
 def to_dict(self):return {'codigo':self.args[0], 'campo':self.args[2], 'evidencia':self.args[3]}
class Base:
 def _load_or_generate_stem(self,*a):return Stem('original'),[]
class Repo:
 def __init__(self):self.arts=[];self.flags=[]
 def save_artifact(self,*a):self.arts.append(a)
 def record_flags(self,r,flags):self.flags.extend(flags)
 def load_distractor_pool(self,r):return []
 def increment_attempt(self,*a):pass
calls=[];scores=[False,True]
def judge(j,state,checks,threshold):
 assert 'comando_criterio_unico' in checks
 good=scores.pop(0)
 return {'criteria':{k:{'pass':good if k=='comando_criterio_unico' else True} for k in checks},'instructions':checks}
pkg=types.ModuleType('haila_test');pkg.__path__=[];sys.modules['haila_test']=pkg
struct=types.ModuleType('haila_test.structural');struct.avaliar_nucleo=lambda *a:[];sys.modules[struct.__name__]=struct
orch=types.ModuleType('haila_test.orchestrator');orch._FATAL_STEM_CODES=set();sys.modules[orch.__name__]=orch
import time,json
ns={'__name__':'haila_test.mod','__package__':'haila_test','Base':Base,'judge_checks':judge,'RedFlag':Flag,'POLICY':'test','time':time,'json':json}
exec(compile(module,'test','exec'),ns)
o=ns['Subject']();o.repo=Repo();o.judge=True;o.threshold=.8;o.timing={}
def gen(spec,ref,feedback):
 calls.append(feedback);return Stem('regenerado'),{'modelo':'test'}
ref=type('Ref',(),{'texto':'ref','to_dict':lambda s:{}})()
result,_=o._load_or_generate_stem('id',{'specification':{}},ref,gen)
assert result.text=='regenerado' and len(calls)==1
assert any(f.get('codigo')=='jev_comando_gabarito_revisar' for f in calls[0])
assert any(a[1]=='STEM_CHECKPOINT' for a in o.repo.arts)
print('Núcleo reprovado, regenerado com orientação e reavaliado: OK.')
scores[:]=[False,False,False];o.repo=Repo();o.timing={};calls.clear()
try:o._load_or_generate_stem('id',{'specification':{}},ref,gen)
except RuntimeError as exc:assert 'Limite de regenerações' in str(exc)
else:raise AssertionError('Limite de tentativas não respeitado')
assert len(calls)==2
scores[:]=[False];o.repo=Repo();o.repo.load_distractor_pool=lambda r:[{'texto':'antigo'}];calls.clear()
try:o._load_or_generate_stem('id',{'specification':{}},ref,gen)
except RuntimeError as exc:assert 'distratores já associados' in str(exc)
else:raise AssertionError('Pool já associado deveria impedir troca de núcleo')
assert not calls
print('Limite de tentativas e preservação do pool existente: OK.')
