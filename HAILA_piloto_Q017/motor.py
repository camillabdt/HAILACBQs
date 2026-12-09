"""Experimento local de distratores com núcleos congelados."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import sys
import time
import unicodedata

ROOT = Path(__file__).resolve().parent
ARMS = ("qwen", "smollm3")
PILOT = {"Q001", "Q002", "Q003"}
THRESHOLD = 0.8
DONE = {"aprovada_jev", "orcamento_encerrado", "entrada_incompativel", "avaliada_extra"}
CRITERIA = {
    "gabarito_unico": "O gabarito está correto, responde integralmente ao comando e é a única alternativa defensável?",
    "enunciado_claro": "O enunciado contém um comando claro e todas as informações essenciais?",
    "alinhamento": "A questão avalia diretamente a habilidade e o objetivo pedagógico especificados?",
    "plausibilidade_conjunto": "Os quatro distratores são plausíveis para quem comete erros conceituais típicos, permanecem incorretos e são distintos entre si?",
    "sem_ambiguidade": "A questão é respondível e não tem ambiguidade material?",
}

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def load(path):
    return json.loads(path.read_bytes())

def save(path, obj):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)

def cases(root=ROOT):
    manifest = load(root / "manifesto.json")
    records = {}
    for row in manifest["itens"]:
        cid = row["case_id"]
        if cid in records or cid not in {f"Q{i:03}" for i in range(1, 101)}:
            raise ValueError("ID inválido ou duplicado no manifesto")
        raw = (root / "nucleos" / (cid + ".json")).read_bytes()
        obj = json.loads(raw)
        if row["sha256"] != digest(raw) or obj["case_id"] != cid:
            raise ValueError(f"{cid} não corresponde ao manifesto")
        records[cid] = (row["sha256"], obj)
    if len(records) != 100:
        raise ValueError("Manifesto deve conter exatamente 100 núcleos")
    return dict(sorted(records.items()))

def key(s):
    return " ".join(unicodedata.normalize("NFKC", s).casefold().split())

def record_eval(judge, judge_checks, fixture, question):
    checks = dict(CRITERIA)
    for i, alt in enumerate(question["alternativas"]):
        if i == question["correta"]:
            continue
        checks[f"d{i}_incorreto"] = f"A alternativa de índice {i} (base zero) não responde corretamente ao comando, incluindo interpretações defensáveis, e não equivale ao gabarito?"
        checks[f"d{i}_plausivel"] = f"A alternativa de índice {i} (base zero) contém um erro conceitual plausível e está no mesmo nível das outras opções?"
        checks[f"d{i}_distinto"] = f"A alternativa de índice {i} (base zero) tem sentido diferente das demais alternativas?"
    spec = {k: fixture["specification"][k] for k in
            ("curso", "componente", "objetivo_pedagogico", "dificuldade",
             "competencia", "habilidade", "objeto_conhecimento", "restricoes")
            if k in fixture["specification"]}
    return judge_checks(judge, {"questao": question, "specification": spec},
                        checks, THRESHOLD)

def attempt(path, fixture, sha, protocol, gen, judge, api):
    stem = api["NucleoQuestao"](**fixture["stem"])
    cid = fixture["case_id"]
    if path.exists():
        r = load(path)
        if r["input_sha256"] != sha or r["protocol"] != protocol:
            raise RuntimeError("Entrada ou configuração mudou; use outra pasta de campanha.")
    else:
        r = {"case_id": cid, "backend": protocol["backend"], "input_sha256": sha,
             "area": (fixture["reference"].get("metadados") or {}).get("area_inferida"),
             "source_kind": fixture["source_kind"], "protocol": protocol,
             "reference_id": fixture["reference"]["id"], "status": "em_andamento",
             "stem_flags": [f.to_dict() for f in api["avaliar_nucleo"](stem, fixture["reference"]["texto"])],
             "batches": [], "judgments": [], "pool": [], "rejected": [], "errors": []}
        save(path, r)
    if r["status"] in DONE:
        return r["status"]
    r["status"] = "em_andamento"
    budget = protocol["batches"]
    while True:
        if len(r["pool"]) >= 4:
            ds = [api["DistratorGerado"](**d) for d in r["pool"][:4]]
            q = api["montar_item"](stem, ds, sha)
            q["exame"] = fixture["specification"].get("exame", "ENADE")
            if (q["enunciado"], q["alternativas"][q["correta"]], q["explicacao"]) != (
                stem.enunciado, stem.resposta_correta, stem.explicacao
            ):
                raise RuntimeError("O núcleo do item mudou.")
            flags = [f.to_dict() for f in (
                api["avaliar_distratores"](stem, ds) + api["avaliar_item"](q))]
            try:
                result = record_eval(judge, api["judge_checks"], fixture, q)
            except Exception as exc:
                r["errors"].append({"stage": "jev", "type": type(exc).__name__})
                r["status"] = "pausada_erro_tecnico"
                save(path, r)
                raise RuntimeError(f"{cid}: JEV falhou ({type(exc).__name__}). Repita para retomar.") from None
            r["judgments"].append({"question": q, "deterministic_flags": flags, **result})
            r["status"] = "avaliada_extra"
            r["question"] = q
            save(path, r)
            return r["status"]
            passed = all(v["pass"] for v in result["criteria"].values())
            if passed:
                r["status"] = "aprovada_jev"
                r["question"] = q
                save(path, r)
                return r["status"]

            rejected = {}
            for trace in q["rastreio_distratores"]:
                i = trace["indice_final"]
                failures = [k for k, v in result["criteria"].items()
                            if k.startswith(f"d{i}_") and not v["pass"]]
                if failures:
                    rejected[trace["distrator_origem"]] = failures
            if not rejected:
                # Falha global não identifica distrator culpado. Preserva o conjunto
                # avaliado no histórico; tenta trocar um candidato de cada vez.
                # Se o núcleo tiver problema, não o modifica nem força aprovação.
                idx = (len(r["judgments"]) - 1) % 4
                rejected[idx] = ["troca_exploratoria_apos_falha_global"]
            for idx, reasons in rejected.items():
                r["rejected"].append({"text": r["pool"][idx]["texto"], "reasons": reasons})
            r["pool"] = [d for i, d in enumerate(r["pool"]) if i not in rejected]
            save(path, r)

        if len(r["batches"]) >= budget:
            r["status"] = "orcamento_encerrado"
            save(path, r)
            return r["status"]

        avoid = [d["texto"] for d in r["pool"]] + [d["text"] for d in r["rejected"]][-12:]
        feedback = [{"codigo": "distrator_parafraseia_gabarito"
                     if any(k.endswith("_incorreto") for k in rej["reasons"])
                     else "qualidade_distrator", "alternativa_rejeitada": rej["text"],
                     "evidencia": ", ".join(rej["reasons"])}
                    for rej in r["rejected"][-6:]]
        started = time.perf_counter()
        try:
            if "seed_batch" in api:
                api["seed_batch"](stem, sha, len(r["batches"]))
            candidates, provenance = gen.generate_candidates(
                stem, feedback, target_count=4 - len(r["pool"]),
                avoid_texts=avoid, max_samples=1,
            )
        except Exception as exc:
            if (type(exc).__name__ == "SmolCandidateBatchError"
                or (type(exc) is ValueError and str(exc).startswith("Qwen não produziu candidato novo"))):
                candidates, provenance = [], getattr(exc, "provenance", {})
            elif type(exc) is ValueError and str(exc).startswith("Entrada SmolLM3 excede"):
                r["status"] = "entrada_incompativel"
                r["errors"].append({"stage": "slm_input", "type": type(exc).__name__})
                save(path, r)
                return r["status"]
            else:
                r["errors"].append({"stage": "slm", "type": type(exc).__name__})
                r["status"] = "pausada_erro_tecnico"
                save(path, r)
                raise RuntimeError(f"{cid}: SLM falhou ({type(exc).__name__}). Repita para retomar.") from None
        seconds = time.perf_counter() - started
        accepted = []
        seen = {key(d["texto"]) for d in r["pool"]} | {key(d["text"]) for d in r["rejected"]}
        for d in candidates:
            normalized = key(d.texto)
            if not normalized or normalized in seen or normalized == key(stem.resposta_correta):
                continue
            seen.add(normalized)
            ds = api["_candidate_flags"](stem, d)
            if ds:
                r["rejected"].append({"text": d.texto, "reasons": [f.codigo for f in ds]})
            else:
                accepted.append(d.to_dict())
        r["pool"].extend(accepted)
        r["batches"].append({"seconds": round(seconds, 5), "returned": len(candidates),
                             "accepted_structural": len(accepted), "provenance": provenance})
        save(path, r)
        print(f'{cid}: lote {len(r["batches"])}/{budget} | retornados={len(candidates)} | aceitos={len(accepted)} | pool={len(r["pool"])}/4', flush=True)

def api_and_models(backend):
    import haila
    overlay = Path("/opt/haila-overlay")
    if overlay.is_dir() and str(overlay) not in haila.__path__:
        haila.__path__.insert(0, str(overlay))
    from haila.contracts import NucleoQuestao, DistratorGerado
    from haila.generator import QwenDistractorGenerator
    from haila.jev import JevSemanticEvaluator, DEFAULT_ENDPOINT, DEFAULT_MODEL
    from haila.jev_repair_experiment import judge_checks
    from haila.orchestrator import montar_item, _candidate_flags
    from haila.slm_config import slm_backend, slm_base_model, resolve_adapter_path, adapter_is_complete
    from haila.structural import avaliar_nucleo, avaliar_item, avaliar_distratores

    if slm_backend() != backend:
        raise RuntimeError(f"Contêiner configurado para {slm_backend()}, esperado {backend}.")
    path = resolve_adapter_path(backend=backend)
    if not adapter_is_complete(path):
        raise RuntimeError("Adaptador LoRA ausente ou incompleto.")
    if backend == "qwen":
        gen = QwenDistractorGenerator(slm_base_model(backend), path)
    else:
        from haila.smollm3 import SmolLM3DistractorGenerator
        gen = SmolLM3DistractorGenerator(slm_base_model(backend), path)
    judge = JevSemanticEvaluator(api_key=os.getenv("TYPESAFE_API_KEY", ""),
                                endpoint=os.getenv("HAILA_JEV_ENDPOINT", DEFAULT_ENDPOINT),
                                model=os.getenv("HAILA_JEV_MODEL", DEFAULT_MODEL),
                                timeout_seconds=float(os.getenv("HAILA_JEV_TIMEOUT_SECONDS", "20")),
                                max_retries=0, mode="shadow", fail_policy="error")

    if backend == "qwen" or os.getenv("HAILA_SMOLLM3_ENGINE") != "llamacpp":
        import torch
    else:
        torch = None

    def seed_batch(stem, sha, ordinal):
        if torch is not None:
            torch.manual_seed(int(digest(f"{sha}:{ordinal}".encode())[:8], 16))
        if backend == "smollm3":
            smol_key = digest(json.dumps([stem.enunciado, stem.resposta_correta], ensure_ascii=False).encode())
            gen._sample_counts[smol_key] = ordinal

    return locals()

def run(arm, phase, batches, out, inputs):
    api = api_and_models(arm)
    gen, judge = api["gen"], api["judge"]
    # Carregamento inicial excluído da latência por questão.
    print(f"Carregando {arm} para a campanha; o primeiro carregamento pode demorar.", flush=True)
    gen._load()
    modules = {name: digest(Path(mod.__file__).read_bytes()) for name, mod in
               sys.modules.copy().items() if name in {"haila.contracts", "haila.generator", "haila.jev",
               "haila.jev_repair_experiment", "haila.orchestrator", "haila.structural",
               "haila.slm_config", "haila.smollm3", "haila.smollm3_cpu"} and getattr(mod, "__file__", None)}
    protocol = {"backend": arm, "batches": batches, "slm": gen.model, "judge": judge.model,
                "runner_sha256": digest(Path(__file__).read_bytes()), "code_sha256": modules,
                "adapter_sha256": {n: digest(p.read_bytes()) for n in
                                   ("adapter_config.json", "adapter_model.safetensors", "haila_inferencia.json")
                                   if (p := api["path"] / n).is_file()},
                "judge_threshold": THRESHOLD,
                "environment": {k: os.environ[k] for k in (
                    "HAILA_SMOLLM3_ENGINE", "HAILA_SMOLLM3_DEVICE", "HAILA_SMOLLM3_QUANTIZATION",
                    "HAILA_SMOLLM3_MAX_NEW_TOKENS", "HAILA_QWEN_MAX_NEW_TOKENS",
                    "HAILA_SLM_MAX_INPUT_TOKENS", "HAILA_SLM_THREADS", "HAILA_SLM_TEMPERATURE",
                    "HAILA_SLM_TOP_P") if k in os.environ}}
    work = out / arm
    work.mkdir(parents=True, exist_ok=True)
    with (out / "execucao.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for cid, (sha, fixture) in inputs.items():
            if phase == "piloto" and cid not in PILOT:
                continue
            print(f"{arm} {cid}: iniciando ou retomando", flush=True)
            state = attempt(work / (cid + ".json"), fixture, sha, protocol, gen, judge, api)
            print(f"{arm} {cid}: {state}", flush=True)

def quantile(values, p):
    v = sorted(values)
    if not v:
        return None
    i = (len(v) - 1) * p
    return round(v[math.floor(i)] + (v[math.ceil(i)] - v[math.floor(i)]) * (i % 1), 4)

def summary(inputs, out, phase):
    rows, data = [], {}
    selected = {cid: v for cid, v in inputs.items() if phase != "piloto" or cid in PILOT}
    for cid, (sha, _) in selected.items():
        for arm in ARMS:
            path = out / arm / (cid + ".json")
            r = load(path) if path.exists() else {}
            if r and (r["input_sha256"] != sha or r["backend"] != arm):
                raise ValueError(f"Proveniência incompatível: {path}")
            data[cid, arm] = r
            checks = r.get("judgments", [])
            first = checks[0] if checks else {}
            last = checks[-1] if checks else {}
            batches = r.get("batches", [])
            known_usage = [u for b in batches
                           if isinstance(u := b["provenance"].get("token_usage_local"), dict)
                           and all(isinstance(u.get(k), int) for k in ("input_tokens", "output_tokens"))]
            row = {"id": cid, "modelo": arm, "estado": r.get("status", "pendente"),
                   "area": r.get("area"), "sha256": sha,
                   "lotes_slm": len(batches),
                   "candidatos_retornados_slm": sum(b["returned"] for b in batches),
                   "aceitos_no_filtro_individual": sum(b["accepted_structural"] for b in batches),
                   "segundos_slm_registrados": round(sum(b["seconds"] for b in batches), 4) if batches else None,
                   "lotes_com_contagem_tokens": len(known_usage),
                   "tokens_slm_entrada_registrados": sum(u["input_tokens"] for u in known_usage) if known_usage else None,
                   "tokens_slm_saida_registrados": sum(u["output_tokens"] for u in known_usage) if known_usage else None,
                   "avaliacoes_jev": len(checks),
                   "segundos_jev_registrados": round(sum(c["seconds"] for c in checks), 4) if checks else None,
                   "erros_tecnicos_registrados": len(r.get("errors", [])),
                   "red_flags_nucleo": len(r["stem_flags"]) if r else None,
                   "red_flags_primeiro_item": len(first["deterministic_flags"]) if first else None,
                   "red_flags_ultimo_item": len(last["deterministic_flags"]) if last else None,
                   "primeiro_passou_jev": all(v["pass"] for v in first["criteria"].values()) if first else None,
                   "versao_jev_primeira": first.get("model_resolved"),
                   "versao_jev_ultima": last.get("model_resolved")}
            for k in CRITERIA:
                for moment, c in (("primeiro", first), ("ultimo", last)):
                    row[f"{moment}_{k}"] = c.get("criteria", {}).get(k, {}).get("probability_yes")
            rows.append(row)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "itens.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    result = {"entradas_por_modelo": len(selected), "limiar_jev": THRESHOLD,
              "modelos": {}, "pares": {},
              "nota": "Escores automáticos; não equivalem a avaliação docente. Tempos excluem RAG e LLM do núcleo, pausas e falhas sem duração registrada. Só escores iniciais pareados com a mesma versão confirmada do JEV entram nas diferenças."}
    for arm in ARMS:
        rs = [r for r in rows if r["modelo"] == arm]
        n = len(rs)
        approved = sum(r["estado"] == "aprovada_jev" for r in rs)
        last_flags = Counter(f["codigo"] for cid in selected
                             for c in data[cid, arm].get("judgments", [])[-1:]
                             for f in c["deterministic_flags"])
        result["modelos"][arm] = {
            "estados": dict(Counter(r["estado"] for r in rs)),
            "aprovadas_jev_por_entradas_planejadas": [approved, n],
            "com_primeiro_item_avaliado": sum(r["avaliacoes_jev"] > 0 for r in rs),
            "primeiro_passou_jev": sum(r["primeiro_passou_jev"] is True for r in rs),
            "versoes_jev_observadas": dict(Counter(c.get("model_resolved") or "nao_informada"
                                      for cid in selected for c in data[cid, arm].get("judgments", []))),
            "flags_ultimo_item_por_tipo": dict(last_flags),
        }
        for field in ("segundos_slm_registrados", "segundos_jev_registrados", "lotes_slm"):
            vs = [r[field] for r in rs if r["estado"] in DONE and r[field] is not None]
            result["modelos"][arm][field] = {"n": len(vs), "p50": quantile(vs, .5), "p90": quantile(vs, .9)}
    indexed = {(r["id"], r["modelo"]): r for r in rows}
    pairs = [(indexed[cid, "qwen"], indexed[cid, "smollm3"]) for cid in selected]
    result["pares"]["ambos_terminais"] = sum(x["estado"] in DONE and y["estado"] in DONE for x,y in pairs)
    result["pares"]["desfechos_terminais"] = {
        k: sum((x["estado"] == "aprovada_jev", y["estado"] == "aprovada_jev") == flags
               and x["estado"] in DONE and y["estado"] in DONE for x,y in pairs)
        for k, flags in {"ambos_aprovados": (True,True), "so_qwen": (True,False),
                         "so_smollm3": (False,True), "nenhum_aprovado": (False,False)}.items()}
    matched = [(x,y) for x,y in pairs
               if x["versao_jev_primeira"] and x["versao_jev_primeira"] == y["versao_jev_primeira"]]
    result["pares"]["primeiros_itens_mesma_versao_jev"] = len(matched)
    for k in CRITERIA:
        field = f"primeiro_{k}"
        vs = [x[field]-y[field] for x,y in matched if x[field] is not None and y[field] is not None]
        result["pares"][field] = {"n": len(vs), "media_qwen_menos_smollm3": round(statistics.mean(vs), 4) if vs else None}
    save(out / "resumo.json", result)
    print(f"Resumo: {out / 'resumo.json'}")

def check_pilot(out, inputs):
    for arm in ARMS:
        paths = [out / arm / (cid + ".json") for cid in sorted(PILOT)]
        if any(not p.is_file() for p in paths):
            raise SystemExit("Execute primeiro todo o piloto dos dois modelos.")
        rows = [load(p) for p in paths]
        if any(r.get("status") not in DONE or r.get("input_sha256") != inputs[r["case_id"]][0]
               for r in rows) or not any(r.get("status") == "aprovada_jev" for r in rows):
            raise SystemExit(f"Piloto {arm} incompleto ou sem questão aprovada pelo JEV; examine o resumo antes de escalar.")
    print("Piloto pronto para iniciar a campanha completa.")

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["run", "summary", "check-pilot", "verify"])
    ap.add_argument("--arm", choices=ARMS)
    ap.add_argument("--phase", choices=["piloto", "completo"], default="piloto")
    ap.add_argument("--batches", type=int, default=8)
    a = ap.parse_args()
    inputs = cases()
    out = ROOT / "resultados" / a.phase
    if a.action == "verify":
        print(f"{len(inputs)} núcleos conferidos por SHA-256.")
    elif a.action == "summary":
        summary(inputs, out, a.phase)
    elif a.action == "check-pilot":
        check_pilot(ROOT / "resultados" / "piloto", inputs)
    elif a.arm and a.batches > 0:
        try:
            run(a.arm, a.phase, a.batches, out, inputs)
        finally:
            summary(inputs, out, a.phase)
    else:
        ap.error("run requer --arm e --batches positivo")

if __name__ == "__main__":
    main()
