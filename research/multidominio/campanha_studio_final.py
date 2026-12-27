"""Fresh, checkpointed 100-item campaign through the *same* Studio API.

Use --plano multidominio for 10 topics x 10, or --plano pareado for the
100 original specifications (no old nuclei or alternatives are reused).
No synthetic human evaluations; jury recommendations never change the
generation outcome. No credentials serialized by this runner.
"""
import argparse
import collections
import csv
import fcntl
import hashlib
import json
import re
import statistics
import time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

BUILD = "20261224-directed-repair-v2"
BASE = Path("runtime")
TOPICS = [
    ("Anomalias de isolamento em transações", "Distinguir anomalias de isolamento em transações concorrentes com resultados de leitura explícitos."),
    ("Concorrência, condições de corrida, mutexes e semáforos", "Analisar acesso concorrente a estado compartilhado e escolher um mecanismo de sincronização adequado."),
    ("Complexidade de algoritmos", "Analisar a complexidade assintótica de um algoritmo com entradas e operações definidas."),
    ("Pilhas, filas, árvores e tabelas hash", "Selecionar ou analisar uma estrutura de dados a partir de operações concretas."),
    ("Modelo relacional e normalização", "Identificar dependências funcionais, chaves e anomalias de atualização em um esquema relacional."),
    ("TCP, UDP e comunicação fim a fim", "Comparar TCP e UDP considerando requisitos explícitos de entrega, ordenação e sobrecarga."),
    ("Confidencialidade, integridade e disponibilidade", "Identificar propriedades de segurança e controles aplicáveis a um cenário concreto."),
    ("Engenharia de requisitos", "Distinguir requisitos funcionais e não funcionais a partir de um cenário de software."),
    ("Testes de software", "Selecionar níveis de teste e interpretar evidências de verificação sem confundir cobertura com ausência de defeitos."),
    ("Aprendizado supervisionado e não supervisionado", "Distinguir paradigmas de aprendizagem e avaliar condições de generalização a partir dos dados disponíveis."),
]
TERMINAL = {"GENERATION_COMPLETED", "GENERATION_FAILED", "REJECTED_BY_RED_FLAGS", "ATTEMPTS_EXHAUSTED"}
COMPLETE = "GENERATION_COMPLETED"


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2))
    tmp.replace(path)


def read(path):
    return json.loads(path.read_text())


def plan(mode):
    if mode == "pareado":
        root = BASE / "campanha-original-hibrida-jev113/fixtures"
        paths = sorted(root.glob("Q*.json"))
        if len(paths) != 100:
            raise SystemExit("São necessárias as 100 especificações da campanha anterior.")
        specs = [read(p)["specification"] for p in paths]
    else:
        specs = [{
            "curso": "Computação", "exame": "ENADE", "componente": "ESPECIFICO",
            "objeto_conhecimento": topic, "objetivo_pedagogico": objective, "dificuldade": 3,
            "restricoes": ["Use um cenário original, concreto e autossuficiente.",
                           "Explicite premissas necessárias para uma única resposta correta."]
        } for _ in range(10) for topic, objective in TOPICS]
    allowed = {"curso", "exame", "componente", "objeto_conhecimento", "objetivo_pedagogico",
               "dificuldade", "competencia", "habilidade", "restricoes"}
    return {f"Q{i+1:03d}": {**{k:v for k,v in spec.items() if k in allowed},
                            "solicitante_id": f"campanha-studio-final-{mode}-Q{i+1:03d}",
                            "max_tentativas": 0, "max_tentativas_distratores": 0}
            for i, spec in enumerate(specs)}


def call(url, path, data=None):
    req = Request(url+path, data=None if data is None else json.dumps(data).encode(),
                  headers={"Content-Type":"application/json"})
    with urlopen(req, timeout=1800) as response:
        return json.load(response)


def load_row(out, cid, spec):
    p = out / "casos" / (cid+".json")
    return p, read(p) if p.exists() else {"case_id": cid, "specification": spec,
                                          "request_ids": [], "generation_seconds": 0.0}


def generate(url, out, cid, spec, retry_failed=False):
    p, row = load_row(out, cid, spec)
    if row["specification"] != spec:
        raise SystemExit(f"{cid}: especificação mudou; use outro diretório.")
    if not row["request_ids"]:
        request = call(url, "/requests", spec)
        row["request_ids"].append(request["id"])
        write(p, row)
    while True:
        rid = row["request_ids"][-1]
        history = call(url, f"/requests/{rid}")
        state = history["request"]["state"]
        row["history"] = history
        row["status"] = state
        write(p, row)
        if state == COMPLETE:
            print(cid, state, flush=True)
            return
        if state in TERMINAL:
            if retry_failed and not row.get("technical_retry_used"):
                row.setdefault("prior_histories", []).append(history)
                new = call(url, "/requests", spec)
                row["request_ids"].append(new["id"])
                row["technical_retry_used"] = True
                write(p, row)
                continue
            print(cid, state, "preservado; não contado como concluído", flush=True)
            return
        started = time.monotonic()
        try:
            result = call(url, f"/requests/{rid}/generate", {})
        finally:
            row["generation_seconds"] += round(time.monotonic()-started, 4)
            write(p, row)
        print(cid, result.get("state"), "retomando" if result.get("retry_pending") else "", flush=True)


