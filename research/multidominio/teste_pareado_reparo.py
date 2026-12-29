import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from haila.contracts import NucleoQuestao, DistratorGerado, ReferenciaRAG, RedFlag
from haila.repository import HailaRepository
from haila.orchestrator import HailaOrchestrator
from campanha_pareada_nemotron_reparo import *

class Rag:
    def __call__(self,spec):return ReferenciaRAG("ref1","Referência técnica para banco de dados.")
    def retrieve_distractor_context(self,spec,nucleo):
        return ReferenciaRAG("ref2","Contexto complementar de SQL.",metadados={"fontes_ids":["ref2"]})

class Stem:
    model=REMOTE_MODEL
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
class RemoteTest(unittest.TestCase):
    def test_remote_contract_and_provenance(self):
        from io import BytesIO
        payload={"enunciado":"Questão de teste", "resposta_correta":"X","explicacao":"Y","competencia":"C","habilidade":"H","objeto_conhecimento":"O"}
        response={"model":REMOTE_MODEL,"provider":"Nvidia","id":"fake-test","usage":{"prompt_tokens":12,"completion_tokens":24,"cost":0},"choices":[{"finish_reason":"stop","message":{"content":json.dumps(payload)}}]}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"OPENROUTER_API_KEY":"fake-key"}):
            stem=make_remote_stem(Path(tmp));stem.case_id="Q001";stem.anchor="test"
            with patch("campanha_pareada_nemotron_reparo.urlopen",return_value=BytesIO(json.dumps(response).encode())) as http:
                n,prov=stem({},ReferenciaRAG("a","b"),[])
                self.assertEqual(n.resposta_correta,"X")
                self.assertEqual(prov["modelo"],REMOTE_MODEL)
                self.assertEqual(prov["token_usage_remote"]["prompt_tokens"],12)
                body=json.loads(http.call_args.args[0].data)
                self.assertEqual(body["model"],REMOTE_MODEL)
                self.assertFalse(body["provider"]["allow_fallbacks"])
                self.assertTrue(body["provider"]["require_parameters"])
            response["choices"][0]["message"]["content"]="invalid JSON"
            with patch("campanha_pareada_nemotron_reparo.urlopen",return_value=BytesIO(json.dumps(response).encode())):
                with self.assertRaises(ValueError):stem({},ReferenciaRAG("a","b"),[])
            response["model"]="other-model"
            with patch("campanha_pareada_nemotron_reparo.urlopen",return_value=BytesIO(json.dumps(response).encode())):
                with self.assertRaises(RuntimeError):stem({},ReferenciaRAG("a","b"),[])
            trace=(Path(tmp)/"llm_chamadas.jsonl").read_text()
            self.assertNotIn("fake-key",trace)
            self.assertEqual(len(trace.splitlines()),6)
    def test_rate_limit(self):
        from io import BytesIO
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"OPENROUTER_API_KEY":"fake-key"}):
            stem=make_remote_stem(Path(tmp))
            with patch("campanha_pareada_nemotron_reparo.urlopen",side_effect=HTTPError(REMOTE_URL,429,"Limit",{"Retry-After":"20"},BytesIO(b"Limit"))):
                with self.assertRaises(RemoteError) as ctx:stem({},ReferenciaRAG("a","b"),[])
                self.assertEqual(ctx.exception.status_code,429)
                self.assertEqual(retry_wait(ctx.exception.response.headers),25)
if __name__=="__main__":unittest.main()
