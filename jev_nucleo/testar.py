import ast, json, time, types, sys
from pathlib import Path
src=Path(__file__).with_name('jev_repair_experiment.py').read_text(); tree=ast.parse(src)
cls=next(x for x in tree.body if isinstance(x,ast.ClassDef) and x.name=='ExperimentOrchestrator')
fn=next(x for x in cls.body if isinstance(x,ast.FunctionDef) and x.name=='_load_or_generate_stem')
cls.body=[fn]; tree=ast.Module(body=[cls],type_ignores=[]);ast.fix_missing_locations(tree)
class Stem:
 def __init__(self,t):self.t=t
 def to_dict(self):return {'enunciado':self.t}
class Base:
 def _load_or_generate_stem(self,*a):return Stem('original'),[]
class Flag:
 def __init__(self,*args):self.codigo=args[0]
 def to_dict(self):return {'codigo':self.codigo}
class Repo:
 def __init__(self,pool=None):self.items=[];self.pool=pool or []
 def save_artifact(self,rid,kind,payload,prov):self.items.append((kind,payload,prov))
 def record_flags(self,*a):pass
 def load_distractor_pool(self,*a):return self.pool
 def increment_attempt(self,*a):pass
struct=types.ModuleType('haila.structural');struct.avaliar_nucleo=lambda *a:[]
orch=types.ModuleType('haila.orchestrator');orch._FATAL_STEM_CODES={'fatal'}
sys.modules['haila']=types.ModuleType('haila');sys.modules['haila'].__path__=[];sys.modules['haila.structural']=struct;sys.modules['haila.orchestrator']=orch
answers=[]
def judge(*a):return {'criteria':{'comando_claro':{'pass':answers.pop(0)}}}
ns={'__name__':'haila.test','__package__':'haila','HailaOrchestrator':Base,'judge_checks':judge,'time':time,'json':json,'RedFlag':Flag,'POLICY':'teste'}
exec(compile(tree,'teste','exec'),ns); C=ns['ExperimentOrchestrator']
def run(sequence,pool=None):
 answers[:]=sequence;obj=C();obj.repo=Repo(pool);obj.judge=object();obj.threshold=.8;obj.timing={}
 calls=[]
 def generator(spec,ref,feedback):calls.append(feedback);return Stem('reparado'),{'modelo':'teste'}
 ref=types.SimpleNamespace(texto='referencia',to_dict=lambda:{})
 try: result=obj._load_or_generate_stem('id',{'specification':{}},ref,generator);return obj,calls,result,None
 except RuntimeError as e:return obj,calls,None,str(e)
a,c,r,e=run([False,True]);assert len(c)==1 and r[0].t=='reparado' and len([x for x in a.repo.items if x[0]=='JEV_STEM_CHECK'])==2
_,c,_,e=run([False,False,False]);assert len(c)==2 and 'Limite' in e
_,c,_,e=run([False],['candidato']);assert not c and 'distratores' in e
print('3 cenários aprovados: regeneração, limite e proteção do pool.')
