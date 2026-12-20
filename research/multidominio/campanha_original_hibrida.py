"""Campanha HAILA ENADE/POSCOMP: especificações originais, novos núcleos LLM,
RAG1 e RAG2 híbridos, geração livre C2 por Qwen/SmolLM3 LoRA, RF, Jev 1.13.
Resultados independentes. Sem banco de alternativas de LLM, sem refinamento.
"""
import argparse,csv,gc,hashlib,json,os,time
from pathlib import Path
from collections import Counter
import executar_v2 as v2
import reavaliar_opencode as oc

ROOT=Path.cwd(); OUT=ROOT/"runtime/campanha-original-hibrida-jev113"
OLD=ROOT/"runtime/campanha-final"; SOURCE=ROOT/"runtime/campanha-pareada-100"
read,save,digest=v2.read,v2.save,v2.digest
ARMS=("qwen","smollm3"); TH=.8; PAUSE=65
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def norm(x):return " ".join(x.casefold().split())
def delay():
    p=OUT/"ultima_chamada_llm.json"
    if p.exists():
        remaining=PAUSE-(time.time()-read(p)["epoch"])
        if remaining>0:print("Aguardando",round(remaining),"s antes da LLM",flush=True);time.sleep(remaining)
    save(p,{"epoch":time.time()})
def prepare(cid,original,rag,gen,known,protocol):
    from haila.contracts import ReferenciaRAG
    from haila.structural import avaliar_nucleo
    path=OUT/"fixtures"/(cid+".json")
    spec=original["specification"]
    r=read(path) if path.exists() else {"case_id":cid,"specification":spec,"source_kind":"rag_llm_novo","protocol":protocol,
        "source_spec_sha":digest(spec),"status":"em_andamento","nucleus_attempts":[],"technical_errors":[]}
    if r["protocol"]!=protocol or r["specification"]!=spec:raise RuntimeError(cid+": protocolo divergente.")
    if r["status"]!="em_andamento":return r
    if "reference" not in r:
        t=time.perf_counter()
        try:r["reference"]=rag(spec).to_dict()
        except ValueError as exc:r.update(status="sem_evidencia_rag1",error=str(exc))
        r["rag1_seconds"]=round(time.perf_counter()-t,5);save(path,r)
        if r["status"]!="em_andamento":return r
    while "stem" not in r and len(r["nucleus_attempts"])<3:
        delay()
        t=time.perf_counter()
        try:
            nucleus,provenance=gen(spec,ReferenciaRAG(**r["reference"]),[])
        except Exception as exc:
            r["technical_errors"].append({"type":type(exc).__name__,"stage":"LLM","seconds":round(time.perf_counter()-t,4)})
            save(path,r);raise RuntimeError(cid+": falha técnica "+type(exc).__name__+"; retome o mesmo comando.") from None
        stem=nucleus.to_dict();key=norm(stem["enunciado"])
        flags=[x.to_dict() for x in avaliar_nucleo(nucleus,r["reference"]["texto"])]
        if key in known:flags.append({"codigo":"enunciado_exatamente_duplicado"})
        a={"stem":stem,"flags":flags,"provenance":provenance,"seconds":round(time.perf_counter()-t,4)}
        r["nucleus_attempts"].append(a)
        if not flags:r["stem"]=stem;r["proveniencia_nucleo"]=provenance;known.add(key)
        save(path,r)
        print(cid,"núcleo",len(r["nucleus_attempts"]),"bloqueado" if flags else "salvo",flush=True)
    if "stem" not in r:r["status"]="nucleo_bloqueado_rf";save(path,r);return r
    if "reference2" not in r:
        t=time.perf_counter()
        try:r["reference2"]=rag(spec,stem=r["stem"]).to_dict();r["rag2_status"]="recuperado"
        except ValueError as exc:r.update(status="sem_evidencia_rag2",rag2_status="sem_evidencia",error=str(exc))
        r["rag2_seconds"]=round(time.perf_counter()-t,5);save(path,r)
        if r["status"]!="em_andamento":return r
    r["status"]="preparado";save(path,r);return r
def total_calls(records):
    us=[r.get("usage") or {} for r in records]
    costs=[u["cost"] for u in us if isinstance(u.get("cost"),(float,int))]
    return {"chamadas":len(records),"segundos":round(sum(r.get("seconds",0) for r in records),4),
        "tokens_entrada":sum(u.get("input_tokens",u.get("prompt_tokens",0)) or 0 for u in us),
        "tokens_saida":sum(u.get("output_tokens",u.get("completion_tokens",0)) or 0 for u in us),
        "custo_reportado":sum(costs) if costs else None,"chamadas_com_custo":len(costs)}
def llm_usage(a):
    p=a.get("provenance") or {}
    if not isinstance(p,dict):return {}
    for k in ("token_usage_remote","usage","uso","token_usage"):
        if isinstance(p.get(k),dict):return p[k]
    return {}
