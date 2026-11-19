import ast,contextlib,importlib.util,json,os,subprocess,sys,tempfile,threading,types,unittest
from pathlib import Path
from unittest.mock import patch
P=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('cpu_client',P/'payload/smollm3_cpu.py');cpu=importlib.util.module_from_spec(spec);spec.loader.exec_module(cpu)
class Tokenizer:
 def apply_chat_template(self,*a,**kw):return [11,22] if kw.get('tokenize') else 'prompt-exato'
class ClientTests(unittest.TestCase):
 def client(self,mismatch=False):
  c=object.__new__(cpu.SmolCPU);c.tok=Tokenizer();c.manifest={'llama_commit':'sha','base_revision':'rev','base_gguf_sha256':'base','adapter_gguf_sha256':'lora'};calls=[]
  def request(path,data=None):
   calls.append((path,data))
   if path=='/tokenize':return {'tokens':[10] if mismatch else [11,22]}
   return {'content':'{"distratores":["A","B","C","D"]}','tokens_predicted':20,'timings':{}}
  c.request=request;return c,calls
 def test_exact_tokens_and_lora(self):
  c,calls=self.client();raw,t=c.complete([],sample=1)
  p=calls[1][1];self.assertEqual(p['prompt'],[11,22]);self.assertEqual(p['lora'],[{'id':0,'scale':1.0}]);self.assertFalse(p['cache_prompt']);self.assertEqual(p['temperature'],0)
 def test_base_auditor_no_lora(self):
  c,calls=self.client();c.complete([],use_lora=False);self.assertEqual(calls[1][1]['lora'][0]['scale'],0)
 def test_token_mismatch_stops(self):
  c,calls=self.client(True)
  with self.assertRaises(RuntimeError):c.complete([])
  self.assertEqual(len(calls),1)
 def test_context_never_truncates(self):
  c,calls=self.client()
  class Long:
   def apply_chat_template(self,*a,**kw):return list(range(2049)) if kw.get('tokenize') else 'long'
  c.tok=Long();c.request=lambda path,data:{'tokens':list(range(2049))}
  with self.assertRaises(ValueError):c.complete([])
 def test_installer_and_activation_guard(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);(root/'backend/haila').mkdir(parents=True)
   sources=json.loads((P/'fixtures.json').read_text())
   for name,text in sources.items():(root/'backend/haila'/name).write_text(text)
   env=root/'.env';env.write_text('HAILA_SLM_BACKEND=qwen\nGROQ_API_KEY=placeholder-test\n')
   for _ in range(2):
    result=subprocess.run([sys.executable,P/'instalar_cpu.py','--project',root],capture_output=True,text=True);self.assertEqual(result.returncode,0,result.stderr)
   self.assertEqual(env.read_text(),'HAILA_SLM_BACKEND=qwen\nGROQ_API_KEY=placeholder-test\n')
   self.assertTrue((root/'backend/haila/smollm3_cpu.py').exists())
   result=subprocess.run([sys.executable,P/'instalar_cpu.py','--project',root,'--activate'],capture_output=True)
   self.assertNotEqual(result.returncode,0);self.assertIn('qwen',env.read_text())
   result=subprocess.run([sys.executable,P/'instalar_cpu.py','--project',root,'--restore-qwen'],capture_output=True)
   self.assertEqual(result.returncode,0)
 def test_no_torch_import_in_cpu_load(self):
  tree=ast.parse((P/'payload/smollm3.py').read_text());cls=next(x for x in tree.body if isinstance(x,ast.ClassDef));load=next(x for x in cls.body if isinstance(x,ast.FunctionDef) and x.name=='_load');self.assertIsInstance(load.body[0],ast.If)
if __name__=='__main__':unittest.main()
