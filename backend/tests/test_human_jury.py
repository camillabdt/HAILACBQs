import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError
from haila.domain import Estado
from haila.human_jury import HumanJurySubmission, submit_human_jury, human_rubric
from haila.repository import HailaRepository


class HumanJuryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = HailaRepository(Path(self.tmp.name) / "test.sqlite3")
        self.rid = self.repo.create_request("test", {"curso": "Computação"}, 3)
        self.version = self.repo.add_version(self.rid, {
            "enunciado": "Quanto é 2 + 2?", "alternativas": ["4", "3", "5", "6", "7"],
            "correta": 0, "explicacao": "Soma de dois com dois.",
        }, {})
        self.data = dict(version_id=self.version["id"], reviewer_name="Avaliador simulado",
                         reviewer_role="PROFESSOR_CONVIDADO",
                         findings=[dict(red_flag_id=x["id"], detected=False) for x in human_rubric()])

    def complete(self):
        for state in (Estado.REFERENCE_RETRIEVED, Estado.STEM_GENERATED,
                      Estado.DISTRACTORS_GENERATED, Estado.ITEM_ASSEMBLED,
                      Estado.GENERATION_COMPLETED):
            self.repo.transition(self.rid, self.version["id"], state, "test", "simulado")

    def test_independent_append_only(self):
        self.complete()
        self.repo.save_artifact(self.rid, "JURY_LLM_EVALUATION", {"sentinel": "historical"}, {})
        payload = HumanJurySubmission.model_validate(self.data)
        first = submit_human_jury(self.repo, self.rid, payload)
        second = submit_human_jury(self.repo, self.rid, payload)
        self.assertNotEqual(first["evaluation_id"], second["evaluation_id"])
        self.assertEqual(first["evaluation"]["status"], "completed")
        self.assertEqual(first["evaluation"]["final_action"], "APROVADA")
        self.assertEqual(self.repo.get_request(self.rid)["state"], "GENERATION_COMPLETED")
        history = self.repo.history(self.rid)
        self.assertEqual(history["reviews"], [])
        self.assertEqual(len(self.repo.artifacts_by_kind(self.rid, "JURY_HUMAN_EVALUATION")), 2)
        self.assertEqual(self.repo.latest_artifact(self.rid, "JURY_LLM_EVALUATION")["payload"], {"sentinel": "historical"})

    def test_critical_flag(self):
        self.complete()
        self.data["findings"][0].update(detected=True, evidence="Evidência simulada")
        result = submit_human_jury(self.repo, self.rid, HumanJurySubmission.model_validate(self.data))
        self.assertEqual(result["evaluation"]["final_action"], "BLOQUEADA")
        self.assertEqual(self.repo.get_request(self.rid)["state"], "GENERATION_COMPLETED")

    def test_reject_incomplete_duplicate_and_missing_evidence(self):
        self.data["findings"][0]["detected"] = True
        with self.assertRaises(ValidationError):
            HumanJurySubmission.model_validate(self.data)
        self.data["findings"][0]["detected"] = False
        self.data["findings"][0]["red_flag_id"] = self.data["findings"][1]["red_flag_id"]
        with self.assertRaises(ValidationError):
            HumanJurySubmission.model_validate(self.data)
        self.data["findings"].pop()
        with self.assertRaises(ValidationError):
            HumanJurySubmission.model_validate(self.data)

    def test_unfinished_and_stale(self):
        with self.assertRaises(ValueError):
            submit_human_jury(self.repo, self.rid, HumanJurySubmission.model_validate(self.data))
        self.complete()
        self.data["version_id"] = "old"
        with self.assertRaises(ValueError):
            submit_human_jury(self.repo, self.rid, HumanJurySubmission.model_validate(self.data))
        self.assertEqual(self.repo.artifacts_by_kind(self.rid, "JURY_HUMAN_EVALUATION"), [])

    def test_reject_non_boolean(self):
        self.data["findings"][0]["detected"] = "false"
        with self.assertRaises(ValidationError):
            HumanJurySubmission.model_validate(self.data)


if __name__ == "__main__":
    unittest.main()
