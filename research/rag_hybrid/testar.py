"""Offline regressions with injected deterministic vectors / cross-encoder, not real inference."""
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
from haila.rag import CorpusJsonlRAG
from haila.rag_semantic import SemanticRAG, queries

class Encoder:
    def encode(self,texts,**kwargs):
        return np.array([[1,0] if "transação" in t.lower() or "isolamento" in t.lower() or "anomalia" in t.lower() else [0,1] for t in texts],dtype=float)

class Reranker:
    def predict(self,pairs,**kwargs):
        return [2.0 if "leitura fantasma" in doc else 1.0 for _,doc in pairs]

class TestRAG(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"corpus.jsonl"
        records=[
          {"id":"a","texto_base":"Uma transação pode ter leitura suja de alterações não confirmadas.","area":"Banco de Dados","objeto_conhecimento":"isolamento"},
          {"id":"b","texto_base":"A leitura fantasma altera o conjunto retornado por consultas de uma transação.","area":"Banco de Dados","objeto_conhecimento":"isolamento"},
          {"id":"c","texto_base":"Uma transação em rede usa protocolo e roteamento de pacotes para a entrega.","area":"Redes de Computadores","objeto_conhecimento":"transação"},
        ]
        self.path.write_text("\n".join(json.dumps(r,ensure_ascii=False) for r in records))
        self.spec={"area":"Banco de Dados","objeto_conhecimento":"isolamento","objetivo_pedagogico":"identificar anomalia de transação"}
    def new(self,mode="rerank"):
        return SemanticRAG(self.path,mode=mode,encoder=Encoder(),reranker=Reranker(),dense_min=.8)
    def test_legacy(self):
        self.assertIn(CorpusJsonlRAG(self.path)(self.spec).id,["a","b"])
    def test_rerank_and_provenance(self):
        r=self.new()(self.spec)
        self.assertEqual(r.id,"b");self.assertNotIn("c",r.metadados["fontes_ids"])
        self.assertTrue(r.metadados["injected_test_models"])
        self.assertEqual(r.metadados["phase"],"rag1")
        self.assertTrue(any(x["channel"]=="dense" for x in r.metadados["fontes"][0]["ranks"]))
    def test_contrast(self):
        s={"resposta_correta":"leitura fantasma","explicacao":"mudança no conjunto"}
        r=self.new("hybrid")(self.spec,stem=s)
        self.assertEqual(len(r.metadados["queries"]),3)
        self.assertEqual(r.metadados["phase"],"rag2_contrastivo")
        self.assertTrue(all(x["rerank_score"] is None for x in r.metadados["fontes"]))
    def test_no_evidence(self):
        with self.assertRaises(ValueError):
            self.new()({"area":"Matemática","objeto_conhecimento":"integrais"})
    def test_missing_query(self):
        with self.assertRaises(ValueError):queries({})
    def test_no_nan(self):
        rag=self.new()
        rag.reranker.predict=lambda *a,**k:[float("nan")]*len(a[0])
        with self.assertRaises(ValueError):rag(self.spec)

if __name__=="__main__":unittest.main(verbosity=2)
