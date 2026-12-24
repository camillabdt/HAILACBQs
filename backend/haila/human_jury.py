"""Juiz humano final, independente do JEV e do júri LLM."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from .jury_integration import build_question_payload_from_haila
from .jury_v15.aggregator import aggregate_record
from .jury_v15.models import EvaluationRecord, JudgeFinding, JudgeReport, JuryProfile
from .jury_v15.redflags import BUILTIN_FLAGS, RedFlagRegistry

VERSION = "haila-human-jury-v1"
FLAG_IDS = {flag.id for flag in BUILTIN_FLAGS}


class HumanFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    red_flag_id: str
    detected: StrictBool
    evidence: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def validate_evidence(self):
        if self.detected and not self.evidence.strip():
            raise ValueError("Informe evidência para cada problema identificado.")
        return self


class HumanJurySubmission(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version_id: str = Field(min_length=1)
    reviewer_name: str = Field(min_length=2, max_length=160)
    reviewer_role: Literal["PROFESSOR_RESPONSAVEL", "PROFESSOR_CONVIDADO"]
    findings: list[HumanFinding] = Field(min_length=8, max_length=8)
    comments: str = Field(default="", max_length=5000)

    @model_validator(mode="after")
    def validate_rubric(self):
        ids = [item.red_flag_id for item in self.findings]
        if set(ids) != FLAG_IDS or len(ids) != len(FLAG_IDS):
            raise ValueError("Responda cada critério RF1–RF8 exatamente uma vez.")
        return self


def human_rubric():
    return [flag.model_dump(mode="json") for flag in BUILTIN_FLAGS]


def submit_human_jury(repo, request_id: str, payload: HumanJurySubmission):
    request = repo.get_request(request_id)
    if request["state"] != "GENERATION_COMPLETED":
        raise ValueError("A avaliação requer uma questão com geração concluída.")
    version = repo.latest_version(request_id)
    if version["id"] != payload.version_id:
        raise ValueError("A versão mudou. Reabra a questão antes de avaliar.")
    history = repo.history(request_id)
    question = build_question_payload_from_haila(request_id, version, request, history)
    profile = JuryProfile(
        id=VERSION, name="HAILA — juiz humano independente",
        question_area=question.area,
        red_flags=[{"red_flag_id": flag.id} for flag in BUILTIN_FLAGS],
        judges=[{"id": "human-01", "type": "human",
                 "display_name": payload.reviewer_name, "specialty_area": question.area}],
        group_weights={"llm": 0, "human": 100},
        require_complete_jury=True,
        created_by="HAILA",
    )
    report = JudgeReport(
        judge_id="human-01", judge_type="human", specialty_area=question.area,
        findings=[JudgeFinding(
            red_flag_id=item.red_flag_id, detected=item.detected,
            severity=("critical" if item.red_flag_id in {"RF1", "RF3"} else "major") if item.detected else "none",
            evidence=[item.evidence.strip()] if item.evidence.strip() else [],
        ) for item in payload.findings],
    )
    record = EvaluationRecord(
        profile_id=profile.id, profile_snapshot=profile, question=question,
        reports=[report],
        metadata={"request_id": request_id, "version_id": version["id"],
                  "reviewer_name": payload.reviewer_name,
                  "reviewer_role": payload.reviewer_role,
                  "identity": "self_declared_local",
                  "comments": payload.comments,
                  "rubric_version": VERSION, "rubric_snapshot": human_rubric(),
                  "severity_policy": "derived_from_flag_category",
                  "confidence_policy": "schema_default_not_measured",
                  "recommendation_only": True},
    )
    # Usa a mesma agregação do júri, mas somente com o parecer humano.
    # Não consulta a rede, não altera o estado e não sobrescreve o parecer LLM.
    registry = RedFlagRegistry(Path(repo.caminho).parent / "jury" / "redflags_custom.json")
    record = aggregate_record(record, registry)
    result = {"request_id": request_id, "version_id": version["id"],
              "evaluation_id": record.id, "evaluation": record.model_dump(mode="json")}
    repo.save_artifact(request_id, "JURY_HUMAN_EVALUATION", result,
                       {"component": "HAILA_JURY", "mode": "human_on_demand",
                        "rubric_version": VERSION, "identity": "self_declared_local"})
    return result
