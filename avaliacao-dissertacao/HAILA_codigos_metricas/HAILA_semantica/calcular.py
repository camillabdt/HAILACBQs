"""Avaliação sem reexecutar a geração. Entrada: ZIP original do lote histórico."""
import argparse
import csv
import hashlib
import json
import re
import zipfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

REV = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def rows(archive):
    with zipfile.ZipFile(archive) as z:
        names = sorted(n for n in z.namelist() if re.search(r"/registros/HAILA-DISS-\d+\.json$", n))
        for n in names:
            h = json.loads(z.read(n))["history"]
            q = h["latest_version"]["question"]
            refs = [a["payload"]["texto"] for a in h["artifacts"] if a["kind"] == "REFERENCE"]
            assert len(refs) == 1 and refs[0].strip(), n
            g = q["correta"]
            assert len(q["alternativas"]) == 5 and isinstance(g, int) and 0 <= g < 5, n
            yield Path(n).stem, h["request"]["specification"]["objetivo_pedagogico"], refs[0], q

def write_csv(path, data):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(data[0]))
        w.writeheader()
        w.writerows(data)

def normalize(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)

def embed(texts, model, tokenizer):
    opt = ort.SessionOptions()
    opt.intra_op_num_threads = 4
    sess = ort.InferenceSession(str(model), opt, providers=["CPUExecutionProvider"])
    tok = Tokenizer.from_file(str(tokenizer))
    prefix, suffix = tok.encode("").ids
    pad = tok.token_to_id("<pad>")
    pool = {}
    jobs = []
    for t in dict.fromkeys(texts):
        ids = tok.encode(t, add_special_tokens=False).ids
        if not ids:
            raise ValueError("Texto vazio na entrada")
        for i in range(0, len(ids), 126):
            part = ids[i:i+126]
            jobs.append((t, [prefix, *part, suffix], len(part)))
    jobs.sort(key=lambda x: len(x[1]))
    for j in range(0, len(jobs), 16):
        batch = jobs[j:j+16]
        width = max(len(seq) for _, seq, _ in batch)
        x = np.array([seq + [pad] * (width-len(seq)) for _, seq, _ in batch], dtype=np.int64)
        m = np.array([[1]*len(seq)+[0]*(width-len(seq)) for _, seq, _ in batch], dtype=np.int64)
        y, = sess.run(["last_hidden_state"], {"input_ids": x, "attention_mask": m, "token_type_ids": np.zeros_like(x)})
        vecs = normalize((y * m[:, :, None]).sum(1) / m.sum(1)[:, None])
        for (t, _, weight), vec in zip(batch, vecs):
            pool[t] = pool.get(t, 0) + weight * vec
    return {t: normalize(v) for t, v in pool.items()}

def main():
    p = argparse.ArgumentParser()
    for key in ["arquivo", "modelo", "tokenizer", "saida"]:
        p.add_argument(key, type=Path)
    a = p.parse_args()
    records = list(rows(a.arquivo))
    if len(records) != 100 or len(set(r[0] for r in records)) != 100:
        p.error("esperados 100 registros distintos do lote histórico")
    texts = [t for _, obj, ref, q in records for t in (obj, ref, q["enunciado"], *q["alternativas"])]
    v = embed(texts, a.modelo, a.tokenizer)
    def cos(x,y):
        return float(np.clip(v[x] @ v[y], -1, 1))
    contexts, distractors = [], []
    for i, (rid, obj, ref, q) in enumerate(records):
        # Controle fixo: troca a referência pela primeira distinta na ordem circular.
        control = next(records[(i+j)%len(records)] for j in range(1,len(records)) if records[(i+j)%len(records)][2] != ref)
        contexts.append(dict(id=rid, controle_id=control[0], objetivo_referencia=cos(obj,ref),
                             enunciado_referencia=cos(q["enunciado"],ref), objetivo_controle=cos(obj,control[2])))
        for j, d in enumerate(q["alternativas"]):
            if j != q["correta"]:
                distractors.append(dict(id=rid, alternativa="ABCDE"[j], cosseno_gabarito=cos(d,q["alternativas"][q["correta"]])))
    a.saida.mkdir(parents=True, exist_ok=True)
    write_csv(a.saida/"contexto.csv", contexts)
    write_csv(a.saida/"distratores.csv", distractors)
    groups = {
        "objetivo_referencia":[r["objetivo_referencia"] for r in contexts],
        "objetivo_controle":[r["objetivo_controle"] for r in contexts],
        "enunciado_referencia":[r["enunciado_referencia"] for r in contexts],
        "cosseno_gabarito":[r["cosseno_gabarito"] for r in distractors],
        "diferenca_pareada":[r["objetivo_referencia"]-r["objetivo_controle"] for r in contexts],
    }
    def stats(x):
        return dict(n=len(x), media=float(np.mean(x)), **{k: float(np.percentile(x, q)) for k,q in
                    [("p10",10),("mediana",50),("p90",90)]})
    summary = {"revisao_modelo":REV,"sha256":{k:sha(getattr(a,k)) for k in ("arquivo","modelo","tokenizer")},
               "metricas":{k:stats(x) for k,x in groups.items()},
               "referencia_superou_controle":sum(x>0 for x in groups["diferenca_pareada"])}
    (a.saida/"resumo.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n")
    fig, ax = plt.subplots(1,2,figsize=(11,4.6),layout="constrained")
    fig.suptitle("HAILA · Similaridade semântica no lote histórico de novembro",weight="bold")
    bins = np.linspace(-0.3,1,27)
    ax[0].hist([groups["objetivo_referencia"],groups["objetivo_controle"]], bins=bins,
               label=["Referência recuperada","Referência trocada"],color=["#007A79","#B6A5E9"])
    ax[0].set_title("RAG · Objetivo e referência")
    ax[0].set_ylabel("Questões")
    ax[0].legend(frameon=False)
    ax[1].hist(groups["cosseno_gabarito"],bins=bins,color="#5B3BAD")
    ax[1].set_title("Distratores · Alternativa e gabarito")
    ax[1].set_ylabel("Distratores")
    for x in ax:
        x.set_xlabel("Similaridade cosseno")
        x.grid(axis="y",alpha=.2)
        x.spines[["right","top"]].set_visible(False)
        x.set_xlim(-.3,1)
    # Se valores saírem da janela inicial, preservar toda a distribuição.
    if any(min(groups[k]) < -.3 for k in ("objetivo_referencia","objetivo_controle","cosseno_gabarito")):
        raise ValueError("Ajuste o domínio do gráfico para mostrar todos os valores")
    for ext in ("pdf","png"):
        fig.savefig(a.saida/f"graficos.{ext}",dpi=180)

if __name__ == "__main__":
    main()