def summarize():
    fixtures=[read(p) for p in sorted((OUT/"fixtures").glob("Q*.json"))]
    na=[a for f in fixtures for a in f.get("nucleus_attempts",[])]
    prepared={f["case_id"] for f in fixtures if f.get("status")=="preparado"}
    result={"preparacao":{"estados":dict(Counter(f.get("status") for f in fixtures)),
       "llm_tentativas":len(na),"llm_segundos_registrados":round(sum(a["seconds"] for a in na),4),
       "llm_uso_reportado":total_calls([{"seconds":a["seconds"],"usage":llm_usage(a)} for a in na if llm_usage(a)]),
       "llm_tentativas_com_uso":sum(bool(llm_usage(a)) for a in na),
       "rag1_segundos":round(sum(f.get("rag1_seconds",0) for f in fixtures),4),
       "rag2_segundos":round(sum(f.get("rag2_seconds",0) for f in fixtures),4)},
       "modelos":{},"pares":{}}
    flat=[];terminal={}
    for arm in ARMS:
        rs=[read(p) for p in sorted((OUT/arm).glob("Q*.json"))]
        terminal[arm]={r["provenance"]["case_id"]:r["status"] for r in rs if r["status"]!="em_andamento"}
        arm_calls=[];arm_batches=[];allc=[];status=Counter()
        for r in rs:
            m=r.get("selected") or {};bs=r.get("batches",[]);cs=[c for b in bs for c in b.get("candidates",[])]
            calls=[b["individual"] for b in bs if b.get("individual")]+[a[k] for a in r.get("montagens",[]) for k in ("global","blind") if k in a]
            arm_calls.extend(calls);arm_batches.extend(bs);allc.extend(cs);status[r["status"]]+=1
            scores=m.get("global",{}).get("scores",{})
            selected_scores={c["text"]:c["scores"] for c in cs if "scores" in c}
            individual_ok=bool(m.get("texts")) and all(x in selected_scores and all(v>=TH for v in selected_scores[x].values()) for x in m.get("texts",[]))
            u=total_calls(calls)
            row={"modelo":arm,"case_id":r["provenance"]["case_id"],"status":r["status"],"lotes":len(bs),
              "montagens":len(r.get("montagens",[])),"rf_bloqueados":sum(bool(c.get("blocking")) for c in cs),
              "segundos_slm":sum(b["generation"]["seconds"] for b in bs),"tokens_slm_entrada":sum(b["generation"]["input_tokens"] for b in bs),"tokens_slm_saida":sum(b["generation"]["output_tokens"] for b in bs),
              "chamadas_jev":u["chamadas"],"segundos_jev":u["segundos"],"tokens_jev_entrada":u["tokens_entrada"],"tokens_jev_saida":u["tokens_saida"],"custo_jev":u["custo_reportado"],
              "gabarito_confirmado":bool(m.get("tecnica")),"estrita_c2":bool(m.get("estrita")),"estrita_individual_e_global":bool(m.get("estrita")) and individual_ok,
              "plausibilidade":scores.get("plausibilidade_conjunto"),"sem_pista":scores.get("sem_pista_lexical")}
            flat.append(row)
        ar=[x for x in flat if x["modelo"]==arm]
        result["modelos"][arm]={"planejadas_maximo":100,"nucleos_preparados":len(prepared),"registradas":len(rs),"terminadas":len(terminal[arm]),"estados":dict(status),
            "gabaritos_confirmados":sum(x["gabarito_confirmado"] for x in ar),"estritas_c2":sum(x["estrita_c2"] for x in ar),"estritas_individual_e_global":sum(x["estrita_individual_e_global"] for x in ar),
            "lotes_slm":len(arm_batches),"candidatos_avaliados":sum("scores" in c for c in allc),"rf_bloqueados":sum(bool(c.get("blocking")) for c in allc),
            "erros_parser":sum(bool(b.get("parser_error")) for b in arm_batches),"segundos_slm":sum(x["segundos_slm"] for x in ar),
            "tokens_slm_entrada":sum(x["tokens_slm_entrada"] for x in ar),"tokens_slm_saida":sum(x["tokens_slm_saida"] for x in ar),"jev":total_calls(arm_calls)}
    pairs=set(terminal["qwen"])&set(terminal["smollm3"])
    result["pares"]={"ambos_terminados":len(pairs),"ids":sorted(pairs)}
    session_path=OUT/"sessoes.jsonl"
    sessions=[json.loads(line) for line in session_path.read_text().splitlines() if line.strip()] if session_path.exists() else []
    result["segundos_parede_bracos"]={arm:round(sum(x["seconds"] for x in sessions if x["arm"]==arm),4) for arm in ARMS}
    result["nota"]="Novos núcleos compartilhados, especificações originais ENADE/POSCOMP; RAG híbrido em ambas as recuperações; geração livre original C2 por SLM. JEV 1.13 distinto de 1.14; não misturar escores. Revisão não é aprovação. Métricas automáticas não equivalem a avaliação docente."
    save(OUT/"resumo.json",result)
    if flat:
        p=OUT/"metricas.csv";tmp=p.with_suffix(".tmp")
        with tmp.open("w",encoding="utf8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=list(flat[0]));w.writeheader();w.writerows(flat)
        tmp.replace(p)
    return result
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--casos",type=int,default=3);ap.add_argument("--arm",choices=ARMS);ap.add_argument("--resumo",action="store_true");ap.add_argument("--preparar",action="store_true")
    ap.add_argument("--testar",action="store_true");a=ap.parse_args()
    if a.testar:
        assert norm("  ABC   X ")=="abc x" and total_calls([{"seconds":1,"usage":{"input_tokens":4,"output_tokens":2,"cost":0}}])["tokens_entrada"]==4
        print("OK: normalização e métricas simuladas.");return
    if a.resumo:print(json.dumps(summarize(),ensure_ascii=False,indent=2));return
    if not 1<=a.casos<=100:ap.error("casos entre 1 e 100")
    import fcntl
    import haila
    import executar as c2
    import campanha
    from haila.generator import stem_generator_from_env
    from haila.rag_semantic import SemanticRAG
    haila.__path__.insert(0,str(OLD))
    key=os.getenv("OPENCODE_API_KEY","").strip()
    if not key:raise RuntimeError("OPENCODE_API_KEY não configurada.")
    OUT.mkdir(parents=True,exist_ok=True)
    with (OUT/".lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        all_inputs=campanha.cases(SOURCE)
        chosen=list(all_inputs.items())[:a.casos]
        p=OUT/"protocolo.json"
        corpus=ROOT/"backend/fontes_rag.jsonl"
        files=[Path(__file__),Path(oc.__file__),*sorted(OLD.glob("*.py")),*sorted((ROOT/"backend/haila").glob("*.py"))]
        code=digest([(str(f.relative_to(ROOT)),sha(f)) for f in files])
        existing=read(p) if p.exists() else None
        ready_paths=[OUT/"fixtures"/(cid+".json") for cid,_ in chosen]
        need_new=not existing or any(not f.exists() or read(f).get("status")=="em_andamento" for f in ready_paths)
        rag=gen=None
        settings={"code":code,"corpus":sha(corpus),"manifest":sha(SOURCE/"manifesto.json"),"rag":"hybrid","epoch_seed":"original_C2","jev":oc.MODEL,"provider":"opencode","threshold":TH,"lotes":c2.LIMIT,"prompt":c2.SYSTEM,
          "env":{k:os.getenv(k) for k in ("HAILA_RAG_EMBED_MODEL","HAILA_RAG_EMBED_REVISION","HAILA_RAG_DEVICE","HAILA_RAG_DENSE_MIN","HAILA_RAG_TOP_K","HAILA_RAG_MIN_SCORE","HAILA_RAG_MIN_FOCUS_COVERAGE","HAILA_STEM_MODEL")}}
        if existing and existing["settings"]!=settings:raise RuntimeError("Protocolo alterado; preserve os resultados e restaure configuração.")
        if need_new:
            rag=SemanticRAG(corpus,mode="hybrid");gen=stem_generator_from_env()
            actual={"embedding":rag.embedding_id,"embedding_revision":rag.embedding_revision,"llm":gen.model}
            if existing and existing["actual"]!=actual:raise RuntimeError("Revisão/modelo alterado.")
            if not existing:save(p,{"settings":settings,"actual":actual})
        protocol=digest(read(p));c2.protocol=lambda:protocol
        c2.check=lambda judge,state,criteria:oc.check(key,state,criteria)
        known={norm(f["stem"]["enunciado"]) for _,f in all_inputs.values()}
        known.update(norm(read(f)["stem"]["enunciado"]) for f in (OUT/"fixtures").glob("Q*.json") if "stem" in read(f))
        ready={}
        try:
            for cid,(_,old) in chosen:
                fp=OUT/"fixtures"/(cid+".json")
                f=read(fp) if fp.exists() and read(fp).get("status")!="em_andamento" else prepare(cid,old,rag,gen,known,protocol)
                print(cid,f["status"],flush=True)
                if f["status"]=="preparado":ready[cid]=f
                summarize()
            if a.preparar:return
            del rag,gen;gc.collect()
            for arm in ([a.arm] if a.arm else ARMS):
                if not any(not (OUT/arm/(cid+".json")).exists() or read(OUT/arm/(cid+".json"))["status"]=="em_andamento" for cid in ready):continue
                start=time.perf_counter()
                try:
                    model,tok,meta=c2.load_model(arm);meta["adapter"]="ativo"
                    for cid,f in ready.items():
                        print(arm,cid,"iniciando ou retomando",flush=True)
                        r=c2.attempt(f,digest(f),arm,meta,lambda n,feedback:c2.generate(model,tok,arm,f,n,feedback),None,OUT/arm/(cid+".json"))
                        print(arm,cid,r["status"],flush=True);summarize()
                    del model,tok;gc.collect()
                    import torch
                    if torch.cuda.is_available():torch.cuda.empty_cache()
                finally:
                    with (OUT/"sessoes.jsonl").open("a") as log:log.write(json.dumps({"arm":arm,"seconds":round(time.perf_counter()-start,4)})+"\n")
        finally:print(json.dumps(summarize(),ensure_ascii=False,indent=2))
if __name__=="__main__":main()
