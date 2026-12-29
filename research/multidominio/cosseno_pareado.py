#!/usr/bin/env python3
"""Cosseno semântico E5 das 50 questões congeladas; não usa serviços de julgamento.
Executar na raiz do HAILA com PYTHONPATH=backend.
"""
import argparse, csv, json, os, statistics
from pathlib import Path
from haila.rag_semantic import E5Encoder, EMBEDDING

p=argparse.ArgumentParser()
p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--casos",type=int,choices=range(1,51),default=50)
a=p.parse_args()
src=a.source/"casos"
out=a.out
out.mkdir(parents=True,exist_ok=True)
items=[]
for i in range(1,a.casos+1):
    cid=f"Q{i:03}"
    r=json.loads((src/(cid+".json")).read_text())
    assert r["status"]=="GENERATION_COMPLETED",cid
    v=r["history"]["latest_version"];q=v["question"]
    assert len(q["alternativas"])==5 and 0<=q["correta"]<5,cid
    items.append((cid,v["id"],q))
model=os.getenv("HAILA_RAG_EMBED_MODEL",EMBEDDING)
if model != "intfloat/multilingual-e5-small":
    raise SystemExit("Modelo diferente do estudo anterior: configure intfloat/multilingual-e5-small.")
encoder=E5Encoder(model,os.getenv("HAILA_RAG_EMBED_REVISION") or None,"cpu")
texts=[]
for _,_,q in items:
    opts=q["alternativas"];texts.extend(["passage: "+opts[q["correta"]],*["passage: "+x for i,x in enumerate(opts) if i!=q["correta"]]])
vec=encoder.encode(texts)
rows=[]
for j,(cid,vid,q) in enumerate(items):
    vs=[float(x) for x in vec[j*5+1:j*5+5]@vec[j*5]]
    rows.append({"id":cid,"versao":vid,"cosine_media":statistics.mean(vs),**{f"cosine_d{i+1}":v for i,v in enumerate(vs)}})
    print(cid,round(rows[-1]["cosine_media"],4),flush=True)
with (out/"cosseno.csv").open("w",encoding="utf-8",newline="") as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
v=[r["cosine_media"] for r in rows]
summary={"modelo":model,"revision":encoder.revision,"device":"cpu","n":len(v),"media":statistics.mean(v),"mediana":statistics.median(v),"dp":statistics.stdev(v) if len(v)>1 else None,"min":min(v),"max":max(v),"nota":"Cosseno E5 normalizado, gabarito x quatro distratores, média por questão. Não mede correção ou plausibilidade."}
(out/"cosseno_resumo.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False))
print(json.dumps(summary,indent=2,ensure_ascii=False))
