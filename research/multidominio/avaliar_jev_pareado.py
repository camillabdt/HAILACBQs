#!/usr/bin/env python3
"""Avaliação pós-hoc das 50 questões Studio congeladas. Não altera a campanha.
Usa exclusivamente o checker reavaliar_opencode.check (Jev 1.13-free).
Fases: qualidade (cega + rubrica), rag (métricas adaptadas), resumo (offline).
"""
import argparse, csv, hashlib, json, os, re, statistics, sys, time
from collections import Counter
from pathlib import Path
from datetime import datetime, timezone

MODEL = "jev-1.13-free"
TH = .8
SRC = Path("runtime/campanha-pareada-rf-final/qwen_rag2")
OUT = Path("runtime/campanha-pareada-rf-final/avaliacao/qwen_rag2")

def read(p): return json.loads(p.read_text(encoding="utf-8"))
def save(p, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp=p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
    tmp.replace(p)
def digest(d): return hashlib.sha256(json.dumps(d,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def mean(xs): return statistics.mean(xs) if xs else None
def rubric(q):
    c={
      "gabarito_unico":"Considerando o cenário e o comando, a opção indicada como correta responde integralmente, e nenhuma outra opção é defensável como correta?",
      "enunciado_claro":"O comando especifica o que responder e contém as informações necessárias?",
      "alinhamento":"Responder ao item exige a habilidade e o objetivo pedagógico informados?",
      "plausibilidade_conjunto":"Cada alternativa incorreta é uma escolha tentadora para alguém com compreensão parcial do tema, por confundir conceitos reais ou aplicar uma regra relevante de forma errada? Não exija que seja defensável como correta.",
      "sem_ambiguidade":"O item admite uma interpretação clara e suficiente para determinar a resposta?",
      "gabarito_correto":f"Resolva o item sem presumir que a chave indicada está certa. A opção indicada {json.dumps(q['alternativas'][q['correta']],ensure_ascii=False)} é tecnicamente correta e responde integralmente ao comando?",
      "sem_pista_lexical":"Não existe pista superficial material que permita reconhecer o gabarito sem dominar o conceito? Vocabulário técnico necessário e palavras compartilhadas por várias opções não são, por si só, pistas.",
      "linguagem_tecnica":"Todas as opções usam português compreensível e terminologia técnica real, sem palavras inventadas, deformações ou construções corrompidas?",
      "mesmos_fatos":"É possível decidir a correção ou incorreção de cada opção usando o enunciado e o conhecimento técnico exigido, sem precisar supor fatos adicionais ausentes? Uma opção que contradiz um fato explícito é legitimamente incorreta; não penalize essa contradição por si só. Penalize somente quando a ausência de informação impede decidir a resposta."
    }
    for i,alt in enumerate(q["alternativas"]):
        if i==q["correta"]: continue
        pre=f"Considere especificamente a alternativa {i}, índice base zero, texto {json.dumps(alt,ensure_ascii=False)}. "
        for suffix,inst in [
             ("incorreto","A alternativa é inequivocamente falsa como resposta ao comando neste cenário?"),
             ("plausivel","A alternativa usa conceito ou raciocínio pertinente e poderia atrair alguém com conhecimento parcial que comete uma confusão específica? Não exija que a alternativa esteja correta, nem que alguém que domina o tema hesite. Rejeite termos inventados, absurdos ou opções sem relação."),
             ("distinto","A alternativa não é sinônimo nem paráfrase do gabarito ou de outra alternativa informada?")]:
            c[f"d{i}_{suffix}"]=pre+inst
    return c

def case(src, i):
    cid=f"Q{i:03}"
    r=read(src/"casos"/(cid+".json"))
    h=r["history"]; v=h["latest_version"]; q=v["question"]
    if r["status"]!="GENERATION_COMPLETED" or h["request"]["state"]!="GENERATION_COMPLETED":
        raise ValueError(cid+": item não liberado")
    if len(q["alternativas"])!=5 or type(q["correta"]) is not int or not 0<=q["correta"]<5: raise ValueError(cid+": alternativas inválidas")
    a=h["artifacts"]
    refs={"rag1":next(x["payload"] for x in reversed(a) if x["kind"]=="REFERENCE")}
    if v["provenance"].get("rag2_id") is not None:
        refs["rag2"]=next(x["payload"] for x in reversed(a) if x["kind"]=="REFERENCE_DISTRACTORS")
    if refs["rag1"]["id"]!=v["provenance"]["rag_id"] or ("rag2" in refs and (refs["rag2"]["id"]!=v["provenance"]["rag2_id"] or refs["rag2"]["metadados"]["fontes_ids"]!=v["provenance"]["rag2_source_ids"])): raise ValueError(cid+": referência final não corresponde à proveniência")
    # O mesmo contexto é apresentado à avaliação cega e global para evitar diferenças no juiz.
    # A métrica de grounding continua usando as referências efetivamente usadas no braço.
    paired=read(src.parent/"pares"/(cid+".json"))
    if not paired.get("final"):raise ValueError(cid+": par não finalizado")
    rd=paired["rodadas"][-1]
    if rd["bracos"][src.name]["version_id"]!=v["id"]:raise ValueError(cid+": versão não pertence ao par definitivo")
    judge_refs={"rag1":rd["rag1"],"rag2":rd["rag2"]}
    spec={k:x for k,x in r["specification"].items() if k in ("curso","componente","objetivo_pedagogico","dificuldade","competencia","habilidade","objeto_conhecimento","restricoes")}
    qclean={k:x for k,x in q.items() if k!="rastreio_distratores"}
    blind={"enunciado":q["enunciado"],"alternativas":q["alternativas"],"referencias":{k:x["texto"] for k,x in judge_refs.items()}}
    bcrit={f"a{j}_correta":f"A opção de índice {j} ({x}) responde corretamente ao comando? Avalie independentemente das outras." for j,x in enumerate(q["alternativas"])}
    gstate={"questao":qclean,"specification":spec,"reference":judge_refs}
    units=[s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+",q["alternativas"][q["correta"]]+". "+q["explicacao"]) if s.strip()]
    rag_state={"contexto":{k:x["texto"] for k,x in refs.items()},"enunciado":q["enunciado"],"unidades":units,"especificacao":spec,"trechos":{}}
    rc={f"fidelidade_u{j}":f"A afirmação de índice {j} em unidades é sustentada pelo contexto técnico recuperado e pelas premissas hipotéticas do enunciado, sem recorrer a informação externa?" for j in range(len(units))}
    for k,ref in refs.items():
        chunks=[s.strip() for s in re.split(r"\n(?=\[Fonte \d+:)",ref["texto"]) if s.strip()]
        rag_state["trechos"][k]=chunks
        for j in range(len(chunks)):
            rc[f"relevancia_{k}_{j}"]=f"O trecho de índice {j} de {k} fornece conteúdo diretamente pertinente ao objetivo e à tarefa indicada? Para RAG 1 considere a especificação; para RAG 2 considere também o enunciado."
    return cid,v["id"],q["correta"],spec["objeto_conhecimento"],{"cego":(blind,bcrit),"global":(gstate,rubric(qclean)),"rag":(rag_state,rc)}

def stats(xs):
    if not xs:return {"n":0,"media":None,"mediana":None,"dp":None}
    return {"n":len(xs),"media":mean(xs),"mediana":statistics.median(xs),"dp":statistics.stdev(xs) if len(xs)>1 else None}
def summarize(out, n=50):
    records=[read(p) for p in sorted((out/"casos").glob("Q*.json"))] if (out/"casos").exists() else []
    rows=[]; calls=[]; scores={}
    for r in records:
        row={"id":r["id"],"tema":r["tema"],"versao":r["versao"]}
        stages=r["resultados"]
        for stage,data in stages.items():
            calls.append(data)
            for k,v in data["scores"].items():
                row[stage+"_"+k]=v
                if stage=="global" and not re.match(r"d\d+_",k):scores.setdefault(k,[]).append(v)
        g=stages.get("global",{}).get("scores",{})
        b=stages.get("cego",{}).get("scores",{})
        if b:
            row["gabarito_confirmado_cego"]=int(b[f"a{r['gabarito']}_correta"]>=TH and all(b[f"a{i}_correta"]<=.2 for i in range(5) if i!=r["gabarito"]))
        if g and b:
            row["estrita_global_cega"]=int(row["gabarito_confirmado_cego"] and all(v>=TH for k,v in g.items() if k not in ("gabarito_correto","gabarito_unico")))
        if g:
            for suffix in ("incorreto","plausivel","distinto"):
                vals=[v for k,v in g.items() if re.fullmatch(r"d\d+_"+suffix,k)]
                row["distratores_"+suffix+"_media"]=mean(vals)
        if "rag" in stages:
            sr=stages["rag"]["scores"]
            for prefix,label in [("fidelidade_","faithfulness_adaptada"),("relevancia_rag1_","context_relevance_rag1_adaptada"),("relevancia_rag2_","context_relevance_rag2_adaptada")]:
                vals=[v>=TH for k,v in sr.items() if k.startswith(prefix)]
                row[label]=mean(vals)
        rows.append(row)
    out.mkdir(parents=True,exist_ok=True)
    if rows:
        with (out/"metricas.csv").open("w",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=sorted(set().union(*(r.keys() for r in rows))))
            w.writeheader();w.writerows(rows)
    def vals(k): return [r[k] for r in rows if r.get(k) is not None]
    def uso(*keys):
        a=[next((c.get("usage",{}).get(k) for k in keys if isinstance(c.get("usage",{}).get(k),(int,float))),None) for c in calls]
        a=[v for v in a if v is not None];return {"n":len(a),"total":sum(a) if a else None}
    s={"planejadas":n,"modelo":MODEL,"limiar":TH,
       "cegas":len(vals("gabarito_confirmado_cego")),"gabaritos_confirmados":sum(vals("gabarito_confirmado_cego")),
       "globais":sum("global" in r["resultados"] for r in records),"qualidade_completa":len(vals("estrita_global_cega")),"estritas_global_cega":sum(vals("estrita_global_cega")),
       "rag_avaliadas":sum("rag" in r["resultados"] for r in records),
       "chamadas_bem_sucedidas":len(calls),"latencia_s":stats([c["seconds"] for c in calls]),
       "tokens_entrada":uso("input_tokens","prompt_tokens"),"tokens_saida":uso("output_tokens","completion_tokens"),"custo_reportado":uso("cost"),
       "escores_globais":{k:stats(v) for k,v in scores.items()},
       "metricas_adicionais":{k:stats(vals(k)) for k in ["distratores_incorreto_media","distratores_plausivel_media","distratores_distinto_media","faithfulness_adaptada","context_relevance_rag1_adaptada","context_relevance_rag2_adaptada"]},
       "nota":"Avaliação pós-hoc Jev 1.13. A aprovação estrita é analítica, não altera a liberação original. Grounding: métricas adaptadas por sentenças/trechos e limiar, não implementação RAGAs oficial."}
    if (out/"falhas.jsonl").exists():
        fs=[json.loads(l) for l in (out/"falhas.jsonl").read_text().splitlines() if l]
        s["falhas_de_chamada_registradas"]=len(fs);s["falhas_por_etapa"]=dict(Counter(x["etapa"] for x in fs))
        s["falhas_por_tipo"]=dict(Counter(x["tipo"] for x in fs))
    else:s["falhas_de_chamada_registradas"]=0
    save(out/"resumo.json",s);return s

def run(args):
    if args.fase=="resumo":print(json.dumps(summarize(args.out,args.casos),ensure_ascii=False,indent=2));return 0
    items=[case(args.source,i) for i in range(1,args.casos+1)]
    if args.fase=="validar":
        print(f"{args.casos} questões, versões e referências finais verificadas. Nenhuma chamada remota.");return 0
    import reavaliar_opencode as oc
    if oc.MODEL!=MODEL:raise ValueError("Modelo do checker incompatível")
    key=os.getenv("OPENCODE_API_KEY","").strip()
    if not key:raise SystemExit("OPENCODE_API_KEY ausente; carregue .env.")
    stages=("cego","global") if args.fase=="qualidade" else ("rag",)
    for cid,version,answer,topic,inputs in items:
        p=args.out/"casos"/(cid+".json")
        fingerprint=digest([MODEL,TH,version,answer,topic,inputs])
        r=read(p) if p.exists() else {"id":cid,"versao":version,"tema":topic,"gabarito":answer,"sha256":fingerprint,"resultados":{}}
        if r["sha256"]!=fingerprint:raise ValueError(cid+": protocolo/item alterado; preserve a pasta anterior.")
        for stage in stages:
            if stage in r["resultados"]:continue
            state,criteria=inputs[stage]
            started=time.perf_counter()
            try:
                result=oc.check(key,state,criteria)
                if set(result["scores"])!=set(criteria):raise ValueError("Critérios divergentes")
            except Exception as exc:
                # Não serializa credenciais nem texto do provedor.
                msg=str(exc); m=re.search(r"HTTP\s+(\d{3})",msg)
                typ="HTTP "+m.group(1) if m else type(exc).__name__
                args.out.mkdir(parents=True,exist_ok=True)
                with (args.out/"falhas.jsonl").open("a",encoding="utf-8") as f:
                    f.write(json.dumps({"id":cid,"etapa":stage,"tipo":typ,"tempo_s":round(time.perf_counter()-started,4),"utc":datetime.now(timezone.utc).isoformat()})+"\n")
                print(f"{cid} {stage}: {typ}. Checkpoints preservados. Retome o mesmo comando.",flush=True)
                print(json.dumps(summarize(args.out,args.casos),ensure_ascii=False,indent=2));return 1
            r["resultados"][stage]=result
            save(p,r)
            print(cid,stage,"salvo",round(result["seconds"],2),"s",flush=True)
            if args.pausa:time.sleep(args.pausa)
    print(json.dumps(summarize(args.out,args.casos),ensure_ascii=False,indent=2));return 0
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--fase",choices=["validar","qualidade","rag","resumo"],default="qualidade")
    p.add_argument("--source",type=Path,default=SRC);p.add_argument("--out",type=Path,default=OUT)
    p.add_argument("--pausa",type=float,default=2)
    p.add_argument("--casos",type=int,choices=range(1,51),default=50)
    a=p.parse_args()
    if a.pausa<0:raise SystemExit("Pausa deve ser não negativa")
    # Exclusão mútua para proteger checkpoints.
    import fcntl
    a.out.mkdir(parents=True,exist_ok=True)
    with (a.out/".lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        sys.exit(run(a))
