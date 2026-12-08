from pathlib import Path
import ast, subprocess, tempfile, shutil
root=Path(__file__).resolve().parent
js=root/'payload/frontend/public/app/studio.js'
subprocess.run(['node','--check',str(js)],check=True)
for n in ['jev_repair_experiment.py','orchestrator.py']:
    ast.parse((root/'payload/backend/haila'/n).read_text())
source=js.read_text(); start=source.index('async function recoverGeneration('); end=source.index('\nasync function generateOne(',start)
code=source[start:end]
js_test='''
const assert=require('assert');
let states=[]; const api={history: async()=>states.shift()};
function renderHistory(){} function setGenerateProgress(){} function setNotice(){}
const original=setTimeout; global.setTimeout=(f)=>original(f,0);
''' + code + '''
(async()=>{
 states=[{request:{state:'STEM_GENERATED'}},{request:{state:'GENERATION_COMPLETED'},latest_version:{question:{enunciado:'ok'}}}];
 let result=await recoverGeneration('id',0,1,1000);
 assert.equal(result.result.state,'GENERATION_COMPLETED'); assert.equal(result.requestId,'id');
 states=[{request:{state:'GENERATION_FAILED'},events:[{evidence:{mensagem:'erro real'}}]}];
 result=await recoverGeneration('id',0,1,1000); assert.equal(result.error,'erro real');
 result=await recoverGeneration('id',0,1,0); assert.equal(result.pending,true);
 console.log('Recuperação: conclusão, falha terminal e estado pendente verificados.');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''
subprocess.run(['node','-e',js_test],check=True)
print('Sintaxe Python e JavaScript verificada.')
import sys, types
mod=ast.parse((root/'payload/backend/haila/jev_repair_experiment.py').read_text())
cls=next(x for x in mod.body if isinstance(x,ast.ClassDef) and x.name=='ExperimentOrchestrator')
method=next(x for x in cls.body if isinstance(x,ast.FunctionDef) and x.name=='_quality_gate_pool')
mod=ast.Module(body=[ast.ClassDef(name='TestSubject',bases=[],keywords=[],body=[method],decorator_list=[])],type_ignores=[]);ast.fix_missing_locations(mod)
class Item:
 def __init__(self,t):self.texto=t
 def to_dict(self):return {'texto':self.texto}
class Flag:
 def __init__(self,*a):self.args=a
 def to_dict(self):return {'codigo':self.args[0]}
class Repo:
 def __init__(self):self.artifacts=[]
 def save_artifact(self,*a):self.artifacts.append(a)
 def save_distractor_pool(self,*a):pass
 def record_flags(self,*a):pass
seq=[]
def judge(judge,state,checks,threshold):
 assert 'necessariamente falsa' in checks['d0_incorreto']
 bad=seq.pop(0)
 return {'criteria':{key:{'pass':not (bad and key=='d0_incorreto')} for key in checks},'seconds':0}
package=types.ModuleType('haila_test');package.__path__=[]
fallback=types.ModuleType('haila_test.haila_fallback')
fallback.gerar=lambda *a:([Item('nova')],{'origem':'fallback_llm'})
sys.modules['haila_test']=package;sys.modules['haila_test.haila_fallback']=fallback
ns={'__name__':'haila_test.experiment','__package__':'haila_test','RedFlag':Flag,'judge_checks':judge,'POLICY':'test','_candidate_key':lambda t:t,'_candidate_flags':lambda *a:[]}
exec(compile(mod,'backend_test','exec'),ns)
o=ns['TestSubject']();o.repo=Repo();o.judge=True;o.threshold=.8;o.max_repairs=1;o.timing={};o._rejected_texts=lambda rid:[]
o._grow_pool=lambda rid,req,stem,generator,feedback,pool:(pool+[Item('complemento')]*(4-len(pool)),feedback)
seq[:]=[True,False]
items=[Item(x) for x in 'abcd']
pool,_,warnings,summary=o._quality_gate_pool('id',{'specification':{}},Item('stem'),None,items,[])
assert summary['verified'] and summary['fallback_attempted'] and not warnings and any(a[1]=='JEV_FALLBACK_BATCH' for a in o.repo.artifacts)
assert any(x.texto=='nova' for x in pool)
seq[:]=[True,True];o.repo=Repo();o.timing={}
pool,_,warnings,summary=o._quality_gate_pool('id',{'specification':{}},Item('stem'),None,items,[])
assert not summary['verified'] and summary['requires_human_review'] and warnings
print('JEV: recuperação, reavaliação e aviso de não aprovação verificados.')
