"""Análise lexical e diferenças pareadas, somente versões finais; sem modelos."""
import argparse, csv, json, math, re, statistics as st
from collections import Counter
from pathlib import Path
ARMS=("qwen_rag2","smollm3_rag2","qwen_sem_rag2")
def read(p):return json.loads(p.read_text())
def tokens(s):return re.findall(r"\w+|[^\w\s]",s.casefold())
def grams(t,n):return Counter(tuple(t[i:i+n]) for i in range(len(t)-n+1))
def bleu(h,refs):
    h=tokens(h);refs=[tokens(x) for x in refs]
    if not h or not refs:return None
    rl=min(map(len,refs),key=lambda x:(abs(x-len(h)),x));ps=[]
    for k in range(1,min(4,len(h))+1):
        hc=grams(h,k);rc=Counter()
        for r in refs:rc|=grams(r,k)
        m=sum((hc&rc).values());t=sum(hc.values())
        p=(m+1)/(t+1) if k>1 else m/t
        if not p:return 0.
        ps.append(math.log(p))
    return math.exp(min(0,1-rl/len(h))+st.mean(ps))
def selfbleu(xs):
    return st.mean(bleu(x,xs[:i]+xs[i+1:]) for i,x in enumerate(xs)) if len(xs)>1 else None
def rows(p):
    if not p.exists():return {}
    with p.open() as f:return {r["id"]:r for r in csv.DictReader(f)}
def numeric(x):
    try:v=float(x);return v if math.isfinite(v) else None
    except (ValueError,TypeError):return None
def main():
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,default=Path("runtime/campanha-pareada-rf-final"));a=p.parse_args();root=a.root
    ids=[f.stem for f in sorted((root/"pares").glob("Q*.json")) if read(f).get("final")]
    lex={};allmetrics={};case_rows=[]
    for arm in ARMS:
        questions=[];ds=[];data={}
        ev=rows(root/"avaliacao"/arm/"metricas.csv");cos=rows(root/"avaliacao"/arm/"cosseno.csv")
        for cid in ids:
            r=read(root/arm/"casos"/(cid+".json"));v=r["history"]["latest_version"];q=v["question"];questions.append(q["enunciado"])
            ds.extend(x for i,x in enumerate(q["alternativas"]) if i!=q["correta"])
            merged={}
            for tbl in (ev,cos):
                if cid in tbl:
                    if tbl[cid]["versao"]!=v["id"]:raise ValueError("Avaliação de versão incompatível: "+cid)
                    merged.update({k:numeric(x) for k,x in tbl[cid].items() if k not in ("id","tema","versao")})
            data[cid]=merged;case_rows.append({"id":cid,"braco":arm,"versao":v["id"],**merged})
        lex[arm]={"n":len(questions),"self_bleu4_enunciados":selfbleu(questions),"self_bleu4_distratores":selfbleu(ds),"duplicate_distractor_rate_banco":(len(ds)-len(set(" ".join(tokens(x)) for x in ds)))/len(ds) if ds else None}
        allmetrics[arm]=data
    diffs=[]
    for arm in ARMS[1:]:
        a=allmetrics["qwen_rag2"];b=allmetrics[arm]
        for k in sorted(set().union(*(set(x) for x in a.values())) if a else set()):
            v=[b[c].get(k)-a[c].get(k) for c in ids if a[c].get(k) is not None and b[c].get(k) is not None]
            if v:diffs.append({"contraste":arm+" - qwen_rag2","metrica":k,"n_pares":len(v),"delta_medio":st.mean(v),"delta_mediano":st.median(v),"dp_delta":st.stdev(v) if len(v)>1 else None,"positivos":sum(x>0 for x in v),"negativos":sum(x<0 for x in v),"empates":sum(x==0 for x in v)})
    if diffs:
        with (root/"diferencas_pareadas.csv").open("w",newline="") as f:w=csv.DictWriter(f,list(diffs[0]));w.writeheader();w.writerows(diffs)
    if case_rows:
        with (root/"metricas_integradas_pareadas.csv").open("w",newline="") as f:w=csv.DictWriter(f,sorted(set().union(*(r.keys() for r in case_rows))));w.writeheader();w.writerows(case_rows)
    (root/"lexicais_pareadas.json").write_text(json.dumps(lex,indent=2,ensure_ascii=False))
    print(json.dumps(lex,indent=2,ensure_ascii=False))
if __name__=="__main__":main()
