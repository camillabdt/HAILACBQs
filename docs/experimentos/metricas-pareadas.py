"""Recalcula os indicadores principais: python3 metricas-pareadas.py itens.csv."""
import csv
import json
import statistics
import sys


def metrics(path):
    with open(path, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    models = ("qwen", "smollm3")
    pairs = {(row["modelo"], row["id"]): row for row in rows}
    ids = sorted({row["id"] for row in rows})
    if not ids or len(rows) != len(pairs) or set(pairs) != {
        (model, case) for model in models for case in ids
    }:
        raise ValueError("Cada ID deve ocorrer exatamente uma vez em cada modelo.")
    for case in ids:
        hashes = [pairs[model, case]["sha256"] for model in models]
        if not hashes[0] or hashes[0] != hashes[1]:
            raise ValueError(f"Núcleos incompatíveis: {case}")
    result = {"pares": len(ids), "modelos": {}}
    for model in models:
        arm = [pairs[model, case] for case in ids]
        if any(r["estado"] not in {
            "aprovada_jev", "orcamento_encerrado", "entrada_incompativel"
        } for r in arm):
            raise ValueError(f"Campanha incompleta: {model}")
        evaluated = sum(int(r["avaliacoes_jev"]) > 0 for r in arm)
        times = [float(r["segundos_slm_registrados"]) for r in arm
                 if r["segundos_slm_registrados"]]
        result["modelos"][model] = {
            "avaliados": evaluated, "sem_avaliacao": len(arm) - evaluated,
            "aprovados": sum(r["estado"] == "aprovada_jev" for r in arm),
            "mediana_slm_s": statistics.median(times) if times else None,
        }
    field = "primeiro_plausibilidade_conjunto"
    matched = [
        (q, m) for case in ids
        for q, m in [(pairs["qwen", case], pairs["smollm3", case])]
        if q["versao_jev_primeira"]
        and q["versao_jev_primeira"] == m["versao_jev_primeira"]
        and q[field] and m[field]
    ]
    result["pares_com_plausibilidade_comparavel"] = len(matched)
    result["plausibilidade_media"] = {
        model: statistics.mean(float(pair[i][field]) for pair in matched)
        if matched else None for i, model in enumerate(models)
    }
    return result


if __name__ == "__main__":
    print(json.dumps(metrics(sys.argv[1]), ensure_ascii=False, indent=2))
