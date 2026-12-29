import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from haila.contracts import NucleoQuestao, DistratorGerado, ReferenciaRAG, RedFlag
from haila.repository import HailaRepository
from haila.orchestrator import HailaOrchestrator
from campanha_pareada_rf import *

class Rag:
    def __call__(self,spec):return ReferenciaRAG("ref1","Referência técnica para banco de dados.")
    def retrieve_distractor_context(self,spec,nucleo):
        return ReferenciaRAG("ref2","Contexto complementar de SQL.",metadados={"fontes_ids":["ref2"]})

class Stem:
    model="openai/gpt-oss-120b"
    def __init__(self):self.calls=[]
    def __call__(self,spec,ref,feedback):
        self.calls.append(feedback)
        return NucleoQuestao("Considere duas tabelas relacionais e a necessidade de preservar registros sem correspondência. Qual operação atende à necessidade?"+(" Considere o cenário revisado." if len(self.calls)>1 else ""),
            "Junção externa esquerda","A junção preserva os registros da tabela de origem.","Analisar SQL","Selecionar operação","SQL"),{"modelo":self.model}
class Model:
    model="mock"
    def __init__(self):self.contexts=[]
    def generate_candidates(self,nucleo,*a,**kw):
        self.contexts.append(nucleo.contexto_distratores)
        ds=[DistratorGerado(t) for t in ["Produto cartesiano simples","Junção interna simples","Projeção sem duplicatas","Seleção por predicado"]]
        return ds,{"modelo":"mock","origens_candidatos":{_k(d.texto):{"tipo":"slm","fonte":"mock"} for d in ds}}
    def validate_candidates_quality(self,*a):return [],{"enabled":True,"parse_ok":True}
def _k(text):
    from haila.orchestrator import _candidate_key
    return _candidate_key(text)
class PairTest(unittest.TestCase):
    def test_restart_resume_and_shared_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);repo=HailaRepository(root/"test.db");orc=HailaOrchestrator(repo);stem=Stem()
            models={a:Model() for a in ARMS}
            spec={"curso":"Computação","objeto_conhecimento":"SQL","objetivo_pedagogico":"Distinguir operações relacionais"}
            original=orc._executar_attempt;forced=[False]
            def wrapped(rid,rag,*a,**kw):
                if "-smollm3" in repo.get_request(rid)["solicitante_id"] and not forced[0]:
                    forced[0]=True
                    return orc._block_and_plan(rid,[RedFlag("comando_da_questao_ausente","NUCLEO","enunciado","revisão simulada","NUCLEO")])
                return original(rid,rag,*a,**kw)
            with patch.object(orc,"_executar_attempt",side_effect=wrapped),patch("haila.orchestrator.assist_jev_repair",return_value=[]):
                d=paired_case(root,repo,orc,"Q001",spec,Rag(),stem,models)
                self.assertEqual(d["final"],2);self.assertEqual(len(stem.calls),2)
                self.assertEqual(stem.calls[1][0]["codigo"],"comando_da_questao_ausente")
                self.assertEqual(paired_case(root,repo,orc,"Q001",spec,Rag(),stem,models),d)
            self.assertTrue(all(models["qwen_rag2"].contexts));self.assertTrue(all(models["smollm3_rag2"].contexts))
            self.assertEqual(models["qwen_sem_rag2"].contexts,[""])
            result=reports(root,repo,{"Q001":spec})
            self.assertEqual(result["questoes_finais"],3)
            from avaliar_jev_pareado import case
            _,_,_,_,inp1=case(root/"qwen_rag2",1)
            _,_,_,_,inp0=case(root/"qwen_sem_rag2",1)
            self.assertEqual(inp1["cego"][0]["referencias"],inp0["cego"][0]["referencias"])
            self.assertTrue(any(k.startswith("relevancia_rag2_") for k in inp1["rag"][1]))
            self.assertFalse(any(k.startswith("relevancia_rag2_") for k in inp0["rag"][1]))
            self.assertTrue(all(result["bracos"][a]["liberadas"]==1 for a in ARMS))
            for a in ARMS:
                self.assertEqual(result["bracos"][a]["origem_finais"]["slm"],4)
if __name__=="__main__":unittest.main()
