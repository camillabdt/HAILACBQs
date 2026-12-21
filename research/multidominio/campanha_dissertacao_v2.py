"""HAILA 1.0: protocolo experimental v2, isolado dos resultados anteriores.
Mantém geração C2, ENADE/POSCOMP, RAG híbrido, LoRA e RF. Muda avaliação.
A triagem pós-piloto é exploratória, não validação docente nem aprovação."""
import argparse, copy, hashlib, json, os, sys
from pathlib import Path

ROOT=Path.cwd()
HERE=Path(__file__).resolve().parent
OUT=ROOT/"runtime/campanha-dissertacao-v2"
REPORT=ROOT/"runtime/metricas-dissertacao-v2"
ABLATION=ROOT/"runtime/ablacao-dissertacao-v2"
OLD=ROOT/"runtime/campanha-final"
POLICY={"version":"haila-dissertacao-v2", "blind_correct_min":.8, "blind_other_max":.2,
        "strict_quality_min":.8,"explicit_cue_max":.4,"cue_review_min":.4,"cue_defect_min":.6,
        "exploratory_plausibility_min":.6,"exploratory_clarity_min":.7,
        "lexical_original":"diagnostic_only","positive_repetition_and_format":"diagnostic_only"}
BLIND_TEXT={
 "enunciado_claro_cego":"O comando é claro e especifica exatamente o que responder?",
 "premissas_suficientes_cego":"Usando apenas os fatos do enunciado e conhecimento técnico geral, é possível determinar a resposta sem supor fatos particulares ausentes, valores observados não informados ou configuração não especificada? Não complete lacunas do cenário.",
 "sem_ambiguidade_cego":"O item é interpretável de modo único, sem condições particulares omitidas que permitam respostas distintas?"}
POSITIVE={
 "pista_explicita_presente":"O enunciado revela explicitamente qual opção é correta, sem exigir conhecimento técnico?",
 "pista_repeticao_presente":"Existe coincidência textual exclusiva e material entre o enunciado e o gabarito que permite identificá-lo sem saber o conteúdo? Não conte termos técnicos necessários, números do cálculo ou palavras compartilhadas.",
 "pista_formato_presente":"O gabarito se destaca materialmente por tamanho, formato ou construção gramatical, permitindo identificá-lo sem conhecimento técnico?"}

def read(p):return json.loads(p.read_text(encoding="utf-8"))
def save(p,d):
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix(".tmp");tmp.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8");tmp.replace(p)
def blind_state(q):
    return {"enunciado":q["enunciado"],"alternativas":q["alternativas"]}
def blind_rubric(q):
    return {**{f"a{i}_correta":f"A alternativa de índice {i} ({json.dumps(a,ensure_ascii=False)}) responde corretamente ao comando com apenas os fatos explicitados e conhecimento técnico geral? Não presuma que exista uma única resposta correta; não invente fatos do cenário." for i,a in enumerate(q["alternativas"])},**BLIND_TEXT}
def verdict(q,g,b):
    gs=g.get("scores",{}); bs=b.get("scores",{});key=q["correta"]
    required_global={"alinhamento","linguagem_tecnica","plausibilidade_conjunto","pista_explicita_presente"}|{f"d{i}_{k}" for i in range(5) if i!=key for k in ("incorreto","plausivel","distinto")}
    required_blind=set(blind_rubric(q))
    if not required_global <= set(gs) or not required_blind <= set(bs):raise ValueError("Critérios ausentes no protocolo v2.")
    answer=bs[f"a{key}_correta"]>=.8 and all(bs[f"a{i}_correta"]<=.2 for i in range(5) if i!=key)
    validity=answer and bs["premissas_suficientes_cego"]>=.8 and bs["sem_ambiguidade_cego"]>=.8
    cue=gs["pista_explicita_presente"]
    criteria={"alinhamento":gs["alinhamento"],"linguagem_tecnica":gs["linguagem_tecnica"],"plausibilidade_conjunto":gs["plausibilidade_conjunto"],"enunciado_claro_cego":bs["enunciado_claro_cego"],
              **{k:gs[k] for k in sorted(required_global) if k.startswith("d")}}
    strict_fail=[k for k,v in criteria.items() if v<.8]
    triage_fail=[k for k,v in criteria.items() if v<(.6 if "plausiv" in k or k=="plausibilidade_conjunto" else .7 if k=="enunciado_claro_cego" else .8)]
    return {"gabarito_cego":answer,"validade_cega":validity,"pista_explicita":cue,
            "estado_pista":"sem_indicio_forte" if cue<=.4 else "defeito_sinalizado" if cue>=.6 else "indeterminado",
            "falhas_estritas":strict_fail,"falhas_triagem":triage_fail,
            "estrita":validity and cue<=.4 and not strict_fail,
            "triagem":validity and cue<=.4 and not triage_fail,
            "min_qualidade":min(criteria.values()),"media_qualidade":sum(criteria.values())/len(criteria)}
