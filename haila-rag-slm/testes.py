import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from haila.contracts import NucleoQuestao
from haila.smollm3 import SmolLM3DistractorGenerator
from haila.rag_slm_experiment import ContextSmol, DATA, near_copy, normalize_ids

class Tokenizer:
    def __init__(self,too_long=False):self.too_long=too_long
    def apply_chat_template(self,messages,**kwargs):
        return list(range(3000 if self.too_long else len(str(messages).split())))
class Repo:
    def __init__(self):self.artifacts=[]
    def save_artifact(self,*args):self.artifacts.append(args)

def generator(enabled=True,long=False):
    case=json.loads((DATA/'casos.json').read_text())[0]
    g=object.__new__(ContextSmol)
    g.config={'prefixo_usuario':'### Questao:\n','system':'Gere quatro distratores.'}
    g.enabled=enabled;g.spec=case['specification'];g.corpus=DATA/'corpus.jsonl'
    g.repo=Repo();g.rid='test';g.context=None;g.retrieval_seconds=0
    g.context_trace=None;g._tokenizer=Tokenizer(long)
    return g,NucleoQuestao(**case['stem'])

class Tests(unittest.TestCase):
    def test_baseline_prompt_exactly_preserved(self):
        g,stem=generator(False)
        self.assertEqual(g.mensagens(stem),SmolLM3DistractorGenerator.mensagens(g,stem))
        self.assertFalse(g.repo.artifacts)
    def test_retrieval_adds_context_without_changing_nucleus(self):
        g,stem=generator();before=stem.to_dict();m=g.mensagens(stem)
        self.assertIn('Referências conceituais',m[1]['content'])
        self.assertIn(stem.enunciado,m[1]['content'])
        self.assertIn(stem.resposta_correta,m[1]['content'])
        self.assertEqual(stem.to_dict(),before)
        self.assertEqual(len(g.context),2)
        self.assertTrue(all(s['id'] for s in g.context))
        self.assertEqual(g.repo.artifacts[-1][1],'RAG_SLM_CONTEXT')
    def test_large_context_fails_without_truncating(self):
        g,stem=generator(long=True);before=stem.enunciado
        with self.assertRaisesRegex(RuntimeError,'sem truncar'):
            g.mensagens(stem)
        self.assertEqual(stem.enunciado,before)
        self.assertEqual(g.repo.artifacts[-1][1],'RAG_SLM_CONTEXT_ERROR')
    def test_tokenizer_batch_dict(self):
        self.assertEqual(normalize_ids({'input_ids':[[1,2,3]]}),[1,2,3])
        with self.assertRaises(TypeError):normalize_ids(['x'])
    def test_overlap_triage(self):
        self.assertTrue(near_copy('Mesmo enunciado!', 'mesmo enunciado'))
        self.assertFalse(near_copy('Localidade temporal é reutilização de dados.', 'Uma fila segue a política FIFO.'))
    def test_all_10_cases_have_retrieval(self):
        for case in json.loads((DATA/'casos.json').read_text()):
            g,stem=generator();g.spec=case['specification'];stem=NucleoQuestao(**case['stem'])
            g.mensagens(stem)
            self.assertGreater(len(g.context),0)
            self.assertLessEqual(len(g.context),2)

if __name__=='__main__':unittest.main()
