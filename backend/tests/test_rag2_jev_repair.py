import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from haila.contracts import NucleoQuestao, ReferenciaRAG
from haila.generator import criar_prompt_distratores
from haila.jev_repair import assist, repair_instruction
from haila.orchestrator import HailaOrchestrator
from haila.repository import HailaRepository


class TestRag2JevRepair(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = HailaRepository(Path(folder.name)/"test.sqlite3")
        self.runner = HailaOrchestrator(self.repo)
        self.rid = self.runner.solicitar("test", {"objetivo_pedagogico": "SQL"}, 1, 1)["id"]
        self.core = NucleoQuestao("Enunciado", "LEFT JOIN", "Explicação")

    def test_reference_checkpoint_identifies_nucleus(self):
        class FakeRag:
            calls = 0
            def retrieve_distractor_context(self, spec, stem):
                self.calls += 1
                return ReferenciaRAG("ref2", "Contexto complementar")
        rag = FakeRag()
        for _ in range(2):
            self.assertEqual(self.runner._load_distractor_reference(self.rid, {}, rag, self.core).id, "ref2")
        self.assertEqual(rag.calls, 1)
        self.runner._load_distractor_reference(self.rid, {}, rag, NucleoQuestao("Novo", "INNER JOIN", "Outra"))
        self.assertEqual(rag.calls, 2)
        self.assertIn("Contexto complementar", criar_prompt_distratores("E", "R", contexto="Contexto complementar"))

    @patch.dict(os.environ, {"HAILA_JEV_REPAIR_ENABLED": "1", "OPENCODE_API_KEY": "mock"})
    @patch("haila.jev_repair.check")
    def test_jev_hints_not_release_or_rejection(self, check):
        check.return_value = {"scores":{"d0_incorreto": .1, "d0_plausivel": .9, "d0_distinto": .1}, "usage": {}, "seconds": 1}
        self.assertEqual(assist(self.repo, self.rid, self.core, []), [])
        check.assert_not_called()
        hints = assist(self.repo, self.rid, self.core, ["LEFT OUTER JOIN"])
        self.assertIn("Evite sinônimos", repair_instruction(hints))
        self.assertFalse(self.repo.latest_artifact(self.rid, "JEV_DISTRACTOR_REPAIR")["provenance"]["release_gate"])

    @patch.dict(os.environ, {"HAILA_JEV_REPAIR_ENABLED": "1", "OPENCODE_API_KEY": "mock"})
    @patch("haila.jev_repair.check")
    def test_429_continues_and_does_not_repeat(self, check):
        check.side_effect = HTTPError("https://example.org", 429, "quota", {}, None)
        for _ in range(2):
            self.assertEqual(assist(self.repo, self.rid, self.core, ["LEFT OUTER JOIN"]), [])
        check.assert_called_once()
        self.assertEqual(self.repo.latest_artifact(self.rid, "JEV_DISTRACTOR_REPAIR")["payload"]["reason"], "HTTP 429")


if __name__ == "__main__":
    unittest.main()