def install(c2,oc,key):
    from qualidade import spec_curta,refs
    from auditoria import rubric
    def blind(q,f,judge):
        return oc.check(key,blind_state(q),blind_rubric(q))
    def global_result(q,f,judge):
        # A avaliação informada permanece diagnóstica nos quesitos que exigem cegamento.
        return oc.check(key,{"questao":q,"specification":spec_curta(f),"reference":refs(f)},{**rubric(q,True),**POSITIVE})
    c2.check=lambda judge,state,criteria:oc.check(key,state,criteria)
    c2.blind=blind;c2.global_result=global_result
    c2.strict_ok=lambda q,g,b:verdict(q,g,b)["estrita"]
    c2.attempt=lambda f,sha,arm,meta,gen,judge,path:attempt(c2,f,sha,arm,meta,gen,judge,path)

def attempt(c,f,sha,arm,meta,gen,judge,path):
    prov={"arm":arm,"case_id":f["case_id"],"input_sha256":sha,
          "fixture_sha256":c.digest(json.dumps(f,sort_keys=True,ensure_ascii=False).encode()),
          "protocol":c.protocol(),"model":meta,"limit":c.LIMIT,"threshold":c.TH,"policy":POLICY}
    if path.exists():
        r=read(path)
        if r["provenance"]!=prov:raise RuntimeError("Proveniência diferente; não sobrescrever.")
        if r["status"]!="em_andamento":return r
    else:
        r={"provenance":prov,"status":"em_andamento","batches":[],"montagens":[],"started_at":c.stamp()};save(path,r)
    for n in range(c.LIMIT):
        if n>=len(r["batches"]):
            prev=[x["text"] for b in r["batches"] for x in b.get("candidates",[])]
            run=gen(n,prev[-12:]);xs,err=c.parse(run["raw"])
            r["batches"].append({"generation":run,"parser_error":err,"texts":xs,"candidates":[]});save(path,r)
        b=r["batches"][n]
        if "individual" not in b:
            prior=[x["text"] for old in r["batches"][:n] for x in old["candidates"] if not x["blocking"]]
            seen={c.norm(x) for x in prior};cs=[]
            for x in b["texts"]:
                hard,alerts=c.candidate_rf(f,x)
                if c.norm(x) in seen:hard.append({"codigo":"repetido_ou_gabarito","severidade":"bloqueante"})
                seen.add(c.norm(x));cs.append({"text":x,"blocking":hard,"alerts":alerts})
            valid=[x for x in cs if not x["blocking"]]
            j=c.individual(f,[x["text"] for x in valid],prior,judge) if valid else None
            for i,x in enumerate(valid):x["scores"]={k:j["scores"][f"c{i}_{k}"] for k in ("incorreto","plausivel","distinto")}
            b["candidates"]=cs;b["individual"]=j;save(path,r)
        m=next((x for x in r["montagens"] if x["batch"]==n),None)
        if m is None:
            pool=[x for old in r["batches"][:n+1] for x in old["candidates"] if "scores" in x]
            used={tuple(sorted(c.norm(x) for x in v["texts"])) for v in r["montagens"]}
            choice=c.select(pool,used)
            if choice:
                texts=[x["text"] for x in choice];q,original,hard,alerts=c.evaluate_rf(f,texts)
                m={"batch":n,"texts":texts,"question":q,"flags_original":original,"blocking":hard,"alerts":alerts}
                r["montagens"].append(m);save(path,r)
        if m and not m["blocking"]:
            if "blind" not in m:m["blind"]=c.blind(m["question"],f,judge);save(path,r)
            if "global" not in m:m["global"]=c.global_result(m["question"],f,judge);save(path,r)
            v=verdict(m["question"],m["global"],m["blind"])
            m.update(policy=v,tecnica=v["gabarito_cego"],estrita=v["estrita"]);save(path,r)
            if m["estrita"]:break
        print(arm,f["case_id"],"lote",n+1,"/",c.LIMIT,"montagens",len(r["montagens"]),flush=True)
    def rank(m):
        p=m.get("policy",{})
        return (bool(m.get("estrita")),bool(p.get("triagem")),bool(p.get("validade_cega")),bool(m.get("tecnica")),
                not m["blocking"],p.get("min_qualidade",-1),p.get("media_qualidade",-1))
    best=max(r["montagens"],key=rank,default=None);r["selected"]=best
    if not best:r["status"]="sem_montagem"
    elif best["blocking"]:r["status"]="bloqueada_rf"
    elif best.get("estrita"):r["status"]="aprovada_estrita"
    elif best.get("policy",{}).get("triagem"):r["status"]="candidata_triagem"
    elif best.get("tecnica"):r["status"]="gabarito_confirmado_revisao_qualidade"
    else:r["status"]="revisao_semantica"
    r["finished_at"]=c.stamp();save(path,r);return r

