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


class StrictReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = HailaRepository(Path(tmp.name) / "test.sqlite3")
        self.runner = HailaOrchestrator(self.repo)
        self.rid = self.runner.solicitar("test", {"objetivo_pedagogico": "SQL"})["id"]
        self.ref = ReferenciaRAG("ref", "Referência simulada.")
        self.stem = NucleoQuestao("Qual resultado contém Carla no conjunto de linhas?",
                                 "A consulta retorna as três linhas, incluindo Carla com valores nulos.",
                                 "Explicação simulada.", "competência", "habilidade")
        self.pool = [DistratorGerado(t) for t in ["Duas colunas", "Somente nomes", "A consulta falha", "Tabela vazia"]]
        self.llm = Mock(model="llm-test")
        self.slm = Mock(model="slm-test")

    def execute(self, stem_flags=(), clean=False):
        def reference(*args):
            self.repo.transition(self.rid, None, Estado.REFERENCE_RETRIEVED, "test", "ref")
            return self.ref

        def stem(*args):
            self.repo.transition(self.rid, None, Estado.STEM_GENERATED, "test", "stem")
            return self.stem, list(stem_flags)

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
             patch.object(self.runner, "_quality_gate_pool", return_value=(self.pool, [], [], {})), \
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


if __name__ == "__main__":
    unittest.main()
