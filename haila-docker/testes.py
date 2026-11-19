"""Testes do cliente overlay, sem Docker, GPU, APIs ou pesos."""
import importlib.util,unittest
from pathlib import Path
from types import SimpleNamespace
spec=importlib.util.spec_from_file_location('cpu_overlay',Path(__file__).parent/'overlay/smollm3_cpu.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Tests(unittest.TestCase):
 def client(self,ids):
  c=object.__new__(m.SmolCPU)
  class Tok:
   def apply_chat_template(self,*args,**kw):return ids if kw.get('tokenize') else 'prompt'
  c.tok=Tok();c.manifest={'llama_commit':'a','base_revision':'b','base_gguf_sha256':'c','adapter_gguf_sha256':'d'};calls=[]
  def req(path,data=None):
   calls.append((path,data))
   return {'tokens':[11,22]} if path=='/tokenize' else {'content':'{}','tokens_predicted':2}
  c.request=req;return c,calls
 def test_list(self):
  c,calls=self.client([11,22]);_,t=c.complete([]);self.assertEqual(t['input_tokens'],2);self.assertEqual(calls[-1][1]['lora'][0]['scale'],1)
 def test_batchencoding(self):
  c,_=self.client({'input_ids':[[11,22]]});c.complete([])
 def test_encoding(self):
  c,_=self.client([SimpleNamespace(ids=[11,22])]);c.complete([])
 def test_mismatch_is_still_blocked(self):
  c,calls=self.client([10,22])
  with self.assertRaises(RuntimeError):c.complete([])
  self.assertEqual(len(calls),1)
if __name__=='__main__':unittest.main()
