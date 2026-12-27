"""Regression tests for local-first repair without relaxing the release gate."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from haila.contracts import DistratorGerado, NucleoQuestao, ReferenciaRAG
from haila.domain import Estado
from haila.orchestrator import HailaOrchestrator, montar_item, _candidate_flags
from haila.redflags import DeterministicRedFlagAnalyzer, flags_nucleo_iwf
from haila.repository import HailaRepository


class DirectedRepairTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = HailaRepository(Path(tmp.name) / "test.sqlite3")
        self.runner = HailaOrchestrator(self.repo)
        self.rid = self.runner.solicitar("test", {"objetivo_pedagogico": "SQL"}, 0, 0)["id"]
        self.ref = ReferenciaRAG("ref", "Referência técnica.")
        self.nucleo = NucleoQuestao(
            "Uma operação relacional preserva os registros da primeira tabela e preenche campos sem correspondência com NULL. Qual operação produz esse resultado?",
            "Junção externa esquerda", "A primeira relação é preservada.",
            "Analisar consultas SQL", "Identificar operações", "Banco de Dados")
        self.analyzer = DeterministicRedFlagAnalyzer()

    def test_absolute_and_vague_fields_preserve_gate(self):
        q = {"enunciado": "Qual propriedade descreve o cenário?", "correta": 1,
             "alternativas": ["Sempre entrega", "Entrega ordenada", "Geralmente transmite", "Transmissão parcial", "Controle remoto"]}
        fs, _ = self.analyzer(q, {}, {})
        self.assertEqual({(f.codigo, f.campo, f.reparo) for f in fs if "termo_" in f.codigo},
                         {("iwf_termo_absoluto", "alternativas[0]", "DISTRATORES"),
                          ("iwf_termo_vago", "alternativas[2]", "DISTRATORES")})
        q["enunciado"] += " Todos participam."
        q["alternativas"][1] = "Nunca entrega"
        fs, _ = self.analyzer(q, {}, {})
        self.assertTrue(any(f.campo == "enunciado" and f.reparo == "NUCLEO" for f in fs))
        self.assertTrue(any(f.campo == "alternativas[1]" and f.reparo == "NUCLEO" for f in fs))

    def test_lexical_rule_still_blocks_but_repairs_distractors(self):
        q = {"enunciado": "Qual solução reduz a sobrecarga?", "correta": 2,
             "alternativas": ["Garantia de entrega", "Controle de congestionamento", "Sobrecarga reduzida", "Entrega em sequência", "Controle de fluxo"]}
        fs, _ = self.analyzer(q, {}, {})
        flag = next(f for f in fs if f.codigo == "iwf_repeticao_entrega_gabarito")
        self.assertEqual(flag.reparo, "DISTRATORES")
        self.assertIn("sobrecarga", flag.evidencia)
        q["alternativas"][0] = "Sobrecarga elevada"
        fs, _ = self.analyzer(q, {}, {})
        self.assertNotIn(flag.codigo, {f.codigo for f in fs})

    def test_candidate_terms_rejected_before_assembly(self):
        for text, code in [("Sempre usa protocolo", "iwf_termo_absoluto"),
                           ("Geralmente usa protocolo", "iwf_termo_vago")]:
            self.assertIn(code, {f.codigo for f in _candidate_flags(self.nucleo, DistratorGerado(text))})

    def test_nucleus_terms_block_before_slm(self):
        bad = replace(self.nucleo, enunciado=self.nucleo.enunciado.replace("preserva os", "preserva todos os"))
        self.assertIn("iwf_termo_absoluto", {f.codigo for f in flags_nucleo_iwf(bad)})
        llm = Mock(model="llm-test", side_effect=[(bad, {}), (self.nucleo, {})])
        slm = Mock(model="slm-test")
        slm.generate_candidates.return_value = ([DistratorGerado(x) for x in [
            "Junção externa direita", "Junção interna", "Junção externa completa", "Junção cruzada"]], {})
        slm.validate_candidates_quality.return_value = ([], {"parse_ok": True, "enabled": True})
        with patch.dict("os.environ", {"HAILA_SUSTAINABLE_PIPELINE": "1", "HAILA_DISTRACTOR_QUALITY_GATE": "1"}):
            result = self.runner.executar(self.rid, Mock(return_value=self.ref), llm, slm, self.analyzer)
        self.assertEqual(result["state"], "GENERATION_COMPLETED")
        self.assertEqual(llm.call_count, 2)
        self.assertEqual(slm.generate_candidates.call_count, 1)
        self.assertEqual(result["red_flags"], [])

    def test_length_repair_preserves_nucleus_and_three_candidates(self):
        llm = Mock(model="llm-test", return_value=(self.nucleo, {}))
        slm = Mock(model="slm-test")
        first = [DistratorGerado(x) for x in ["Projeção", "Seleção", "Agregação", "Produto cartesiano"]]
        slm.generate_candidates.side_effect = [(first, {}), ([DistratorGerado("Junção externa direita")], {})]
        slm.validate_candidates_quality.return_value = ([], {"parse_ok": True, "enabled": True})
        with patch.dict("os.environ", {"HAILA_SUSTAINABLE_PIPELINE": "1", "HAILA_DISTRACTOR_QUALITY_GATE": "1"}), \
             patch("haila.orchestrator.assist_jev_repair", return_value=[]):
            result = self.runner.executar(self.rid, Mock(return_value=self.ref), llm, slm, self.analyzer)
        self.assertEqual(result["state"], "GENERATION_COMPLETED")
        self.assertEqual(llm.call_count, 1)
        self.assertEqual(slm.generate_candidates.call_count, 2)
        self.assertEqual(slm.generate_candidates.call_args.kwargs["target_count"], 1)
        repair = self.repo.latest_artifact(self.rid, "DETERMINISTIC_REPAIR")["payload"]
        self.assertEqual(repair["target"], "DISTRATORES")
        self.assertEqual(repair["rejected_texts"], ["Projeção"])
        self.assertEqual(len(repair["retained_pool"]), 3)
        self.assertEqual(result["red_flags"], [])

    def test_indexed_repair_resolves_shuffled_alternatives(self):
        self.repo.transition(self.rid, None, Estado.REFERENCE_RETRIEVED, "test", "ref")
        self.repo.transition(self.rid, None, Estado.STEM_GENERATED, "test", "stem")
        self.repo.save_artifact(self.rid, "STEM_CHECKPOINT", self.nucleo.to_dict(), {})
        pool = [DistratorGerado(x) for x in ["Junção externa direita", "Sempre usa projeção", "Junção interna", "Junção cruzada"]]
        question = montar_item(self.nucleo, pool, self.rid)
        fs, _ = self.analyzer(question, {}, {})
        with patch("haila.orchestrator.assist_jev_repair", return_value=[]) as jev:
            result = self.runner._block_and_plan(self.rid, fs, pool=pool, nucleus=self.nucleo, question=question)
        self.assertEqual(result["target"], "DISTRATORES")
        self.assertEqual([d.texto for d in self.runner._load_pool(self.rid)], [pool[i].texto for i in (0,2,3)])
        self.assertEqual(jev.call_args.args[-1], ["Sempre usa projeção"])