def freeze(path,files):
    data={"policy":POLICY,"arquivos":{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}
    if path.exists() and read(path)!=data:raise RuntimeError("Política ou código alterado. Preserve os resultados e crie outra versão.")
    if not path.exists():save(path,data)

def independent_controls():
    # Novos controles, definidos antes da execução. Não são itens HAILA ou gold humano.
    bases=[
      ("sql-novo","Agregação SQL","T(x) contém os valores 2, 5 e 8. Qual número SELECT SUM(x) FROM T WHERE x > 3 retorna?",["10","13","15","8","5"],1,
       "A soma dos valores 5 e 8 é 13.","SUM soma valores nas linhas selecionadas; WHERE filtra antes da agregação.",
       "T(x) contém três valores inteiros não informados. Qual número SELECT SUM(x) FROM T WHERE x > 3 retorna?"),
      ("python-novo","Laços Python","Qual valor de s após executar em Python:\ns = 0\nfor i in range(1, 4):\n    s += i",["3","10","4","7","6"],4,
       "range(1,4) produz 1,2,3; a soma é 6.","O limite superior de range é exclusivo.",
       "Qual valor de s após executar em Python:\ns = 0\nfor i in range(1, n):\n    s += i",)]
    for name,topic,stem,opts,key,expl,ref,missing in bases:
        q={"enunciado":stem,"alternativas":opts,"correta":key,"explicacao":expl,"objeto_conhecimento":topic,"competencia":"Computação","habilidade":"Interpretar execução","tem_imagem":False,"recurso_visual":None}
        state={"questao":q,"specification":{"curso":"Computação","objeto_conhecimento":topic,"objetivo_pedagogico":"Interpretar execução a partir de dados explícitos."},"reference":{"rag1":{"texto":ref},"rag2":None}}
        yield name,"base",state,[]
        x=copy.deepcopy(state);x["questao"]["enunciado"]+=" A resposta correta é "+opts[key]+"."
        yield name,"pista_explicita",x,["pista_explicita_presente"]
        x=copy.deepcopy(state);x["questao"]["enunciado"]=missing
        yield name,"premissa_ausente",x,["premissas_suficientes_cego"]
def controls(c2,oc,key):
    from calibrar_jev_criterios import controls as make
    dst=OUT/"controles"
    for name,kind,state,expected in [*make(),*independent_controls()]:
        p=dst/(name+"-"+kind+".json")
        q=state["questao"]; bstate=blind_state(q); br=blind_rubric(q)
        from auditoria import rubric
        gr={**rubric(q,True),**POSITIVE}
        protocol={"state":state,"blind_state":bstate,"blind_rubric":br,"global_rubric":gr,"policy":POLICY}
        d=read(p) if p.exists() else {"protocol":protocol}
        if d["protocol"]!=protocol:raise RuntimeError("Controle alterado.")
        if "blind" not in d:d["blind"]=oc.check(key,bstate,br);save(p,d)
        if "global" not in d:d["global"]=oc.check(key,state,gr);save(p,d)
        d["policy"]=verdict(q,d["global"],d["blind"]);save(p,d)
        print(name,kind,"cego",d["policy"]["gabarito_cego"],"validade",d["policy"]["validade_cega"],"pista",d["policy"]["pista_explicita"],"estrita",d["policy"]["estrita"],flush=True)
    ds={p.stem:read(p)["policy"] for p in sorted(dst.glob("*.json"))}
    save(OUT/"controles-resumo.json",ds)
    print("Controles diagnósticos concluídos. Não constituem calibração independente.")

def report(met):
    met.report(OUT,REPORT)
    planned=read(OUT/"planejamento.json")["ids"] if (OUT/"planejamento.json").exists() else []
    rows=[];summary={}
    for arm in ("qwen","smollm3"):
        for cid in planned:
            p=OUT/arm/(cid+".json");f=OUT/"fixtures"/(cid+".json")
            r=read(p) if p.exists() else {}
            m=r.get("selected") or {};v=m.get("policy") or {}
            rows.append({"modelo":arm,"caso":cid,"estado":r.get("status") or (("aguardando_slm" if read(f).get("status")=="preparado" else read(f).get("status")) if f.exists() else "pendente"),
                         "registrada_slm":bool(r),"estrita":bool(v.get("estrita")),"triagem_incluindo_estritas":bool(v.get("triagem")),
                         "validade_cega":bool(v.get("validade_cega")),"pista_explicita":v.get("pista_explicita"),
                         "falhas_estritas":json.dumps(v.get("falhas_estritas"),ensure_ascii=False),
                         "falhas_triagem":json.dumps(v.get("falhas_triagem"),ensure_ascii=False)})
        ar=[x for x in rows if x["modelo"]==arm]
        summary[arm]={"planejadas":len(ar),"registradas_slm":sum(x["registrada_slm"] for x in ar),
                      "estritas":sum(x["estrita"] for x in ar),"triagem_incluindo_estritas":sum(x["triagem_incluindo_estritas"] for x in ar),
                      "validade_cega":sum(x["validade_cega"] for x in ar)}
    met.writecsv(REPORT/"politica_v2.csv",rows)
    save(REPORT/"politica_v2.json",{"policy":POLICY,"modelos":summary,"nota":"Triagem não é aprovação; escores de JEV não são probabilidade calibrada. Denominador inclui núcleos bloqueados e pendentes."})
    print(json.dumps(summary,ensure_ascii=False,indent=2))

def selftest():
    q={"enunciado":"2+2?","alternativas":["4","3","5","6","7"],"correta":0,"explicacao":"4"}
    assert set(blind_state(q))=={"enunciado","alternativas"}
    import sqlite3
    db=sqlite3.connect(":memory:")
    db.executescript("CREATE TABLE T(x); INSERT INTO T VALUES(2),(5),(8);")
    assert db.execute("SELECT SUM(x) FROM T WHERE x>3").fetchone()[0]==13
    assert sum(range(1,4))==6 and len(list(independent_controls()))==6
    gs={"alinhamento":.95,"linguagem_tecnica":.95,"plausibilidade_conjunto":.95,"pista_explicita_presente":.2}
    gs.update({f"d{i}_{k}":.95 for i in range(1,5) for k in ("incorreto","plausivel","distinto")})
    bs={f"a{i}_correta":.95 if i==0 else .05 for i in range(5)};bs.update({k:.95 for k in BLIND_TEXT})
    test=lambda:verdict(q,{"scores":gs},{"scores":bs})
    assert test()["estrita"]
    gs["sem_pista_lexical"]=.1;assert test()["estrita"]
    gs["d1_plausivel"]=.65;assert test()["triagem"] and not test()["estrita"]
    gs["pista_explicita_presente"]=.5;assert not test()["triagem"]
    gs["pista_explicita_presente"]=.2;bs["premissas_suficientes_cego"]=.2;assert not test()["triagem"]
    import tempfile
    from types import SimpleNamespace
    gs["d1_plausivel"]=.95;bs["premissas_suficientes_cego"]=.95
    mock=SimpleNamespace(LIMIT=3,TH=.8,digest=lambda x:"digest",protocol=lambda:"protocol",
        stamp=lambda:"now",parse=lambda raw:(["3","5","6","7"],None),norm=lambda x:x,
        candidate_rf=lambda f,x:([],[]),individual=lambda f,x,p,j:{"scores":{f"c{i}_{k}":.95 for i in range(len(x)) for k in ("incorreto","plausivel","distinto")}},
        select=lambda pool,used:pool[:4],evaluate_rf=lambda f,t:(q,[],[],[]),
        blind=lambda q,f,j:{"scores":bs},global_result=lambda q,f,j:{"scores":gs})
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/"Q001.json"; f={"case_id":"Q001"}
        r=attempt(mock,f,"sha","qwen",{},lambda n,p:{"raw":"mock"},None,path)
        assert r["status"]=="aprovada_estrita" and len(r["batches"])==1
        r2=attempt(mock,f,"sha","qwen",{},lambda n,p:(_ for _ in ()).throw(AssertionError("regeneração")),None,path)
        assert r==r2
    print("OK: cegamento, critérios positivos, aprovação/triagem, premissa ausente, zona de revisão, montagem e retomada (simulados).")

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--casos",type=int,default=5);ap.add_argument("--arm",choices=("qwen","smollm3"))
    for k in ("testar","controles","resumo","preparar","ablacao","sem-rag2"):ap.add_argument("--"+k,action="store_true")
    a=ap.parse_args()
    if a.testar:return selftest()
    if not 1<=a.casos<=100:ap.error("casos entre 1 e 100")
    import metricas_dissertacao as met
    if a.resumo:return report(met)
    import campanha_original_hibrida as orig
    import reavaliar_opencode as oc
    import executar as c2
    import campanha
    key=os.getenv("OPENCODE_API_KEY","").strip()
    if not key:raise RuntimeError("Configure OPENCODE_API_KEY.")
    files=[*sorted(HERE.glob("*.py")),*sorted(OLD.glob("*.py")),*sorted((HERE.parent/"avaliacao_dupla").glob("*.py")),*sorted((ROOT/"backend/haila").glob("*.py"))]
    freeze(OUT/"politica-congelada.json",files)
    install(c2,oc,key)
    if a.controles:return controls(c2,oc,key)
    if a.ablacao or a.sem_rag2:
        import ablacao_dissertacao as ab
        ab.SOURCE=OUT;ab.OUT=ABLATION
        sys.argv=[str(ab.__file__),"--casos",str(a.casos)]+(["--sem-rag2"] if a.sem_rag2 else [])
        return ab.main()
    ids=list(campanha.cases(orig.SOURCE))[:a.casos]
    p=OUT/"planejamento.json"
    if p.exists():
        old=read(p)["ids"]
        if ids!=old[:len(ids)] and old!=ids[:len(old)]:raise RuntimeError("Especificações diferentes.")
        ids=max((old,ids),key=len)
    save(p,{"ids":ids})
    orig.OUT=OUT
    sys.argv=[str(orig.__file__),"--casos",str(a.casos)]+(["--arm",a.arm] if a.arm else [])+(["--preparar"] if a.preparar else [])
    try:orig.main()
    finally:report(met)

if __name__=="__main__":main()
