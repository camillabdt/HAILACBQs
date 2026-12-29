from __future__ import annotations

import hashlib
import json
from dataclasses import replace
import os
import random
import time
import re
import unicodedata
from typing import Any

from .contracts import DistratorGerado, NucleoQuestao, RedFlag, ReferenciaRAG
from .domain import ESTADOS_TERMINAIS, TRANSICOES_PERMITIDAS, Estado
from .repository import HailaRepository
from .jev_repair import assist as assist_jev_repair
from .redflags import flags_nucleo_iwf, flags_termos
# HAILA_REPARO_LOCAL_V2
from . import reparo_local as rl
from .structural import avaliar_distratores, avaliar_item, avaliar_nucleo


_FATAL_STEM_CODES = {
    "enunciado_ausente_ou_curto",
    "resposta_correta_ausente",
    "explicacao_ausente",
    "dependencia_visual_ausente",
    "formatacao_quebrada",
}


def _is_transient_provider_error(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    name = exc.__class__.__name__
    return status == 429 or name in {
        "RateLimitError",
        "APITimeoutError",
        "APIConnectionError",
    }


def _candidate_key(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or "").casefold())
    base = "".join(c for c in base if not unicodedata.combining(c))
    return re.sub(r"\W+", "", base)


def _flag_dict(flag: RedFlag, rejected_text: str | None = None) -> dict[str, Any]:
    data = flag.to_dict()
    if rejected_text:
        data["alternativa_rejeitada"] = rejected_text
    return data


def _candidate_flags(nucleo: NucleoQuestao, candidato: DistratorGerado) -> list[RedFlag]:
    """Validate one candidate while ignoring the collection-size contract."""
    return [
        flag
        for flag in avaliar_distratores(nucleo, [candidato])
        if flag.codigo != "quantidade_distratores_invalida"
    ] + flags_termos(candidato.texto, "distratores[0]", "DISTRATORES", "DISTRATORES")


def _flagged_indices(flags: list[RedFlag], question: dict[str, Any]) -> set[int]:
    """Map item/distractor flags back to final alternative indices when possible."""
    indices: set[int] = set()
    correta = question.get("correta")
    alternativas = question.get("alternativas") or []
    for flag in flags:
        match = re.fullmatch(r"(?:distratores|alternativas)\[(\d+)\]", flag.campo or "")
        if match:
            idx = int(match.group(1))
            # structural distractor indices are local to the selected four;
            # final item indices are handled via evidence below.
            indices.add(idx)
        for raw in re.findall(r"(?:^|[;\s])(\d+):(?:\"|')", flag.evidencia or ""):
            indices.add(int(raw))
    return {i for i in indices if i >= 0 and i < max(4, len(alternativas)) and i != correta}


class DistractorStalled(RuntimeError):
    """A sequence of generation batches yielded no usable candidate."""


