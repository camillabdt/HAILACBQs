"""Optional, free Jev 1.13 diagnosis only for deterministic distractor rejections.

Never releases an item or overrides a deterministic flag. No automatic remote
retry after an error; the local pipeline remains operational.
"""
from __future__ import annotations

import json
import math
import os
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError

URL = "https://opencode.ai/inference/systemone/v1/systemone"
MODEL = "jev-1.13-free"
RUBRIC = {
    "incorreto": "O distrator é inequivocamente incorreto no cenário, sem equivaler ao gabarito?",
    "plausivel": "O distrator representa um erro conceitual plausível e do mesmo domínio?",
    "distinto": "O distrator é conceitualmente distinto da resposta correta?",
}
GUIDANCE = {
    "incorreto": "Use um conceito realmente incorreto no cenário.",
    "plausivel": "Use um erro conceitual real, plausível e do mesmo domínio.",
    "distinto": "Evite sinônimos, traduções e paráfrases do gabarito.",
}


def runtime_status():
    return {
        "enabled": os.getenv("HAILA_JEV_REPAIR_ENABLED", "0") == "1",
        "configured": bool(os.getenv("OPENCODE_API_KEY", "").strip()),
        "model": MODEL,
        "mode": "diagnostico_apenas_apos_red_flag_deterministica",
    }


def check(key, state, criteria):
    payload = {
        "model": MODEL, "state": state,
        "questions": {
            k: {"type": "noul", "instructions": v, "criteria": {
                "true": "O critério está atendido.", "false": "O critério não está atendido."
            }} for k, v in criteria.items()
        },
    }
    req = Request(URL, data=json.dumps(payload, ensure_ascii=False).encode(),
                  headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
                  method="POST")
    started = time.perf_counter()
    with urlopen(req, timeout=45) as response:
        raw = json.load(response)
    if raw.get("model") != MODEL or set(raw.get("answers", {})) != set(criteria):
        raise ValueError("Modelo ou conjunto de critérios inválido")
    usage = raw.get("usage") or {}
    if usage.get("cost") != 0 or usage.get("opencode", {}).get("billing_source") != "free":
        raise ValueError("Resposta não confirmou faturamento gratuito")
    scores = {k: a.get("noul") for k, a in raw["answers"].items()}
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
           or not 0 <= v <= 1 for v in scores.values()):
        raise ValueError("Escore inválido")
    return {"scores": scores, "usage": usage, "seconds": round(time.perf_counter()-started, 4)}


def assist(repo, rid, nucleus, rejected):
    """A single batched call for rejected candidates, max two per request.
    The fixed threshold only selects hints; it is NOT an approval criterion.
    """
    status = runtime_status()
    if not status["enabled"] or not rejected:
        return []
    prior = repo.artifacts_by_kind(rid, "JEV_DISTRACTOR_REPAIR")
    if len(prior) >= 2 or any(a["payload"].get("status") == "unavailable" for a in prior):
        return []
    if not status["configured"]:
        repo.save_artifact(rid, "JEV_DISTRACTOR_REPAIR", {"status": "unavailable", "reason": "missing_key"}, status)
        return []
    rejected = rejected[:4]
    criteria = {
        f"d{i}_{k}": f"Para o distrator d{i}: {v}"
        for i in range(len(rejected)) for k, v in RUBRIC.items()
    }
    state = {"enunciado": nucleus.enunciado, "gabarito": nucleus.resposta_correta,
             "explicacao": nucleus.explicacao, "referencia": nucleus.contexto_distratores,
             "distratores": {f"d{i}": item for i, item in enumerate(rejected)}}
    try:
        result = check(os.environ["OPENCODE_API_KEY"], state, criteria)
    except Exception as exc:
        # Never record credential, provider response body or exception message.
        repo.save_artifact(rid, "JEV_DISTRACTOR_REPAIR", {
            "status": "unavailable", "reason": f"HTTP {exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
        }, status)
        return []
    hints = []
    for k, guidance in GUIDANCE.items():
        if any(score < .8 for name, score in result["scores"].items() if name.endswith("_"+k)):
            hints.append({"codigo": "jev_sugestao_" + k, "etapa": "DISTRATORES",
                          "campo": "candidatos_rejeitados", "evidencia": guidance,
                          "reparo": "DISTRATORES"})
    repo.save_artifact(rid, "JEV_DISTRACTOR_REPAIR", {
        "status": "completed", "rejected": rejected, **result, "hints": hints
    }, {**status, "threshold_for_hints": .8, "release_gate": False})
    return hints


def repair_instruction(feedback):
    codes = {f.get("codigo") for f in feedback or []}
    hints = [v for k, v in GUIDANCE.items() if "jev_sugestao_" + k in codes]
    return (" Diagnóstico auxiliar: " + " ".join(hints)) if hints else ""
