"""Diagnóstico separado para o ZIP dos dez pares exploratórios de novembro."""
import argparse
import json
import re
import zipfile
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from calcular import embed, sha, write_csv

def main():
    p = argparse.ArgumentParser()
    for name in ("arquivo","modelo","tokenizer","saida"):
        p.add_argument(name,type=Path)
    a = p.parse_args()
    entries = {}
    with zipfile.ZipFile(a.arquivo) as z:
        for n in z.namelist():
            match = re.fullmatch(r"registros/(par-\d+)-(qwen|smollm3)\.json",n)
            if not match:
                continue
            pair,model = match.groups()
            r = json.loads(z.read(n))
            q = r.get("question") if model == "qwen" else ((r.get("history") or {}).get("latest_version") or {}).get("question")
            entries.setdefault(pair,{})[model] = q
    if len(entries) != 10 or any(set(q) != {"qwen","smollm3"} for q in entries.values()):
        p.error("esperados dez pares do piloto original")
    valid = {k:v for k,v in sorted(entries.items()) if all(v.values())}
    texts = [t for pair in valid.values() for q in pair.values() for t in q["alternativas"]]
    v = embed(texts,a.modelo,a.tokenizer)
    data = []
    for pair,qs in valid.items():
        same = qs["qwen"]["enunciado"].strip() == qs["smollm3"]["enunciado"].strip()
        for name,q in qs.items():
            g = q["correta"]
            if not isinstance(g,int) or not 0 <= g < 5 or len(q["alternativas"]) != 5:
                raise ValueError(pair)
            for i,d in enumerate(q["alternativas"]):
                if i != g:
                    data.append(dict(par=pair,modelo=name,enunciado_identico=same,alternativa="ABCDE"[i],
                        cosseno_gabarito=float(np.clip(v[d] @ v[q["alternativas"][g]],-1,1))))
    a.saida.mkdir(parents=True,exist_ok=True)
    write_csv(a.saida/"piloto_distratores.csv",data)
    groups = {name:[r["cosseno_gabarito"] for r in data if r["modelo"]==name] for name in ("qwen","smollm3")}
    summary = {"pares_no_arquivo":len(entries),"pares_com_duas_questoes":len(valid),
               "pares_com_enunciado_identico":sum(1 for pair in valid if any(r["enunciado_identico"] for r in data if r["par"]==pair)),
               "sha256":{k:sha(getattr(a,k)) for k in ("arquivo","modelo","tokenizer")},
               "modelos":{k:dict(n=len(x),media=float(np.mean(x)),mediana=float(np.median(x)),
                                p10=float(np.percentile(x,10)),p90=float(np.percentile(x,90))) for k,x in groups.items()}}
    (a.saida/"piloto_resumo.json").write_text(json.dumps(summary,indent=2)+"\n")
    fig,ax = plt.subplots(figsize=(8,4),layout="constrained")
    ax.boxplot(list(groups.values()),vert=False,tick_labels=["Qwen","SmolLM3"],patch_artist=True,
               boxprops={"facecolor":"#D9CDF7"},medianprops={"color":"#432886","linewidth":2})
    ax.set_title(f"Piloto de novembro · {len(valid)} pares com duas questões")
    ax.set_xlabel("Similaridade cosseno: distrator × gabarito")
    ax.grid(axis="x",alpha=.25)
    ax.spines[["right","top"]].set_visible(False)
    fig.savefig(a.saida/"piloto_grafico.pdf")

if __name__ == "__main__":
    main()
