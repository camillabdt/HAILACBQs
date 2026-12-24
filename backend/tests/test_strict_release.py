"""Regression for the sustainable pipeline's deterministic release gate."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from haila.contracts import NucleoQuestao, DistratorGerado, ReferenciaRAG, RedFlag
from haila.domain import Estado
from haila.orchestrator import HailaOrchestrator
from haila.redflags import DeterministicRedFlagAnalyzer
from haila.repository import HailaRepository
from haila.structural import avaliar_nucleo, avaliar_distratores, avaliar_item, validar_rejeicoes_qualidade


class StrictReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = HailaRepository(Path(tmp.name) / "test.sqlite3")
        self.runner = HailaOrchestrator(self.repo)
        self.rid = self.runner.solicitar("test", {"objetivo_pedagogico": "SQL"}, 1, 1)["id"]
        self.ref = ReferenciaRAG("ref", "Referência simulada.")
        self.stem = NucleoQuestao("Qual resultado contém Carla no conjunto de linhas?",
                                 "A consulta retorna as três linhas, incluindo Carla com valores nulos.",
                                 "Explicação simulada.", "competência", "habilidade")
        self.pool = [DistratorGerado(t) for t in ["Duas colunas", "Somente nomes", "A consulta falha", "Tabela vazia"]]
        self.llm = Mock(model="llm-test")
        self.slm = Mock(model="slm-test")

    def execute(self, stem_flags=(), clean=False, failures=0, quality_flags=()):
        calls = []
        def reference(*args):
            self.repo.transition(self.rid, None, Estado.REFERENCE_RETRIEVED, "test", "ref")
            return self.ref

        def stem(*args):
            self.repo.increment_attempt(self.rid, "stem")
            self.repo.transition(self.rid, None, Estado.STEM_GENERATED, "test", "stem")
            calls.append(1)
            flags = list(stem_flags) if not failures or len(calls) <= failures else []
            return self.stem, flags

        question = {"enunciado":self.stem.enunciado, "alternativas":[self.stem.resposta_correta]+[d.texto for d in self.pool],
                    "correta":0, "explicacao":self.stem.explicacao}
        if clean:
            question.update(enunciado="Qual operação relacional preserva registros sem correspondência?",
                            alternativas=["Junção externa esquerda", "Junção interna simples", "Produto cartesiano simples",
                                          "Projeção sem duplicatas", "Seleção por predicado"])
        jev = Mock(return_value=({}, {}))
        jev.blocking_flags.return_value = []
        with patch.object(self.runner, "_load_reference", side_effect=reference), \
             patch.object(self.runner, "_load_or_generate_stem", side_effect=stem), \
             patch.object(self.runner, "_load_pool", return_value=self.pool), \
             patch.object(self.runner, "_grow_pool", return_value=(self.pool, [])), \
             patch.object(self.runner, "_quality_gate_pool", return_value=(self.pool, [], list(quality_flags), {})), \
             patch("haila.orchestrator.avaliar_distratores", return_value=[]), \
             patch("haila.orchestrator.avaliar_item", return_value=[]), \
             patch("haila.orchestrator.montar_item", return_value=question):
            result = self.runner._executar(self.rid, None, self.llm, self.slm, DeterministicRedFlagAnalyzer(), jev)
        return result, jev

    def test_length_and_repetition_block_before_jev(self):
        result, jev = self.execute()
        self.assertEqual(result["state"], "REJECTED_BY_RED_FLAGS")
        self.assertNotIn("version", result)
        self.assertEqual(self.repo.get_request(self.rid)["state"], "REJECTED_BY_RED_FLAGS")
        codes = {f["codigo"] for f in result["red_flags"]}
        self.assertIn("iwf_gabarito_mais_longo", codes)
        self.assertIn("iwf_repeticao_entrega_gabarito", codes)
        self.assertIsNotNone(self.repo.latest_artifact(self.rid, "DETERMINISTIC_BLOCK"))
        jev.assert_not_called()
        again = self.runner._executar(self.rid, None, self.llm, self.slm, None)
        self.assertEqual(again["state"], "REJECTED_BY_RED_FLAGS")
        self.assertNotIn("version", again)

    def test_clean_item_can_complete(self):
        result, jev = self.execute(clean=True)
        self.assertEqual(result["state"], "GENERATION_COMPLETED")
        jev.assert_called_once()

    def test_deterministic_stem_warnings_block(self):
        result, jev = self.execute([RedFlag("comando_da_questao_ausente","NUCLEO","enunciado","simulado","NUCLEO")], clean=True)
        self.assertEqual(result["state"], "REJECTED_BY_RED_FLAGS")
        jev.assert_not_called()

    def test_unlimited_more_than_three_repairs_then_success(self):
        self.rid = self.runner.solicitar("test", {"objetivo_pedagogico": "SQL"}, 0, 0)["id"]
        flag = RedFlag("comando_da_questao_ausente", "NUCLEO", "enunciado", "simulado", "NUCLEO")
        result, jev = self.execute([flag], clean=True, failures=5)
        self.assertEqual(result["state"], "GENERATION_COMPLETED")
        self.assertEqual(self.repo.get_request(self.rid)["stem_attempts"], 6)
        self.assertEqual(len(self.repo.artifacts_by_kind(self.rid, "DETERMINISTIC_REPAIR")), 5)
        jev.assert_called_once()

    def test_reserves_and_nucleus_rotation(self):
        self.rid = self.runner.solicitar("test", {"objetivo_pedagogico": "SQL"}, 0, 0)["id"]
        self.repo.transition(self.rid, None, Estado.REFERENCE_RETRIEVED, "test", "ref")
        self.repo.transition(self.rid, None, Estado.STEM_GENERATED, "test", "stem")
        self.repo.save_artifact(self.rid, "STEM_CHECKPOINT", self.stem.to_dict(), {})
        reserve = DistratorGerado("Reserva válida")
        pool = self.pool + [reserve]
        self.repo.save_distractor_pool(self.rid, pool, {})
        flag = RedFlag("duplicado", "DISTRATORES", "alternativas", "simulado", "DISTRATORES")
        self.assertEqual(self.runner._block_and_plan(self.rid, [flag], pool=pool)["target"], "DISTRATORES")
        self.assertEqual([d.texto for d in self.runner._load_pool(self.rid)], [reserve.texto])
        self.assertIn(self.pool[0].texto, self.runner._rejected_texts(self.rid))
        self.runner._block_and_plan(self.rid, [flag], pool=pool)
        self.assertEqual(self.runner._block_and_plan(self.rid, [flag], pool=pool)["target"], "NUCLEO")
        self.assertEqual(self.runner._load_pool(self.rid), [])
        self.assertEqual(self.runner._rejected_texts(self.rid), [])

    def test_http_slice_resumes_without_terminal_rejection(self):
        with patch.object(self.runner, "_executar_attempt", return_value={"retry": True, "target": "NUCLEO"}), \
             patch("haila.orchestrator.time.monotonic", side_effect=[0, 121]):
            result = self.runner._executar(self.rid, None, None, None, None)
        self.assertTrue(result["retry_pending"])
        self.assertEqual(result["request_id"], self.rid)

    def test_equivalent_bilingual_key_blocks_both_candidate_and_item(self):
        nucleus = NucleoQuestao("Qual é a classificação da operação de junção descrita?",
            "Junção externa à esquerda", "Explicação.", "competência", "habilidade")
        flags = avaliar_distratores(nucleus, [DistratorGerado('"Left outer" join')])
        self.assertIn("distrator_equivalente_gabarito_catalogo", {f.codigo for f in flags})
        question = {"alternativas": ["Junção externa à esquerda", '"Left outer" join',
            "Junção interna", "Junção externa à direita", "Junção cruzada"], "correta": 0}
        self.assertIn("distrator_equivalente_gabarito_catalogo", {f.codigo for f in avaliar_item(question)})
        question["alternativas"][1] = "Full outer join"
        self.assertFalse(any("equivalente" in f.codigo for f in avaliar_item(question)))

    def test_different_distractor_aliases_are_duplicate(self):
        q = {"alternativas": ["Left join", "Right join", "Junção externa à direita",
            "Inner join", "Cross join"], "correta": 0}
        self.assertIn("distratores_equivalentes_catalogo", {f.codigo for f in avaliar_item(q)})

    def test_quality_parser_requires_valid_schema(self):
        for bad in ({}, {"rejeicoes": None}, {"rejeicoes": [{"indice": 9, "codigo": "implausivel", "motivo": "x"}]},
                    {"rejeicoes": [{"indice": 1, "codigo": "outro", "motivo": "x"}]},
                    {"rejeicoes": [{"indice": 1, "codigo": "implausivel", "motivo": ""}]}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validar_rejeicoes_qualidade(bad, 4)
        self.assertEqual(validar_rejeicoes_qualidade({"rejeicoes": []}, 4), [])
        valid = {"rejeicoes": [{"indice": 0, "codigo": "equivalente_gabarito", "motivo": "tradução"}]}
        self.assertEqual(validar_rejeicoes_qualidade(valid, 4), valid["rejeicoes"])

    def test_semantic_rejection_does_not_release(self):
        flag = RedFlag("distrator_segunda_resposta", "DISTRATORES", "distratores[0]", "simulado", "DISTRATORES")
        result, jev = self.execute(clean=True, quality_flags=[flag])
        self.assertEqual(result["state"], "REJECTED_BY_RED_FLAGS")
        self.assertNotIn("version", result)
        self.assertIsNotNone(self.repo.latest_artifact(self.rid, "DISTRACTOR_QUALITY_BLOCK"))
        self.assertIsNone(self.repo.latest_artifact(self.rid, "DETERMINISTIC_BLOCK"))
        jev.assert_not_called()
        self.assertEqual(self.repo.history(self.rid)["quality_trace"]["final_warning_count"], 1)

    def test_quality_gate_parse_failure_or_exhausted_budget_blocks(self):
        req = self.repo.get_request(self.rid)
        model = Mock()
        model.validate_candidates_quality.return_value = ([], {"parse_ok": False})
        with patch.dict("os.environ", {"HAILA_DISTRACTOR_QUALITY_GATE": "1", "HAILA_DISTRACTOR_QUALITY_MAX_REPAIRS": "0"}):
            _, _, flags, summary = self.runner._quality_gate_pool(self.rid, req, self.stem, model, self.pool, [])
            self.assertEqual(flags[0].codigo, "auditoria_qualidade_distratores_inconclusiva")
            self.assertFalse(summary["verified"])
            model.validate_candidates_quality.return_value = ([{"indice": 0, "codigo": "equivalente_gabarito", "motivo": "tradução"}], {"parse_ok": True})
            _, _, flags, summary = self.runner._quality_gate_pool(self.rid, req, self.stem, model, self.pool, [])
            self.assertEqual(flags[0].codigo, "distrator_equivalente_gabarito")
            self.assertFalse(summary["verified"])

    def test_regeneration_clones_specification_and_preserves_original(self):
        with self.assertRaises(ValueError):
            self.runner.regenerar(self.rid)
        result, _ = self.execute(clean=True)
        previous = self.repo.history(self.rid)
        child = self.runner.regenerar(self.rid)
        self.assertNotEqual(child["id"], self.rid)
        self.assertEqual(child["specification"], previous["request"]["specification"])
        self.assertEqual(child["max_attempts"], 0)
        self.assertEqual(child["state"], "REQUESTED")
        source = self.repo.latest_artifact(child["id"], "REGENERATION_SOURCE")["payload"]
        self.assertEqual(source["request_id"], self.rid)
        self.assertEqual(source["version_id"], result["version"]["id"])
        self.assertEqual(self.repo.history(self.rid), previous)

    def test_real_validators_full_pipeline_after_model_outputs(self):
        from dataclasses import replace
        self.rid = self.runner.solicitar("test", {"objetivo_pedagogico": "SQL"}, 0, 0)["id"]
        clean = NucleoQuestao(
            "Uma operação relacional preserva os registros da primeira tabela e preenche campos sem correspondência com NULL. Qual operação produz esse resultado?",
            "Junção externa esquerda", "A primeira relação é preservada.",
            "Analisar consultas SQL", "Identificar operações", "Banco de Dados")
        self.assertEqual(avaliar_nucleo(clean, "Referência técnica."), [])
        contaminated = replace(clean, enunciado=clean.enunciado + " Junção externa esquerda.")
        llm = Mock(model="llm-test", side_effect=[(contaminated, {}), (clean, {})])
        candidates = [DistratorGerado(x) for x in [
            '"Left outer" join', "Junção externa direita", "Junção interna",
            "Junção externa completa", "Junção cruzada"]]
        slm = Mock(model="slm-test")
        slm.generate_candidates.return_value = (candidates, {})
        slm.validate_candidates_quality.return_value = ([], {"parse_ok": True, "enabled": True})
        with patch.dict("os.environ", {"HAILA_SUSTAINABLE_PIPELINE": "1", "HAILA_DISTRACTOR_QUALITY_GATE": "1"}):
            result = self.runner.executar(self.rid, Mock(return_value=self.ref), llm, slm, DeterministicRedFlagAnalyzer())
        self.assertEqual(result["state"], "GENERATION_COMPLETED")
        self.assertEqual(llm.call_count, 2)
        self.assertEqual(slm.generate_candidates.call_count, 1)
        self.assertNotIn('"Left outer" join', result["version"]["question"]["alternativas"])
        self.assertEqual(result["red_flags"], [])
        codes = {f["code"] for f in self.repo.history(self.rid)["red_flags"]}
        self.assertIn("gabarito_repetido_no_enunciado", codes)
        self.assertIn("distrator_equivalente_gabarito_catalogo", codes)


if __name__ == "__main__":
    unittest.main()