def judge(url, out, cid, spec):
    p, row = load_row(out, cid, spec)
    if not row["request_ids"] or row.get("status") != COMPLETE:
        return
    rid = row["request_ids"][-1]
    h = call(url, f"/requests/{rid}")
    v = (h.get("latest_version") or {}).get("id")
    done = [a for a in h.get("artifacts", []) if a["kind"]=="JURY_LLM_EVALUATION"
            and a["payload"].get("version_id") == v
            and str(a["payload"].get("evaluation",{}).get("status","")).lower() in {"completed","complete","concluida"}]
    if not done:
        call(url, f"/requests/{rid}/jury-evaluation", {"force": False})
    row["history"] = call(url, f"/requests/{rid}")
    write(p, row)
    print(cid, "júri registrado", flush=True)


def norm(s):
    return " ".join(re.findall(r"\w+", str(s).casefold()))


def metrics(out, limit):
    paths = sorted((out/"casos").glob("Q*.json"))[:limit]
    rows = []
    questions = []
    distractors = []
    codes = collections.Counter()
    for p in paths:
        r = read(p)
        h = r.get("history", {})
        all_artifacts = h.get("artifacts", [])
        trace = h.get("quality_trace", {})
        m = trace.get("metrics", {})
        latest = h.get("latest_version") or {}
        complete = r.get("status") == COMPLETE
        q = latest.get("question", {}) if complete else {}
        if q:
            questions.append(norm(q["enunciado"]))
            distractors += [norm(x) for i,x in enumerate(q["alternativas"]) if i != q["correta"]]
        codes.update([f.get("code","") for f in h.get("red_flags",[])])
        jev = [a["payload"] for a in all_artifacts if a["kind"]=="JEV_DISTRACTOR_REPAIR"]
        jury = next((a["payload"] for a in reversed(all_artifacts) if a["kind"]=="JURY_LLM_EVALUATION"
                     and a["payload"].get("version_id")==latest.get("id")), {})
        evaluation = jury.get("evaluation", {})
        def token_sum(kind, field, token):
            values = []
            for artifact in all_artifacts:
                if artifact["kind"] != kind:
                    continue
                prov = artifact.get("provenance", {})
                if kind == "DISTRACTOR_BATCH":
                    prov = prov.get("slm") or prov
                values.append((prov.get(field) or {}).get(token))
            values = [v for v in values if isinstance(v,(int,float))]
            return sum(values) if values else None
        rows.append({
            "id": r["case_id"], "tema": r["specification"]["objeto_conhecimento"],
            "status": r.get("status","REGISTRADA"), "request_id": (r["request_ids"] or [""])[-1],
            "versao": latest.get("id"), "liberada": int(complete),
            "red_flags_finais": trace.get("final_warning_count") if complete else None,
            "red_flags_historicas": len(h.get("red_flags",[])),
            "tentativas_nucleo": m.get("stem_attempts"), "lotes_distratores": m.get("slm_calls"),
            "lotes_com_inferencia_slm": sum(a["kind"]=="DISTRACTOR_BATCH" and bool(a.get("provenance", {}).get("slm")) for a in all_artifacts),
            "reparos": m.get("deterministic_repairs"), "candidatos": m.get("candidates_generated"),
            "rejeicoes_estruturais": m.get("structural_rejections"), "rejeicoes_qualidade": m.get("quality_rejections"),
            "reservas_promovidas": trace.get("reserve_promotion_count"),
            "segundos_geracao_cliente": r.get("generation_seconds"),
            "rag1": sum(a["kind"]=="REFERENCE" for a in all_artifacts),
            "rag2": sum(a["kind"]=="REFERENCE_DISTRACTORS" for a in all_artifacts),
            "jev_diagnosticos": sum(a.get("status")=="completed" for a in jev),
            "jev_indisponivel": sum(a.get("status")=="unavailable" for a in jev),
            "llm_tokens_entrada_observados": token_sum("STEM","token_usage_remote","prompt_tokens"),
            "llm_tokens_saida_observados": token_sum("STEM","token_usage_remote","completion_tokens"),
            "slm_tokens_entrada_observados": token_sum("DISTRACTOR_BATCH","token_usage_local","input_tokens"),
            "slm_tokens_saida_observados": token_sum("DISTRACTOR_BATCH","token_usage_local","output_tokens"),
            "juri_estado": evaluation.get("status"), "juri_recomendacao": evaluation.get("final_action"),
            "juri_acordo": jury.get("summary",{}).get("agreement_rate"),
        })
    completed = [r for r in rows if r["liberada"]]
    times = [r["segundos_geracao_cliente"] for r in completed]
    result = {"planejadas": limit, "registradas": len(rows), "liberadas": len(completed),
              "taxa_liberacao": len(completed)/limit, "estados": dict(collections.Counter(r["status"] for r in rows)),
              "liberadas_com_rf_final": sum(bool(r["red_flags_finais"]) for r in completed),
              "tempo_medio_geracao_cliente_s": statistics.mean(times) if times else None,
              "tempo_mediano_geracao_cliente_s": statistics.median(times) if times else None,
              "enunciados_duplicados_exatos": len(questions)-len(set(questions)),
              "distratores_duplicados_exatos": len(distractors)-len(set(distractors)),
              "distratores_total": len(distractors),
              "jev_diagnosticos": sum(r["jev_diagnosticos"] for r in rows),
              "jev_indisponivel": sum(r["jev_indisponivel"] for r in rows),
              "juri_recomendacoes": dict(collections.Counter(str(r["juri_recomendacao"] or "NAO_AVALIADA") for r in completed)),
              "rf_historicas_por_codigo": dict(codes),
              "nota":"Liberação determinística não equivale a aprovação docente. Tempos do cliente incluem chamadas e espera; tokens observados podem excluir chamadas sem uso registrado."}
    write(out/"resumo.json", result)
    if rows:
        with (out/"metricas.csv").open("w",newline="") as stream:
            w=csv.DictWriter(stream, fieldnames=list(rows[0]))
            w.writeheader();w.writerows(rows)
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--casos", type=int, choices=range(1,101), default=100)
    p.add_argument("--plano", choices=["multidominio","pareado"], default="multidominio")
    p.add_argument("--fase", choices=["gerar","juri","metricas"], default="gerar")
    p.add_argument("--url", default="http://127.0.0.1:8000")
    p.add_argument("--retentar-falhas", action="store_true", help="uma nova solicitação por falha terminal, preservando a antiga")
    p.add_argument("--piloto-q016", action="store_true", help="testa somente Q016 em diretório separado da campanha definitiva")
    args = p.parse_args()
    limit = 1 if args.piloto_q016 else args.casos
    out = BASE / ("campanha-studio-final-v2-" + args.plano + ("-piloto-q016" if args.piloto_q016 else ""))
    out.mkdir(parents=True, exist_ok=True)
    with (out/".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.fase == "metricas":
            metrics(out,limit)
            return
        specs=plan(args.plano)
        if args.piloto_q016:
            specs = {"Q016": specs["Q016"]}
        specs = {cid: {**spec, "solicitante_id": spec["solicitante_id"].replace(
            "campanha-studio-final-", "campanha-studio-final-v2-" + ("piloto-" if args.piloto_q016 else ""), 1)}
            for cid, spec in specs.items()}
        health=call(args.url,"/health")
        if health.get("build") != BUILD or not health.get("rag2_enabled") or health.get("rag_mode")!="hybrid":
            raise SystemExit("Backend incorreto: reinicie a versão final com RAG híbrido.")
        if health.get("slm_backend")!="qwen" or not health.get("slm_adapter_loaded"):
            raise SystemExit("Campanha exige o Qwen + LoRA configurado.")
        if not health.get("jev_repair",{}).get("enabled"):
            raise SystemExit("Ative HAILA_JEV_REPAIR_ENABLED=1 para manter o protocolo.")
        protocol={"plan":args.plano,"specs_sha256":hashlib.sha256(json.dumps(specs,sort_keys=True).encode()).hexdigest(),
                  "build":BUILD,"slm":health.get("slm_base_model"),"rag_mode":health.get("rag_mode"),
                  "jev_repair":health.get("jev_repair",{}).get("model"),
                  "jury_profile":health.get("jury_profile_id")}
        manifest=out/"protocolo.json"
        if manifest.exists() and read(manifest)!=protocol:
            raise SystemExit("Protocolo divergente: não misturar campanhas.")
        write(manifest,protocol);write(out/"especificacoes.json",specs)
        try:
            for cid,spec in list(specs.items())[:limit]:
                if args.fase=="gerar": generate(args.url,out,cid,spec,args.retentar_falhas)
                else: judge(args.url,out,cid,spec)
        except HTTPError as e:
            print(f"HTTP {e.code}: execução pausada, checkpoints preservados. Retome o mesmo comando.",flush=True)
            raise SystemExit(1)
        except (URLError, TimeoutError) as e:
            print(f"Falha de conexão ({type(e).__name__}); verifique backend antes de retomar.",flush=True)
            raise SystemExit(1)
        finally:
            metrics(out,limit)


if __name__=="__main__":
    main()
