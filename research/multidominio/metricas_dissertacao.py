"""Avaliação pós-hoc e ablação independente da campanha original. Não altera seus arquivos.
Execute na raiz do HAILA. CSV + JSON; nulos = não medidos.
"""
import argparse, csv, hashlib, json, math, os, re, statistics as st, sys, time
from collections import Counter
from pathlib import Path
ROOT=Path.cwd()
SOURCE=ROOT/"runtime/campanha-original-hibrida-jev113"
OUT=ROOT/"runtime/metricas-dissertacao-v1"
OLD=ROOT/"runtime/campanha-final"
ARMS=("qwen","smollm3")
TH=.8
def read(p): return json.loads(p.read_text())
def save(p,d):
    p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_suffix(".tmp"); t.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False));t.replace(p)
def digest(d):return hashlib.sha256(json.dumps(d,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def tokens(s):return re.findall(r"\w+|[^\w\s]",s.casefold())
def norm(s):return " ".join(tokens(s))
def avg(xs):
    xs=[x for x in xs if x is not None];return st.mean(xs) if xs else None
def ratio(a,b):return a/b if b else None
def distribution(xs):
    a=sorted(x for x in xs if x is not None)
    if not a:return {"n":0,"media":None,"mediana":None,"dp":None,"p90":None}
    return {"n":len(a),"media":st.mean(a),"mediana":st.median(a),"dp":st.stdev(a) if len(a)>1 else None,"p90":a[math.ceil(.9*len(a))-1]}
def ngrams(t,n):return Counter(tuple(t[i:i+n]) for i in range(len(t)-n+1))
def bleu(h,refs,n=4):
    # BLEU de sentença, suavização add-one para n>=2, ordem efetiva.
    h=tokens(h);refs=[tokens(r) for r in refs]
    if not h or not refs:return None
    ref_len=min((len(r) for r in refs),key=lambda x:(abs(x-len(h)),x))
    ps=[]
    for k in range(1,min(n,len(h))+1):
        hc=ngrams(h,k); rc=Counter()
        for r in refs:rc |= ngrams(r,k)
        match=sum((hc&rc).values()); total=sum(hc.values())
        p=(match+1)/(total+1) if k>1 else match/total
        if not p:return 0.
        ps.append(math.log(p))
    return math.exp(min(0,1-ref_len/len(h))+avg(ps))
def rouge(h,r):
    a,b=tokens(h),tokens(r);prev=[0]*(len(b)+1)
    for x in a:
        cur=[0]
        for j,y in enumerate(b):cur.append(prev[j]+1 if x==y else max(cur[-1],prev[j+1]))
        prev=cur
    return ratio(2*prev[-1],len(a)+len(b))
def selfbleu(xs):
    return avg([bleu(x,xs[:i]+xs[i+1:]) for i,x in enumerate(xs)]) if len(xs)>1 else None
def flags(xs):return Counter(f.get("codigo","desconhecida") for f in xs)
def usage(calls):
    u=[x.get("usage") or {} for x in calls]; c=[x["cost"] for x in u if isinstance(x.get("cost"),(int,float))]
    return {"chamadas":len(calls),"segundos":sum(x.get("seconds",0) for x in calls),
       "tokens_entrada":sum(x.get("input_tokens",x.get("prompt_tokens",0)) or 0 for x in u),
       "tokens_saida":sum(x.get("output_tokens",x.get("completion_tokens",0)) or 0 for x in u),
       "custo_reportado":sum(c) if c else None,"n_com_custo":len(c),"n_com_uso":sum(bool(x) for x in u)}
def selected(r):return r.get("selected") or {}
def distractors(q):return [x for i,x in enumerate(q["alternativas"]) if i!=q["correta"]]
def records(source=SOURCE,arms=ARMS):
    for arm in arms:
        for p in sorted((source/arm).glob("Q*.json")):
            r=read(p);yield arm,p.stem,r,read(source/"fixtures"/p.name) if (source/"fixtures"/p.name).exists() else {}
def writecsv(path,rows):
    if not rows:return
    path.parent.mkdir(parents=True,exist_ok=True)
    fields=sorted(set().union(*(r.keys() for r in rows)))
    with path.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
def report(source=SOURCE,out=OUT,arms=ARMS):
    rows=[]; criteria=[]; rfrows=[]; bank={}; summaries={}
    for arm,cid,r,f in records(source,arms):
        m=selected(r);q=m.get("question"); bs=r.get("batches",[]);ms=r.get("montagens",[])
        cs=[c for b in bs for c in b.get("candidates",[])]
        calls=[b["individual"] for b in bs if b.get("individual")]+[x[k] for x in ms for k in ("global","blind") if k in x]
        used=usage(calls); scores=m.get("global",{}).get("scores",{})
        for stage,items in (("candidato",cs),("montagem",ms)):
            for i,x in enumerate(items):
                for sev in ("blocking","alerts"):
                    for code,n in flags(x.get(sev,[])).items():rfrows.append(dict(modelo=arm,caso=cid,stage=stage,index=i,severidade=sev,codigo=code,n=n))
        for i,x in enumerate(ms):
            for k in ("global","blind"):
                for name,v in x.get(k,{}).get("scores",{}).items():criteria.append(dict(modelo=arm,caso=cid,montagem=i,etapa=k,criterio=name,escore=v,modelo_jev=x[k].get("model")))
        for i,x in enumerate(cs):
            for name,v in x.get("scores",{}).items():criteria.append(dict(modelo=arm,caso=cid,candidato=i,etapa="individual",criterio=name,escore=v))
        texts=[x for b in bs for x in b.get("texts",[])]
        ds=distractors(q) if q else []
        row=dict(modelo=arm,caso=cid,status=r["status"],tema=f.get("specification",{}).get("objeto_conhecimento"),montagens=len(ms),lotes=len(bs),regeneracoes=max(0,len(bs)-1),
          candidatos=len(texts),candidatos_rf=sum(bool(x.get("blocking")) for x in cs),
          candidatos_alerta=sum(bool(x.get("alerts")) for x in cs),montagens_rf=sum(bool(x.get("blocking")) for x in ms),montagens_alerta=sum(bool(x.get("alerts")) for x in ms),
          parser_erros=sum(bool(b.get("parser_error")) for b in bs),aprovada_c2=bool(m.get("estrita")),gabarito_confirmado=bool(m.get("tecnica")),
          aprovada_individual_global=bool(m.get("estrita")) and len(ds)==4 and all(any(c.get("text")==d and c.get("scores") and all(v>=TH for v in c["scores"].values()) for c in cs) for d in ds),
          rf_final=bool(m.get("blocking") or m.get("alerts")) if q else None,
          duplicatas_internas=len(ds)-len(set(map(norm,ds))) if q else None,
          alternativas=len(ds),gabarito_pos=q["correta"] if q else None,
          rag1_s=f.get("rag1_seconds"),rag2_s=f.get("rag2_seconds"),
          nucleo_llm_s=sum(a.get("seconds",0) for a in f.get("nucleus_attempts",[])) if f else None,
          slm_s=sum(b["generation"]["seconds"] for b in bs),slm_tokens_entrada=sum(b["generation"]["input_tokens"] for b in bs),slm_tokens_saida=sum(b["generation"]["output_tokens"] for b in bs),
          **{"jev_"+k:v for k,v in used.items()},**{"global_"+k:v for k,v in scores.items()})
        if q and r["status"]!="em_andamento":
            row["enunciado"]=q["enunciado"];row["gabarito"]=q["alternativas"][q["correta"]]
            row["distratores"]=json.dumps(ds,ensure_ascii=False)
            bank.setdefault(arm,[]).append((row,ds))
        extra=out/"semanticas"/arm/(cid+".json")
        if extra.exists() and q:
            e=read(extra)
            if e.get("item_sha")==digest([q,f]):row.update(e.get("metrics",{}))
        rows.append(row)
    for arm in arms:
        allr=[r for r in rows if r["modelo"]==arm];rr=[r for r in allr if r["status"]!="em_andamento"];selecteds=bank.get(arm,[])
        qtexts=[r["enunciado"] for r,ds in selecteds];dtexts=[d for r,ds in selecteds for d in ds]
        result=dict(registradas=len(allr),terminadas=len(rr),estados=dict(Counter(r["status"] for r in rr)),montadas=len(qtexts),
            pass_rate_c2=ratio(sum(r["aprovada_c2"] for r in rr),len(rr)),
            pass_rate_individual_global=ratio(sum(r["aprovada_individual_global"] for r in rr),len(rr)),
            red_flag_rate_montagens=ratio(sum(r["montagens_rf"] for r in rr),sum(r["montagens"] for r in rr)),
            red_flag_rate_final_qualquer=ratio(sum(bool(r["rf_final"]) for r in rr),sum(r["rf_final"] is not None for r in rr)),
            red_flag_rate_candidatos=ratio(sum(r["candidatos_rf"] for r in rr),sum(r["candidatos"] for r in rr)),
            distribuicao_flags=[dict(stage=k[0],severidade=k[1],codigo=k[2],n=v) for k,v in Counter((x["stage"],x["severidade"],x["codigo"]) for x in rfrows if x["modelo"]==arm for _ in range(x["n"])).items()],
            regeneration_rate=ratio(sum(r["regeneracoes"]>0 for r in rr),len(rr)),regeneracoes=distribution([r["regeneracoes"] for r in rr]),
            self_bleu4_enunciados=selfbleu(qtexts),self_bleu4_distratores=selfbleu(dtexts),
            duplicate_distractor_rate_interno=ratio(sum(r["duplicatas_internas"] for r,ds in selecteds),len(dtexts)),
            duplicate_distractor_rate_banco=ratio(len(dtexts)-len(set(map(norm,dtexts))),len(dtexts)),
            posicao_gabarito=dict(Counter(r["gabarito_pos"] for r,ds in selecteds)),
            custos_jev_reportados=sum(r["jev_custo_reportado"] for r in rr if r["jev_custo_reportado"] is not None) if any(r["jev_custo_reportado"] is not None for r in rr) else None)
        for k in sorted(set().union(*(r.keys() for r in rr)) if rr else set()):
            if k.startswith("global_") or k in ("slm_s","slm_tokens_entrada","slm_tokens_saida","jev_segundos","jev_tokens_entrada","jev_tokens_saida","cosine_media","faithfulness_adaptada","context_relevance_rag1_adaptada","context_relevance_rag2_adaptada","rquge","bertscore_f1","bleu1","bleu2","bleu3","bleu4","rouge_l"):
                result[k]=distribution([r.get(k) for r in rr])
        for k in ("cosine_media","faithfulness_adaptada","context_relevance_rag1_adaptada","context_relevance_rag2_adaptada","rquge","bertscore_f1","bleu1","bleu2","bleu3","bleu4","rouge_l"):
            result.setdefault(k,distribution([]))
        summaries[arm]=result
    writecsv(out/"questoes.csv",rows);writecsv(out/"criterios_jev.csv",criteria);writecsv(out/"red_flags.csv",rfrows)
    fixtures=[read(p) for p in sorted((source/"fixtures").glob("Q*.json"))]
    prep={"n":len(fixtures),"estados":dict(Counter(f.get("status") for f in fixtures)),
          "rf_nucleo":dict(flags([x for f in fixtures for a in f.get("nucleus_attempts",[]) for x in a.get("flags",[])])),
          "llm":usage([{"seconds":a.get("seconds",0),"usage":(a.get("provenance") or {}).get("token_usage_remote")} for f in fixtures for a in f.get("nucleus_attempts",[])])}
    save(out/"resumo.json",{"preparacao":prep,"modelos":summaries,"notas":["Ausência de montagem não é aprovação; pass rate denominador: casos terminados. Núcleos bloqueados antes do SLM devem ser contabilizados na preparação.", "Self-BLEU de sentença com suavização e ordem efetiva, separado por enunciado e distrator.", "RF: eventos por etapa; alertas separados de bloqueios. Métricas sem gold ficam nulas.", "JEV não equivale a avaliação humana."]})
    print(json.dumps({a:{k:v for k,v in d.items() if k in ("registradas","terminadas","montadas","pass_rate_c2","pass_rate_individual_global","self_bleu4_enunciados","duplicate_distractor_rate_banco")} for a,d in summaries.items()},ensure_ascii=False,indent=2))
def semantic(a):
    from haila.rag_semantic import E5Encoder,EMBEDDING
    encoder=E5Encoder(os.getenv("HAILA_RAG_EMBED_MODEL",EMBEDDING),os.getenv("HAILA_RAG_EMBED_REVISION") or None,"cpu")
    if a.judge:
        import reavaliar_opencode as oc
        key=os.environ["OPENCODE_API_KEY"]
    if a.rquge:
        from evaluate import load
        rq=load("alirezamsh/rquge") # implementação oficial; revisão do módulo deve ser registrada no ambiente
    gold=read(Path(a.gold)) if a.gold else {}
    if gold:
        from bert_score import BERTScorer
        scorer=BERTScorer(lang="pt",rescale_with_baseline=False,device="cpu")
    for arm,cid,r,f in records(a.source,a.arms):
        if int(cid[1:])>a.casos:continue
        q=selected(r).get("question")
        if not q or not f or r["status"]=="em_andamento":continue
        p=a.out/"semanticas"/arm/(cid+".json")
        e=read(p) if p.exists() else {"item_sha":digest([q,f]),"metrics":{},"details":{}}
        if e["item_sha"]!=digest([q,f]):raise RuntimeError("Item modificado: "+cid)
        m=e["metrics"];d=e["details"]; opts=q["alternativas"]; ans=opts[q["correta"]];ds=distractors(q)
        if "cosine_media" not in m:
            em=encoder.encode(["passage: "+x for x in [ans,*ds]])
            vals=[float(x) for x in em[1:]@em[0]];m["cosine_media"]=avg(vals);d["cosine"]=vals;d["embedding"]={"revision":encoder.revision,"model":os.getenv("HAILA_RAG_EMBED_MODEL",EMBEDDING)};save(p,e)
        refs={k:(f.get(k) or {}).get("texto","") for k in ("reference","reference2")}
        if a.judge and "faithfulness_adaptada" not in m:
            context="\n\n".join(refs.values())
            # Sentenças, não afirmações atômicas extraídas. Nunca tratar dados hipotéticos como fatos reais.
            units=[s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+",ans+". "+q.get("explicacao","")) if s.strip()]
            j=oc.check(key,{"contexto":context,"enunciado":q["enunciado"],"unidades":units},{f"u{i}":f"A afirmação {i} é sustentada pelo contexto técnico recuperado e pelas premissas hipotéticas do enunciado, sem recorrer a informação externa?" for i in range(len(units))})
            m["faithfulness_adaptada"]=avg([v>=TH for v in j["scores"].values()]);d["faithfulness"]={"units":units,"jev":j};save(p,e)
        if a.judge:
            for n,k in enumerate(refs,1):
                label=f"context_relevance_rag{n}_adaptada"
                if label in m or not refs[k] or arm=="llm_puro" or (arm in ("rag1_llm","rag1_llm_rf") and n==2):continue
                chunks=[s.strip() for s in re.split(r"\n(?=\[Fonte \d+:)",refs[k]) if s.strip()]
                j=oc.check(key,{"especificacao":f["specification"],"enunciado":q["enunciado"] if n==2 else None,"trechos":chunks},{f"t{i}":f"O trecho {i} fornece conteúdo diretamente pertinente ao objetivo e à tarefa indicada?" for i in range(len(chunks))})
                m[label]=avg([v>=TH for v in j["scores"].values()]);d[label]={"chunks":chunks,"jev":j};save(p,e)
        if a.rquge and "rquge" not in m:
            res=rq.compute(generated_questions=[q["enunciado"]],contexts=["\n\n".join(refs.values())],answers=[ans]);value=res["mean_score"];m["rquge"]=float(value[0] if isinstance(value,(list,tuple)) else value);d["rquge_implementation"]="alirezamsh/rquge";save(p,e)
        g=gold.get(arm+"/"+cid,gold.get(cid))
        if g and "bertscore_f1" not in m:
            if g.get("enunciado")!=q["enunciado"]:raise ValueError("Gold não corresponde ao mesmo enunciado: "+cid)
            if g.get("heldout") is not True:raise ValueError("Gold deve ser explicitamente separado do treino")
            gd=g["distratores"]
            if not gd:raise ValueError("Gold vazio")
            for n in range(1,5):m[f"bleu{n}"]=avg([bleu(x,gd,n) for x in ds])
            m["rouge_l"]=avg([max(rouge(x,y) for y in gd) for x in ds])
            _,_,fs=scorer.score([x for x in ds for y in gd],gd*len(ds));m["bertscore_f1"]=avg([max(float(v) for v in fs[i:i+len(gd)]) for i in range(0,len(fs),len(gd))]);d["gold_sha"]=digest(g);d["bertscore_hash"]=scorer.hash;save(p,e)
        print(arm,cid,m,flush=True)
def main():
    p=argparse.ArgumentParser();p.add_argument("--casos",type=int,default=100);p.add_argument("--semanticas",action="store_true");p.add_argument("--judge",action="store_true");p.add_argument("--rquge",action="store_true");p.add_argument("--gold");p.add_argument("--testar",action="store_true");p.add_argument("--arms",nargs="+",default=ARMS);p.add_argument("--source",type=Path,default=SOURCE);p.add_argument("--out",type=Path,default=OUT);a=p.parse_args()
    if a.testar:
        assert bleu("um dois tres",["um dois tres"])==1 and rouge("a b","a b")==1 and selfbleu(["x","y"])==0 and ratio(0,0) is None
        print("OK: métricas lexicais e denominadores.");return
    if a.semanticas:
        semantic(a)
    report(a.source,a.out,a.arms)
if __name__=="__main__":main()