class HailaOrchestrator:
    """Sustainable HAILA pipeline with checkpoints and incremental distractor reuse."""

    def __init__(self, repository: HailaRepository):
        self.repo = repository

    def solicitar(
        self,
        solicitante_id: str,
        specification: dict,
        max_attempts: int = 3,
        max_distractor_attempts: int = 3,
    ) -> dict:
        if min(max_attempts, max_distractor_attempts) < 0:
            raise ValueError("limites devem ser não negativos (0 = sem limite global)")
        if not max_attempts or not max_distractor_attempts:
            if os.getenv("HAILA_SUSTAINABLE_PIPELINE", "1") != "1":
                raise ValueError("modo sem limite requer pipeline incremental")
        rid = self.repo.create_request(
            solicitante_id,
            specification,
            max_attempts,
            max_distractor_attempts,
        )
        return self.repo.get_request(rid)

    def regenerar(self, request_id: str) -> dict:
        """Clone the specification, not the generated version or its reviews."""
        parent = self.repo.get_request(request_id)
        if Estado(parent["state"]) not in ESTADOS_TERMINAIS:
            raise ValueError("A solicitação anterior ainda está em andamento.")
        child = self.solicitar(parent["solicitante_id"], parent["specification"], 0, 0)
        try:
            version = self.repo.latest_version(request_id)
        except RuntimeError:
            version = None
        stem = (version or {}).get("question", {}).get("enunciado")
        if not stem:
            stem = ((self.repo.latest_artifact(request_id, "STEM") or {}).get("payload") or {}).get("enunciado")
        self.repo.save_artifact(child["id"], "REGENERATION_SOURCE",
            {"request_id": request_id, "version_id": (version or {}).get("id"), "previous_stem": stem},
            {"mode": "manual_new_request"})
        return child

    def _transition_if_possible(
        self,
        request_id: str,
        version_id: str | None,
        to_state: Estado,
        component: str,
        reason: str,
        evidence: dict[str, Any] | None = None,
    ) -> None:
        current = Estado(self.repo.get_request(request_id)["state"])
        if current == to_state:
            return
        if to_state in TRANSICOES_PERMITIDAS.get(current, set()):
            self.repo.transition(
                request_id,
                version_id,
                to_state,
                component,
                reason,
                evidence or {},
            )

    def executar(
        self,
        request_id: str,
        rag,
        stem_generator,
        distractor_generator,
        red_flag_analyzer,
        jev_evaluator=None,
    ) -> dict:
        """Run or resume a request without discarding validated work.

        Transient provider errors are deliberately *not* terminal. The reference,
        stem checkpoint and distractor bank already persisted in SQLite remain
        available; a later call to /generate resumes from the last checkpoint.
        """
        try:
            sustainable = os.getenv("HAILA_SUSTAINABLE_PIPELINE", "1") == "1"
            runner = self._executar if sustainable else self._executar_legacy
            return runner(
                request_id,
                rag,
                stem_generator,
                distractor_generator,
                red_flag_analyzer,
                jev_evaluator,
            )
        except Exception as exc:
            if _is_transient_provider_error(exc):
                raise
            try:
                atual = Estado(self.repo.get_request(request_id)["state"])
                if atual not in ESTADOS_TERMINAIS:
                    self.repo.transition(
                        request_id,
                        None,
                        Estado.GENERATION_FAILED,
                        "HAILA",
                        "execução interrompida por exceção",
                        {
                            "excecao": type(exc).__name__,
                            "mensagem": str(exc)[:500],
                            "checkpoints_preservados": True,
                        },
                    )
            except Exception:
                pass
            raise

    def _executar_legacy(
        self,
        request_id: str,
        rag,
        stem_generator,
        distractor_generator,
        red_flag_analyzer,
        jev_evaluator=None,
    ) -> dict:
        """Original retry/reset pipeline kept for experiment reproducibility."""
        req = self.repo.get_request(request_id)
        referencia: ReferenciaRAG = rag(req["specification"])
        self.repo.save_artifact(request_id, "REFERENCE", referencia.to_dict(), {})
        self.repo.transition(
            request_id,
            None,
            Estado.REFERENCE_RETRIEVED,
            "HAILA_RAG",
            "referência recuperada",
            {"id": referencia.id},
        )
        feedback_nucleo, feedback_distratores = [], []
        nucleo: NucleoQuestao | None = None

        while req["stem_attempts"] < req["max_attempts"]:
            if nucleo is None:
                try:
                    nucleo, prov = stem_generator(
                        req["specification"], referencia, feedback_nucleo
                    )
                except ValueError as exc:
                    self.repo.increment_attempt(request_id, "stem")
                    flag = RedFlag(
                        "formatacao_quebrada",
                        "NUCLEO",
                        "saida_llm",
                        f"núcleo não pôde ser interpretado: {exc}",
                        "NUCLEO",
                    )
                    feedback_nucleo = [flag.to_dict()]
                    self.repo.record_flags(request_id, feedback_nucleo)
                    self.repo.transition(
                        request_id,
                        None,
                        Estado.BLOCKED_BY_RED_FLAGS,
                        "HAILA_RED_FLAGS",
                        "saída inválida da LLM; nova tentativa solicitada",
                        {"red_flags": feedback_nucleo},
                    )
                    req = self.repo.get_request(request_id)
                    continue
                self.repo.increment_attempt(request_id, "stem")
                self.repo.save_artifact(request_id, "STEM", nucleo.to_dict(), prov)
                self.repo.transition(
                    request_id,
                    None,
                    Estado.STEM_GENERATED,
                    "HAILA_LLM",
                    "núcleo gerado",
                    prov,
                )
                stem_flags = avaliar_nucleo(nucleo, referencia.texto) + flags_nucleo_iwf(nucleo)
                if stem_flags:
                    feedback_nucleo = [f.to_dict() for f in stem_flags]
                    self.repo.record_flags(request_id, feedback_nucleo)
                    self.repo.transition(
                        request_id,
                        None,
                        Estado.BLOCKED_BY_RED_FLAGS,
                        "HAILA_RED_FLAGS",
                        "núcleo bloqueado",
                        {"red_flags": feedback_nucleo},
                    )
                    req = self.repo.get_request(request_id)
                    nucleo = None
                    continue
            for _ in range(req["max_distractor_attempts"]):
                questao = None
                try:
                    distratores, prov_slm = distractor_generator(
                        nucleo, feedback_distratores
                    )
                except ValueError as exc:
                    self.repo.increment_attempt(request_id, "distractor")
                    flag = RedFlag(
                        "formatacao_quebrada",
                        "DISTRATORES",
                        "saida_slm",
                        f"distratores não puderam ser interpretados: {exc}",
                        "DISTRATORES",
                    )
                    flags_saida = [flag.to_dict()]
                    feedback_distratores = flags_saida
                    self.repo.record_flags(request_id, flags_saida)
                    self.repo.transition(
                        request_id,
                        None,
                        Estado.BLOCKED_BY_RED_FLAGS,
                        "HAILA_RED_FLAGS",
                        "saída inválida do SLM; nova tentativa solicitada",
                        {"red_flags": flags_saida},
                    )
                    continue
                self.repo.increment_attempt(request_id, "distractor")
                self.repo.save_artifact(
                    request_id,
                    "DISTRACTORS",
                    [d.to_dict() for d in distratores],
                    prov_slm,
                )
                self.repo.transition(
                    request_id,
                    None,
                    Estado.DISTRACTORS_GENERATED,
                    "HAILA_SLM",
                    "distratores gerados",
                    prov_slm,
                )
                dflags = avaliar_distratores(nucleo, distratores)
                if not dflags:
                    questao = montar_item(nucleo, distratores, request_id)
                    version = self.repo.add_version(
                        request_id,
                        questao,
                        {
                            "rag_id": referencia.id,
                            "llm": stem_generator.model,
                            "slm": distractor_generator.model,
                        },
                    )
                    self.repo.transition(
                        request_id,
                        version["id"],
                        Estado.ITEM_ASSEMBLED,
                        "HAILA_ASSEMBLER",
                        "item montado",
                        {},
                    )
                    iflags = avaliar_item(questao)
                    if not iflags:
                        deterministic_flags, deterministic_prov = red_flag_analyzer(
                            questao,
                            req["specification"],
                            referencia.to_dict(),
                        )
                        self.repo.save_artifact(
                            request_id,
                            "DETERMINISTIC_RED_FLAGS",
                            [f.to_dict() for f in deterministic_flags],
                            deterministic_prov,
                        )
                        iflags = deterministic_flags
                    jev_completed = False
                    if not iflags and jev_evaluator is not None:
                        try:
                            jev_result, jev_prov = jev_evaluator(
                                questao,
                                req["specification"],
                                referencia.to_dict(),
                            )
                            self.repo.save_artifact(
                                request_id,
                                "JEV_SEMANTIC_EVALUATION",
                                jev_result,
                                jev_prov,
                            )
                            jev_completed = True
                            jev_flags = jev_evaluator.blocking_flags(jev_result)
                            if jev_flags:
                                iflags = jev_flags
                        except Exception as exc:
                            self.repo.save_artifact(
                                request_id,
                                "JEV_ERROR",
                                {
                                    "type": type(exc).__name__,
                                    "message": str(exc)[:800],
                                },
                                {
                                    "provider": "typesafe",
                                    "mode": getattr(jev_evaluator, "mode", "unknown"),
                                },
                            )
                            if getattr(jev_evaluator, "fail_policy", "continue") == "error":
                                raise

                    if not iflags:
                        component = "HAILA_JEV" if jev_completed else "HAILA_RED_FLAGS"
                        reason = (
                            "geração concluída após avaliação semântica Jev"
                            if jev_completed
                            else "geração concluída sem red flags"
                        )
                        self.repo.transition(
                            request_id,
                            version["id"],
                            Estado.GENERATION_COMPLETED,
                            component,
                            reason,
                            {},
                        )
                        return {
                            "request_id": request_id,
                            "version": version,
                            "state": Estado.GENERATION_COMPLETED.value,
                            "red_flags": [],
                        }
                    if any(f.reparo == "NUCLEO" for f in iflags):
                        feedback_nucleo = [f.to_dict() for f in iflags]
                        self.repo.record_flags(request_id, feedback_nucleo)
                        self.repo.transition(
                            request_id,
                            version["id"],
                            Estado.BLOCKED_BY_RED_FLAGS,
                            "HAILA_RED_FLAGS",
                            "conteúdo bloqueado",
                            {"red_flags": feedback_nucleo},
                        )
                        req = self.repo.get_request(request_id)
                        nucleo = None
                        break
                    dflags = iflags
                feedback_distratores = [f.to_dict() for f in dflags]
                for flag in feedback_distratores:
                    match = re.fullmatch(
                        r"alternativas\[(\d+)\]", flag.get("campo", "")
                    )
                    if match and questao:
                        indice = int(match.group(1))
                        if (
                            0 <= indice < len(questao["alternativas"])
                            and indice != questao["correta"]
                        ):
                            flag["alternativa_rejeitada"] = questao["alternativas"][indice]
                self.repo.record_flags(request_id, feedback_distratores)
                self.repo.transition(
                    request_id,
                    None,
                    Estado.BLOCKED_BY_RED_FLAGS,
                    "HAILA_RED_FLAGS",
                    "distratores/item bloqueados",
                    {"red_flags": feedback_distratores},
                )

            if nucleo is None:
                continue
            self.repo.transition(
                request_id,
                None,
                Estado.ATTEMPTS_EXHAUSTED,
                "HAILA",
                "limite de tentativas do SLM atingido",
                {"red_flags": feedback_distratores},
            )
            return {
                "request_id": request_id,
                "state": Estado.ATTEMPTS_EXHAUSTED.value,
                "red_flags": feedback_distratores,
            }

        self.repo.transition(
            request_id,
            None,
            Estado.ATTEMPTS_EXHAUSTED,
            "HAILA",
            "limite de tentativas da LLM atingido",
            {"red_flags": feedback_nucleo},
        )
        return {
            "request_id": request_id,
            "state": Estado.ATTEMPTS_EXHAUSTED.value,
            "red_flags": feedback_nucleo,
        }

    def _load_reference(self, request_id: str, req: dict, rag) -> ReferenciaRAG:
        checkpoint = self.repo.latest_artifact(request_id, "REFERENCE")
        if checkpoint is not None:
            referencia = ReferenciaRAG(**checkpoint["payload"])
            self._transition_if_possible(
                request_id,
                None,
                Estado.REFERENCE_RETRIEVED,
                "HAILA_RAG",
                "referência recuperada de checkpoint",
                {"id": referencia.id, "checkpoint": True},
            )
            return referencia

        referencia: ReferenciaRAG = rag(req["specification"])
        self.repo.save_artifact(request_id, "REFERENCE", referencia.to_dict(), {})
        self._transition_if_possible(
            request_id,
            None,
            Estado.REFERENCE_RETRIEVED,
            "HAILA_RAG",
            "referência recuperada",
            {"id": referencia.id},
        )
        return referencia

    def _load_distractor_reference(self, request_id, specification, rag, nucleus):
        if getattr(type(rag), "retrieve_distractor_context", None) is None:
            return None  # legacy/test providers without a second retrieval
        fingerprint = hashlib.sha256(json.dumps(nucleus.to_dict(), sort_keys=True,
                                                ensure_ascii=False).encode()).hexdigest()
        checkpoint = self.repo.latest_artifact(request_id, "REFERENCE_DISTRACTORS")
        if checkpoint and checkpoint["provenance"].get("nucleus_sha256") == fingerprint:
            return ReferenciaRAG(**checkpoint["payload"])
        started = time.perf_counter()
        reference = rag.retrieve_distractor_context(specification, nucleus.to_dict())
        if not reference.texto.strip():
            raise ValueError("RAG 2 sem evidência técnica")
        self.repo.save_artifact(request_id, "REFERENCE_DISTRACTORS", reference.to_dict(),
                                {"nucleus_sha256": fingerprint, "phase": "rag2",
                                 "seconds": round(time.perf_counter()-started, 4)})
        return reference

    def _last_repair(self, request_id, target=None):
        repairs = self.repo.artifacts_by_kind(request_id, "DETERMINISTIC_REPAIR")
        return next((r for r in reversed(repairs)
                     if target is None or r["payload"]["target"] == target), None)

    def _block_and_plan(self, request_id, flags, version_id=None, pool=None, gate="deterministic", nucleus=None, question=None):
        """Persist rejected attempt and schedule a new one without weakening rules."""
        req = self.repo.get_request(request_id)
        payload = [flag.to_dict() for flag in flags]
        self.repo.save_artifact(request_id, "DETERMINISTIC_BLOCK" if gate == "deterministic" else "DISTRACTOR_QUALITY_BLOCK",
            {"version_id": version_id, "flags": payload, "blocking_count": len(payload)},
            {"policy": "blocking_before_release_v3", "release": False, "gate": gate})
        self._transition_if_possible(request_id, version_id, Estado.BLOCKED_BY_RED_FLAGS,
            "HAILA_RED_FLAGS" if gate == "deterministic" else "HAILA_QUALITY", "tentativa bloqueada antes da liberação",
            {"red_flags": payload, "release": False})
        last_core = self._last_repair(request_id, "NUCLEO")
        repairs = self.repo.artifacts_by_kind(request_id, "DETERMINISTIC_REPAIR")
        distractor_repairs = sum(r["payload"]["target"] == "DISTRATORES"
                                 and (last_core is None or r["id"] > last_core["id"])
                                 for r in repairs)
        # No global cap in unlimited mode. Rotate the nucleus when localized
        # distractor repair stagnates, rather than retrying the same stem forever.
        local_budget = req["max_distractor_attempts"] or (rl.LOCAL_BUDGET if any(f.codigo in rl.GROUP or f.codigo == rl.STALL for f in flags) else 3)
        target = "NUCLEO" if any(f.reparo != "DISTRATORES" for f in flags) else "DISTRATORES"
        if target == "DISTRATORES" and distractor_repairs >= max(0, local_budget - 1):
            target = "NUCLEO"
        if target == "NUCLEO" and req["max_attempts"] and req["stem_attempts"] >= req["max_attempts"]:
            self.repo.transition(request_id, version_id, Estado.REJECTED_BY_RED_FLAGS,
                "HAILA_RED_FLAGS", "limite configurado de núcleos atingido sem item liberado",
                {"red_flags": payload})
            return {"request_id": request_id, "state": Estado.REJECTED_BY_RED_FLAGS.value,
                    "red_flags": payload, "error": "Questão bloqueada; limite configurado atingido."}
        # Preserve unaffected active candidates and reserves for the same nucleus.
        bank = list(pool or [])
        rejected_indices = set(range(min(4, len(bank))))
        if target == "DISTRATORES" and flags and all(f.codigo == rl.STALL for f in flags):
            rejected_indices = set()  # estagnação não invalida candidatos aceitos
        if target == "DISTRATORES" and question is not None and len(bank) >= 4:
            group_codes = {"iwf_gabarito_mais_longo", "iwf_repeticao_entrega_gabarito"}
            local_indices = set()
            mapped = True
            for flag in flags:
                if flag.codigo in group_codes:
                    continue
                match = re.fullmatch(r"alternativas\[(\d+)\]", flag.campo)
                if match and flag.etapa == "DETERMINISTICA":
                    i = int(match.group(1))
                    alts = question.get("alternativas", [])
                    if i < len(alts) and i != question.get("correta"):
                        matches = [j for j, d in enumerate(bank[:4]) if _candidate_key(d.texto) == _candidate_key(alts[i])]
                        if len(matches) == 1:
                            local_indices.add(matches[0])
                            continue
                # Unknown/mixed flags retain conservative full active-set repair.
                mapped = False
                break
            if mapped:
                # Length/lexical exclusivity are set-level signals: try replacing
                # one candidate with a natural, plausible peer, then recheck.
                if not local_indices and any(f.codigo in group_codes for f in flags):
                    local_indices.add(rl.choose_replacement(nucleus, bank, flags) if nucleus is not None else min(range(4), key=lambda j: len(re.findall(r"\w+", bank[j].texto))))
                if local_indices:
                    rejected_indices = local_indices
        rejected = [d.texto for j, d in enumerate(bank[:4]) if j in rejected_indices] if target == "DISTRATORES" else []
        retained = [d.to_dict() for j, d in enumerate(bank) if j not in rejected_indices] if target == "DISTRATORES" else []
        hints = []
        if target == "DISTRATORES" and gate == "deterministic" and nucleus is not None and rejected:
            hints = assist_jev_repair(self.repo, request_id, nucleus, rejected)
        self.repo.save_artifact(request_id, "DETERMINISTIC_REPAIR",
            {"target": target, "flags": payload, "jev_hints": hints, "retained_pool": retained,
             "rejected_texts": rejected},
            {"policy": rl.VERSION, "gate": gate, "unlimited": req["max_attempts"] == 0,
             "local_budget": local_budget, "previous_local_repairs": distractor_repairs,
             "escalated": target == "NUCLEO" and all(f.reparo == "DISTRATORES" for f in flags)})
        return {"retry": True, "target": target}

    def _load_or_generate_stem(
        self,
        request_id: str,
        req: dict,
        referencia: ReferenciaRAG,
        stem_generator,
    ) -> tuple[NucleoQuestao, list[RedFlag]]:
        checkpoint = self.repo.latest_artifact(request_id, "STEM_CHECKPOINT")
        repair = self._last_repair(request_id, "NUCLEO")
        if checkpoint is not None and (repair is None or checkpoint["id"] > repair["id"]):
            nucleo = NucleoQuestao(**checkpoint["payload"])
            flags = [
                RedFlag(**item)
                for item in checkpoint["provenance"].get("quality_flags", [])
                if isinstance(item, dict)
                and {"codigo", "etapa", "campo", "evidencia", "reparo"} <= set(item)
            ]
            self._transition_if_possible(
                request_id,
                None,
                Estado.STEM_GENERATED,
                "HAILA_LLM",
                "núcleo reutilizado de checkpoint",
                {"checkpoint": True},
            )
            return nucleo, flags

        # A nucleus repair invalidates the prior nucleus and its distractors.
        feedback = list((repair or {}).get("payload", {}).get("flags", []))
        source = (self.repo.latest_artifact(request_id, "REGENERATION_SOURCE") or {}).get("payload", {})
        previous_stem = source.get("previous_stem")
        if previous_stem:
            feedback.append({"codigo": "regeneracao_manual", "etapa": "NUCLEO", "campo": "enunciado",
                             "evidencia": "Crie cenário diferente do anterior: " + previous_stem[:3000],
                             "reparo": "NUCLEO"})
        try:
            nucleo, prov = stem_generator(req["specification"], referencia, feedback)
        except ValueError:
            self.repo.increment_attempt(request_id, "stem")
            raise
        self.repo.increment_attempt(request_id, "stem")
        self.repo.save_artifact(request_id, "STEM", nucleo.to_dict(), prov)
        self._transition_if_possible(
            request_id,
            None,
            Estado.STEM_GENERATED,
            "HAILA_LLM",
            "núcleo gerado",
            prov,
        )

        flags = avaliar_nucleo(nucleo, referencia.texto) + flags_nucleo_iwf(nucleo)
        if previous_stem and _candidate_key(previous_stem) == _candidate_key(nucleo.enunciado):
            flags.append(RedFlag("enunciado_repetido_na_regeneracao", "NUCLEO", "enunciado",
                                 "enunciado coincide com o da solicitação anterior", "NUCLEO"))
        if flags:
            payload = [f.to_dict() for f in flags]
            self.repo.record_flags(request_id, payload)
            self.repo.save_artifact(
                request_id,
                "STEM_QUALITY_FLAGS",
                payload,
                {"blocking_policy": "strict_before_slm"},
            )

        self.repo.save_artifact(
            request_id,
            "STEM_CHECKPOINT",
            nucleo.to_dict(),
            {
                **prov,
                "locked": True,
                "quality_flags": [f.to_dict() for f in flags],
                "policy": "retry_nucleus_before_local_incremental_completion",
            },
        )
        return nucleo, flags

    def _load_pool(self, request_id: str) -> list[DistratorGerado]:
        checkpoint = self.repo.latest_artifact(request_id, "DISTRACTOR_POOL_CHECKPOINT")
        repair = self._last_repair(request_id)
        if repair is not None and (checkpoint is None or checkpoint["id"] < repair["id"]):
            raw = repair["payload"].get("retained_pool", [])
        else:
            raw = (checkpoint or {}).get("payload", [])
        pool: list[DistratorGerado] = []
        vistos = set()
        for item in raw:
            try:
                candidato = DistratorGerado(**item)
            except TypeError:
                continue
            key = _candidate_key(candidato.texto)
            if key and key not in vistos:
                vistos.add(key)
                pool.append(candidato)
        return pool

    def _rejected_texts(self, request_id: str) -> list[str]:
        out = []
        vistos = set()
        kinds = (
            "DISTRACTOR_CANDIDATE_REJECTED",
            "DISTRACTOR_CANDIDATE_REJECTED_SEMANTIC",
            "DISTRACTOR_CANDIDATE_REJECTED_QUALITY",
        )
        core = self._last_repair(request_id, "NUCLEO")
        for kind in kinds:
            for artifact in self.repo.artifacts_by_kind(request_id, kind):
                if core is not None and artifact["id"] < core["id"]:
                    continue
                texto = str((artifact.get("payload") or {}).get("texto") or "").strip()
                key = _candidate_key(texto)
                if texto and key not in vistos:
                    vistos.add(key)
                    out.append(texto)
        for repair in self.repo.artifacts_by_kind(request_id, "DETERMINISTIC_REPAIR"):
            if core is None or repair["id"] > core["id"]:
                out.extend(repair["payload"].get("rejected_texts", []))
        return out

    def _grow_pool(
        self,
        request_id: str,
        req: dict,
        nucleo: NucleoQuestao,
        distractor_generator,
        feedback: list[dict[str, Any]],
        pool: list[DistratorGerado],
    ) -> tuple[list[DistratorGerado], list[dict[str, Any]]]:
        """Grow the persistent bank until four active candidates exist.

        Candidates beyond the first four that arrive in the *same already-paid
        batch* are preserved as a small reserve bank. We never make an extra SLM
        call just to create reserves. If the quality gate later removes one active
        candidate, a reserve is promoted before another Qwen call is considered.
        """
        no_progress_limit = max(
            2,
            int(os.getenv("HAILA_INCREMENTAL_MAX_NO_PROGRESS", "4")),
        )
        bank_max = max(4, int(os.getenv("HAILA_DISTRACTOR_BANK_MAX", "6")))
        no_progress = 0
        round_no = 0
        rejected = self._rejected_texts(request_id)
        known = {_candidate_key(d.texto) for d in pool}
        rejected_keys = {_candidate_key(x) for x in rejected}

        while len(pool) < 4:
            round_no += 1
            missing = 4 - len(pool)
            avoid = [d.texto for d in pool] + rejected
            try:
                if hasattr(distractor_generator, "generate_candidates"):
                    candidates, prov = distractor_generator.generate_candidates(
                        nucleo,
                        feedback,
                        target_count=missing,
                        avoid_texts=avoid,
                        max_samples=1,
                    )
                else:
                    candidates, prov = distractor_generator(nucleo, feedback)
            except ValueError as exc:
                self.repo.increment_attempt(request_id, "distractor")
                self.repo.save_artifact(
                    request_id,
                    "DISTRACTOR_BATCH_ERROR",
                    {"message": str(exc)[:1200], "missing": missing},
                    {"round": round_no, "pool_size": len(pool)},
                )
                feedback = rl.merge_feedback(feedback, [
                    {
                        "codigo": "lote_sem_candidato_utilizavel",
                        "etapa": "DISTRATORES",
                        "campo": "saida_slm",
                        "evidencia": str(exc)[:700],
                        "reparo": "DISTRATORES",
                    }
                ])
                no_progress += 1
                if no_progress >= no_progress_limit:
                    raise DistractorStalled(
                        "SLM local ficou sem progresso; "
                        f"pool preservado={len(pool)}/4 após {round_no} rodadas"
                    ) from exc
                continue

            self.repo.increment_attempt(request_id, "distractor")
            self.repo.save_artifact(
                request_id,
                "DISTRACTOR_BATCH",
                [d.to_dict() for d in candidates],
                {**prov, "round": round_no, "missing_before": missing},
            )

            accepted_this_round = 0
            round_feedback: list[dict[str, Any]] = []
            for index, candidato in rl.prioritize_candidates(nucleo, pool, candidates, feedback):
                if len(pool) >= bank_max:
                    self.repo.save_artifact(
                        request_id,
                        "DISTRACTOR_CANDIDATE_UNUSED_CAPACITY",
                        candidato.to_dict(),
                        {
                            "round": round_no,
                            "index": index,
                            "reason": "candidate_bank_capacity_reached",
                            "bank_max": bank_max,
                        },
                    )
                    continue

                key = _candidate_key(candidato.texto)
                if not key or key in known or key in rejected_keys:
                    continue

                flags = _candidate_flags(nucleo, candidato)
                if flags:
                    rejected.append(candidato.texto)
                    rejected_keys.add(key)
                    flag_payload = [
                        _flag_dict(flag, candidato.texto)
                        for flag in flags
                    ]
                    round_feedback.extend(flag_payload)
                    self.repo.record_flags(request_id, flag_payload)
                    self.repo.save_artifact(
                        request_id,
                        "DISTRACTOR_CANDIDATE_REJECTED",
                        candidato.to_dict(),
                        {
                            "round": round_no,
                            "index": index,
                            "flags": flag_payload,
                            "source": prov,
                        },
                    )
                    continue

                role = "active" if len(pool) < 4 else "reserve"
                known.add(key)
                pool.append(candidato)
                accepted_this_round += 1
                self.repo.save_artifact(
                    request_id,
                    (
                        "DISTRACTOR_CANDIDATE_ACCEPTED"
                        if role == "active"
                        else "DISTRACTOR_CANDIDATE_RESERVE"
                    ),
                    candidato.to_dict(),
                    {
                        "round": round_no,
                        "index": index,
                        "role": role,
                        "source": prov,
                    },
                )
                self.repo.save_distractor_pool(
                    request_id,
                    pool,
                    {
                        "round": round_no,
                        "accepted_total": len(pool),
                        "active_count": min(len(pool), 4),
                        "reserve_count": max(0, len(pool) - 4),
                        "required": 4,
                        "bank_max": bank_max,
                    },
                )

            if accepted_this_round:
                no_progress = 0
            else:
                no_progress += 1
            if round_feedback:
                rejected_for_jev = list(dict.fromkeys(
                    item["alternativa_rejeitada"] for item in round_feedback
                    if item.get("alternativa_rejeitada")
                ))
                round_feedback.extend(assist_jev_repair(self.repo, request_id, nucleo, rejected_for_jev))
            feedback = rl.merge_feedback(feedback, round_feedback)

            if no_progress >= no_progress_limit:
                raise DistractorStalled(
                    "SLM local produziu lotes, mas nenhum candidato novo foi aceito; "
                    f"pool preservado={len(pool)}/4"
                )

        return pool, feedback


    def _quality_gate_pool(
        self,
        request_id: str,
        req: dict,
        nucleo: NucleoQuestao,
        distractor_generator,
        pool: list[DistratorGerado],
        feedback: list[dict[str, Any]],
    ) -> tuple[
        list[DistratorGerado],
        list[dict[str, Any]],
        list[RedFlag],
        dict[str, Any],
    ]:
        """Validate terminology, plausibility and answer uniqueness locally.

        Only the affected candidate is removed. Existing active candidates and
        reserves survive. Reserves are promoted before another local SLM call,
        which avoids recomputation. The gate never calls the remote stem LLM.
        """
        enabled = os.getenv(
            "HAILA_DISTRACTOR_QUALITY_GATE",
            os.getenv("HAILA_LOCAL_SEMANTIC_GATE", "1"),
        ) == "1"
        validator = None
        if hasattr(distractor_generator, "validate_candidates_quality"):
            validator = distractor_generator.validate_candidates_quality
        elif hasattr(distractor_generator, "validate_candidates_semantically"):
            validator = distractor_generator.validate_candidates_semantically

        if not enabled:
            return pool, feedback, [], {
                "enabled": False,
                "verified": False,
                "reason": "disabled_by_env",
            }

        if validator is None:
            raise RuntimeError("Auditor local dos distratores indisponível; nenhuma questão foi liberada.")

        max_repairs = max(
            0,
            int(os.getenv("HAILA_DISTRACTOR_QUALITY_MAX_REPAIRS", "3")),
        )
        repairs = 0
        checks = 0
        warnings: list[RedFlag] = []
        rejected_total = 0

        while True:
            if len(pool) < 4:
                pool, feedback = self._grow_pool(
                    request_id,
                    req,
                    nucleo,
                    distractor_generator,
                    feedback,
                    pool,
                )

            proposed = rl.promote_reserves(nucleo, pool)
            if proposed != pool:
                previous_keys = {_candidate_key(d.texto) for d in pool[:4]}
                for i, candidate in enumerate(proposed[:4]):
                    if _candidate_key(candidate.texto) not in previous_keys:
                        self.repo.save_artifact(request_id, "DISTRACTOR_RESERVE_PROMOTED",
                            candidate.to_dict(), {"reason": "group_repair_before_semantic_audit",
                            "promoted_to_index": i, "policy": rl.VERSION})
                pool = proposed
                self.repo.save_distractor_pool(request_id, pool,
                    {"policy": rl.VERSION, "reason": "group_repair_before_semantic_audit"})
            current = list(pool[:4])
            checks += 1
            rejections, provenance = validator(nucleo, current)
            payload = {
                "check": checks,
                "repair_cycle": repairs,
                "candidates": [d.to_dict() for d in current],
                "rejections": rejections,
            }
            self.repo.save_artifact(
                request_id,
                "DISTRACTOR_QUALITY_GATE",
                payload,
                provenance,
            )
            # Alias retained for old diagnostics/front-end readers.
            self.repo.save_artifact(
                request_id,
                "DISTRACTOR_SEMANTIC_GATE",
                payload,
                {**provenance, "compatibility_alias": True},
            )

            if provenance.get("enabled") is False:
                raise RuntimeError("Auditor local dos distratores indisponível; nenhuma questão foi liberada.")
            if provenance.get("parse_ok") is not True:
                warnings = [
                    RedFlag(
                        "auditoria_qualidade_distratores_inconclusiva",
                        "DISTRATORES",
                        "alternativas",
                        "o auditor local não devolveu JSON válido; é necessário tentar novamente",
                        "DISTRATORES",
                    )
                ]
                return pool, feedback, warnings, {
                    "enabled": True,
                    "verified": False,
                    "parse_ok": False,
                    "checks": checks,
                    "repairs": repairs,
                    "rejected_total": rejected_total,
                    "active_count": min(len(pool), 4),
                    "reserve_count": max(0, len(pool) - 4),
                }

            rejected_indices = {
                int(item.get("indice"))
                for item in rejections
                if isinstance(item, dict)
                and str(item.get("indice", "")).lstrip("-").isdigit()
                and 0 <= int(item.get("indice")) < len(current)
            }
            if not rejected_indices:
                for idx, candidato in enumerate(current):
                    self.repo.save_artifact(
                        request_id,
                        "DISTRACTOR_CANDIDATE_VALIDATED_QUALITY",
                        candidato.to_dict(),
                        {
                            "check": checks,
                            "index": idx,
                            "criteria": provenance.get("criterios", []),
                            "gate": provenance,
                        },
                    )
                return pool, feedback, [], {
                    "enabled": True,
                    "verified": True,
                    "parse_ok": True,
                    "checks": checks,
                    "repairs": repairs,
                    "rejected_total": rejected_total,
                    "active_count": 4,
                    "reserve_count": max(0, len(pool) - 4),
                }

            # The local budget limits work on one nucleus, not release quality.
            # The orchestrator schedules another repair/nucleus, never delivery.
            if repairs >= max_repairs:
                for item in rejections:
                    if not isinstance(item, dict):
                        continue
                    try:
                        idx = int(item.get("indice"))
                    except (TypeError, ValueError):
                        continue
                    if idx not in rejected_indices:
                        continue
                    candidato = current[idx]
                    code = str(item.get("codigo") or "qualidade_distrator")
                    motivo = str(item.get("motivo") or "distrator requer revisão humana")
                    warnings.append(
                        RedFlag(
                            f"distrator_{code}",
                            "DISTRATORES",
                            f"distratores[{idx}]",
                            f"{candidato.texto}: {motivo}"[:700],
                            "DISTRATORES",
                        )
                    )
                return pool, feedback, warnings, {
                    "enabled": True,
                    "verified": False,
                    "parse_ok": True,
                    "checks": checks,
                    "repairs": repairs,
                    "rejected_total": rejected_total + len(rejected_indices),
                    "active_count": 4,
                    "reserve_count": max(0, len(pool) - 4),
                    "reason": "repair_budget_exhausted_blocking",
                }

            round_feedback: list[dict[str, Any]] = []
            rejected_keys = set()
            for item in rejections:
                if not isinstance(item, dict):
                    continue
                try:
                    idx = int(item.get("indice"))
                except (TypeError, ValueError):
                    continue
                if idx not in rejected_indices:
                    continue
                candidato = current[idx]
                rejected_keys.add(_candidate_key(candidato.texto))
                code = str(item.get("codigo") or "implausivel")
                motivo = str(
                    item.get("motivo")
                    or "candidato não atende aos critérios de qualidade do distrator"
                )
                feedback_item = {
                    "codigo": f"distrator_{code}",
                    "etapa": "DISTRATORES",
                    "campo": f"distratores[{idx}]",
                    "evidencia": motivo[:700],
                    "reparo": "DISTRATORES",
                    "alternativa_rejeitada": candidato.texto,
                }
                round_feedback.append(feedback_item)
                self.repo.save_artifact(
                    request_id,
                    "DISTRACTOR_CANDIDATE_REJECTED_QUALITY",
                    candidato.to_dict(),
                    {
                        "check": checks,
                        "repair_cycle": repairs + 1,
                        "quality_code": code,
                        "reason": motivo[:700],
                        "gate": provenance,
                    },
                )
                # Compatibility with v2 diagnostics.
                if code in {"segunda_resposta", "equivalente_gabarito"}:
                    self.repo.save_artifact(
                        request_id,
                        "DISTRACTOR_CANDIDATE_REJECTED_SEMANTIC",
                        candidato.to_dict(),
                        {
                            "check": checks,
                            "semantic_code": code,
                            "reason": motivo[:700],
                            "gate": provenance,
                            "compatibility_alias": True,
                        },
                    )

            rejected_total += len(rejected_keys)
            repairs += 1
            active_before = list(pool[:4])
            reserves_before = list(pool[4:])
            reserve_keys_before = {_candidate_key(d.texto) for d in reserves_before}
            pool = [d for d in pool if _candidate_key(d.texto) not in rejected_keys]
            for promoted_index, candidato in enumerate(pool[:4]):
                if _candidate_key(candidato.texto) not in reserve_keys_before:
                    continue
                self.repo.save_artifact(
                    request_id,
                    "DISTRACTOR_RESERVE_PROMOTED",
                    candidato.to_dict(),
                    {
                        "check": checks,
                        "repair_cycle": repairs,
                        "promoted_to_index": promoted_index,
                        "reason": "quality_rejection_replacement",
                        "rejected_active_count": len(rejected_keys),
                        "active_before": [d.texto for d in active_before],
                    },
                )
            self.repo.save_distractor_pool(
                request_id,
                pool,
                {
                    "quality_gate_check": checks,
                    "repair_cycle": repairs,
                    "accepted_total": len(pool),
                    "active_count": min(len(pool), 4),
                    "reserve_count": max(0, len(pool) - 4),
                    "required": 4,
                    "quality_rejections": len(rejected_keys),
                },
            )
            feedback = rl.merge_feedback(feedback, round_feedback)
            # The next loop promotes existing reserves automatically. Only when
            # fewer than four remain will _grow_pool call the local SLM again.

    def _select_four(self, nucleo, distractor_generator, pool):
        if len(pool) < 4:
            raise ValueError("pool persistente ainda não contém quatro candidatos")
        # Only the first four have passed the final quality gate. Reserves are
        # intentionally not eligible for final selection until promoted/audited.
        return list(pool[:4]), {
            "modelo": "quality_verified_active_pool",
            "indices_selecionados": [0, 1, 2, 3],
            "reserve_count": max(0, len(pool) - 4),
        }

    def _executar(self, request_id, rag, stem_generator, distractor_generator,
                  red_flag_analyzer, jev_evaluator=None):
        started = time.monotonic()
        while True:
            result = self._executar_attempt(request_id, rag, stem_generator,
                distractor_generator, red_flag_analyzer, jev_evaluator)
            if not result.get("retry"):
                return result
            # Yield between attempts so an unlimited Studio run does not rely
            # on a single HTTP connection lasting indefinitely. The next POST
            # uses the persisted repair marker and the same request.
            if time.monotonic() - started >= 120:
                return {"request_id": request_id, "state": Estado.BLOCKED_BY_RED_FLAGS.value,
                        "retry_pending": True, "repair_target": result["target"]}

    def _executar_attempt(
        self,
        request_id: str,
        rag,
        stem_generator,
        distractor_generator,
        red_flag_analyzer,
        jev_evaluator=None,
    ) -> dict:
        req = self.repo.get_request(request_id)
        current = Estado(req["state"])
        if current == Estado.GENERATION_COMPLETED:
            version = self.repo.latest_version(request_id)
            return {
                "request_id": request_id,
                "version": version,
                "state": Estado.GENERATION_COMPLETED.value,
                "red_flags": [],
                "resumed": True,
            }
        if current == Estado.REJECTED_BY_RED_FLAGS:
            block = max((b for b in [self.repo.latest_artifact(request_id, "DETERMINISTIC_BLOCK"), self.repo.latest_artifact(request_id, "DISTRACTOR_QUALITY_BLOCK")] if b), key=lambda b: b["id"], default=None)
            return {"request_id": request_id, "state": current.value,
                    "red_flags": (block or {}).get("payload", {}).get("flags", []),
                    "error": "Questão bloqueada pelo controle de qualidade. Nenhum item foi liberado."}
        if current in {Estado.ATTEMPTS_EXHAUSTED, Estado.GENERATION_FAILED}:
            raise RuntimeError(
                "solicitação antiga já está em estado terminal; crie uma nova para usar o pipeline sustentável"
            )

        referencia = self._load_reference(request_id, req, rag)
        req = self.repo.get_request(request_id)
        try:
            nucleo, stem_warnings = self._load_or_generate_stem(
                request_id, req, referencia, stem_generator)
        except ValueError as exc:
            flag = RedFlag("formatacao_quebrada", "NUCLEO", "saida_llm",
                           str(exc)[:500], "NUCLEO")
            self.repo.record_flags(request_id, [flag.to_dict()])
            return self._block_and_plan(request_id, [flag])
        if stem_warnings:
            return self._block_and_plan(request_id, stem_warnings)

        referencia2 = self._load_distractor_reference(request_id, req["specification"], rag, nucleo)
        if referencia2 is not None:
            nucleo = replace(nucleo, contexto_distratores=referencia2.texto[:1200])

        pool = self._load_pool(request_id)
        recent_repair = self._last_repair(request_id)
        repair_payload = (recent_repair or {}).get("payload", {})
        feedback: list[dict[str, Any]] = repair_payload.get("flags", []) + repair_payload.get("jev_hints", [])
        try:
            pool, feedback = self._grow_pool(
                request_id,
                req,
                nucleo,
                distractor_generator,
                feedback,
                pool,
            )
            pool, feedback, quality_gate_warnings, quality_gate_summary = self._quality_gate_pool(
                request_id,
                req,
                nucleo,
                distractor_generator,
                pool,
                feedback,
            )
        except DistractorStalled as exc:
            flag = RedFlag("lote_sem_candidato_utilizavel", "DISTRATORES", "saida_slm",
                           str(exc)[:500], "DISTRATORES")
            self.repo.record_flags(request_id, [flag.to_dict()])
            return self._block_and_plan(request_id, [flag], pool=self._load_pool(request_id), nucleus=nucleo)

        if quality_gate_warnings:
            self.repo.record_flags(request_id, [f.to_dict() for f in quality_gate_warnings])
            return self._block_and_plan(request_id, quality_gate_warnings, pool=pool, gate="local_semantic")

        selected, selection_prov = self._select_four(
            nucleo,
            distractor_generator,
            pool,
        )
        full_flags = avaliar_distratores(nucleo, selected)
        if full_flags:
            # Candidate-level validation should already have removed almost all
            # of these. We keep them visible and do not reset the whole question.
            payload = [f.to_dict() for f in full_flags]
            self.repo.record_flags(request_id, payload)
            self.repo.save_artifact(
                request_id,
                "DISTRACTOR_SET_QUALITY_FLAGS",
                payload,
                {"policy": "localized_no_full_reset"},
            )

        self.repo.save_artifact(
            request_id,
            "DISTRACTORS",
            [d.to_dict() for d in selected],
            {
                "modelo": getattr(distractor_generator, "model", "slm"),
                "modo_incremental": True,
                "candidate_bank_size": len(pool),
                "selection": selection_prov,
                "legacy_attempt_limit_used_as_terminal": False,
            },
        )
        self._transition_if_possible(
            request_id,
            None,
            Estado.DISTRACTORS_GENERATED,
            "HAILA_SLM",
            "quatro distratores válidos reunidos incrementalmente",
            {
                "candidate_bank_size": len(pool),
                "selected": 4,
            },
        )

        questao = montar_item(nucleo, selected, request_id)
        item_flags = avaliar_item(questao)
        if item_flags:
            payload = [f.to_dict() for f in item_flags]
            self.repo.record_flags(request_id, payload)
            return self._block_and_plan(request_id, item_flags, pool=pool, nucleus=nucleo)

        version = self.repo.add_version(
            request_id,
            questao,
            {
                "rag_id": referencia.id,
                "llm": stem_generator.model,
                "slm": distractor_generator.model,
                "pipeline": "sustainable-quality-v4-directed-repair",
                "rag2_id": referencia2.id if referencia2 else None,
                "rag2_source_ids": referencia2.metadados.get("fontes_ids", []) if referencia2 else [],
                "candidate_bank_size": len(pool),
            },
        )
        self._transition_if_possible(
            request_id,
            version["id"],
            Estado.ITEM_ASSEMBLED,
            "HAILA_ASSEMBLER",
            "item montado a partir de checkpoints",
            {"candidate_bank_size": len(pool)},
        )

        warnings: list[RedFlag] = (
            list(stem_warnings)
            + list(full_flags)
            + list(quality_gate_warnings)
        )
        deterministic_flags, deterministic_prov = red_flag_analyzer(
            questao,
            req["specification"],
            referencia.to_dict(),
        )
        self.repo.save_artifact(
            request_id,
            "DETERMINISTIC_RED_FLAGS",
            [f.to_dict() for f in deterministic_flags],
            {
                **deterministic_prov,
                "policy": "blocking_before_release_v3",
            },
        )
        if deterministic_flags:
            payload = [f.to_dict() for f in deterministic_flags]
            self.repo.record_flags(request_id, payload)


        # Deterministic rules are release gates, not advisory warnings.
        # Keep the assembled version as audit evidence; never return it as a
        # completed question or invoke a semantic judge on this blocked item.
        blocking_flags = list(stem_warnings) + list(full_flags) + list(deterministic_flags)
        if blocking_flags:
            return self._block_and_plan(request_id, blocking_flags, version["id"], pool, nucleus=nucleo, question=questao)

        jev_completed = False
        if jev_evaluator is not None:
            try:
                jev_result, jev_prov = jev_evaluator(
                    questao,
                    req["specification"],
                    referencia.to_dict(),
                )
                self.repo.save_artifact(
                    request_id,
                    "JEV_SEMANTIC_EVALUATION",
                    jev_result,
                    jev_prov,
                )
                jev_completed = True
                jev_flags = jev_evaluator.blocking_flags(jev_result)
                if jev_flags:
                    payload = [f.to_dict() for f in jev_flags]
                    self.repo.record_flags(request_id, payload)
                    warnings.extend(jev_flags)
            except Exception as exc:
                self.repo.save_artifact(
                    request_id,
                    "JEV_ERROR",
                    {
                        "type": type(exc).__name__,
                        "message": str(exc)[:800],
                    },
                    {
                        "provider": "typesafe",
                        "mode": getattr(jev_evaluator, "mode", "unknown"),
                    },
                )
                if getattr(jev_evaluator, "fail_policy", "continue") == "error":
                    raise

        warning_payload = [f.to_dict() for f in warnings]
        self.repo.save_artifact(
            request_id,
            "QUALITY_SUMMARY",
            {
                "warnings": warning_payload,
                "warning_count": len(warning_payload),
                "candidate_bank_size": len(pool),
                "stem_locked": True,
                "jev_completed": jev_completed,
                "distractor_quality_gate": quality_gate_summary,
                "active_distractors": min(len(pool), 4),
                "reserve_distractors": max(0, len(pool) - 4),
            },
            {
                "policy": "professor_final_decision",
                "full_regeneration_on_warning": False,
            },
        )

        self._transition_if_possible(
            request_id,
            version["id"],
            Estado.GENERATION_COMPLETED,
            "HAILA_QUALITY",
            (
                "geração concluída com alertas preservados para revisão humana"
                if warning_payload
                else "geração concluída sem alertas automáticos"
            ),
            {
                "warning_count": len(warning_payload),
                "candidate_bank_size": len(pool),
                "stem_reused": self.repo.latest_artifact(request_id, "STEM_CHECKPOINT") is not None,
            },
        )
        return {
            "request_id": request_id,
            "version": version,
            "state": Estado.GENERATION_COMPLETED.value,
            "red_flags": warning_payload,
            "quality_warnings": warning_payload,
            "candidate_bank_size": len(pool),
            "active_distractors": min(len(pool), 4),
            "reserve_distractors": max(0, len(pool) - 4),
            "distractor_quality_gate": quality_gate_summary,
            "stem_locked": True,
        }


def montar_item(
    nucleo: NucleoQuestao,
    distratores: list[DistratorGerado],
    seed: str,
) -> dict[str, Any]:
    itens = [(nucleo.resposta_correta, None)] + [
        (d.texto, i) for i, d in enumerate(distratores)
    ]
    rnd = random.Random(hashlib.sha256(seed.encode()).hexdigest())
    rnd.shuffle(itens)
    correta = next(i for i, (_, origem) in enumerate(itens) if origem is None)
    rastreio = [
        {"indice_final": i, "distrator_origem": origem}
        for i, (_, origem) in enumerate(itens)
        if origem is not None
    ]
    return {
        "exame": "ENADE",
        "enunciado": nucleo.enunciado,
        "alternativas": [x[0] for x in itens],
        "correta": correta,
        "explicacao": nucleo.explicacao,
        "competencia": nucleo.competencia,
        "habilidade": nucleo.habilidade,
        "objeto_conhecimento": nucleo.objeto_conhecimento,
        "tem_imagem": nucleo.tem_imagem,
        "recurso_visual": nucleo.recurso_visual,
        "rastreio_distratores": rastreio,
    }


