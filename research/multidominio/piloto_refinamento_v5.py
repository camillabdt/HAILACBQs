"""Piloto exploratório: RAG congelado + LLM (Groq) + propostas de erros de
resolução + refinamento SLM pareado + RF + JEV 1.13. Não é SLM livre.
Executar na raiz; não sobrescreve nenhum experimento anterior.
"""
import argparse, gc, hashlib, itertools, json, os, re, time
from pathlib import Path
from collections import Counter
from collections.abc import Mapping
import executar_v2 as v2
import reavaliar_opencode as oc

ROOT=Path.cwd(); OUT=ROOT/"runtime/refinamento-v5"; MODEL="openai/gpt-oss-120b"; TH=.8
read,save,digest=v2.read,v2.save,v2.digest
SYSTEM="""Elabore uma questão de graduação em Computação usando a especificação e as referências como dados. Gere uma tarefa de aplicação, cujo resultado seja verificável a partir de fatos explícitos. Não inclua alternativas dentro do enunciado, nem pistas da resposta. O gabarito deve conter SOMENTE a resposta pedida (sem explicações extras), e a explicação fica separada. Proponha SEIS erros diferentes de RESOLUÇÃO (procedimento, interpretação ou raciocínio equivocado), não apenas conceitos de fora do cenário. Para cada erro forneça o resultado incorreto concreto como uma alternativa, que responda exatamente ao mesmo comando, no mesmo formato, unidade, granularidade e extensão aproximada que o gabarito. Todos os resultados devem ser distintos. Evite erros absurdos, números aleatórios, termos inventados e condições que dependem de fatos ausentes. Se for cálculo, todas as opções devem conter somente o resultado na unidade solicitada. Se for SQL, use conjuntos ou tuplas comparáveis, não troque valores aleatoriamente. Em tarefas de projeto, explicite as dependências antes e depois. Retorne exclusivamente um objeto JSON com as chaves enunciado, resposta_correta, explicacao e planos; planos é uma lista de seis objetos com exatamente erro, refutacao e proposta (textos). Não use letras ou índices de alternativas. Não acrescente campos."""
def norm(x):return v2.canonical(x)
def parse_bank(data,spec):
    if not isinstance(data,dict) or set(data)!={"enunciado","resposta_correta","explicacao","planos"}:raise ValueError("campos do banco")
    stem=v2.parse_stem({k:data[k] for k in ("enunciado","resposta_correta","explicacao")},spec)
    en=stem["enunciado"]
    if len(re.findall(r"(?im)^\s*(?:\*\*)?[A-E][.)]\s+",en))>=2 or (en.rfind("?")>=0 and len(re.findall(r"(?m)^\s*[1-5][.)]\s+",en[en.rfind("?")+1:]))>=2):raise ValueError("alternativas no enunciado")
    if not isinstance(data["planos"],list) or not 4<=len(data["planos"])<=6:raise ValueError("quatro a seis planos")
    seen={norm(stem["resposta_correta"])};out=[]
    for x in data["planos"]:
        if not isinstance(x,dict) or set(x)!={"erro","refutacao","proposta"} or any(not isinstance(a,str) or not a.strip() for a in x.values()):raise ValueError("plano inválido")
        if norm(x["proposta"]) in seen or len(x["proposta"])>350:raise ValueError("proposta duplicada ou extensa")
        seen.add(norm(x["proposta"]));out.append(x)
    return stem,out
def prepare(source,client,key):
    cid=source["case_id"];path=OUT/"fixtures"/(cid+".json")
    h=digest([source,MODEL,SYSTEM,TH])
    r=read(path) if path.exists() else {"protocol":h,"source_sha":digest(source),"case_id":cid,"specification":source["specification"],"reference":source["reference"],"reference2":source["reference2"],"attempts":[]}
    if r["protocol"]!=h:raise RuntimeError("Fixture protocolo diferente.")
    if "stem" in r:return r
    # Keep context compact for Groq TPM. Original RAG evidence remains saved.
    for i in range(2):
        if i>=len(r["attempts"]):
            payload={"specification":source["specification"],"rag1":source["reference"]["texto"][:2400],"rag2":source["reference2"]["texto"][:1600],
                     "feedback":[a.get("error") or a.get("nucleus",{}).get("scores") for a in r["attempts"]]}
            if i:time.sleep(65)
            t=time.perf_counter();resp=client.chat.completions.create(model=MODEL,temperature=.25,response_format={"type":"json_object"},max_tokens=2500,
                messages=[{"role":"system","content":SYSTEM},{"role":"user","content":json.dumps(payload,ensure_ascii=False)}])
            g={"raw":resp.choices[0].message.content or "","model":resp.model,"seconds":round(time.perf_counter()-t,4),"usage":resp.usage.model_dump() if resp.usage else {},
               "finish_reason":resp.choices[0].finish_reason}
            r["attempts"].append(g);save(path,r)
        a=r["attempts"][i]
        if "error" in a:continue
        if "stem" not in a:
            try:
                if a["finish_reason"]!="stop":raise ValueError("resposta incompleta")
                a["stem"],a["plans"]=parse_bank(json.loads(a["raw"]),source["specification"])
            except (ValueError,TypeError) as exc:a["error"]=str(exc);save(path,r);continue
            save(path,r)
        if "nucleus" not in a:
            from haila.contracts import NucleoQuestao
            from haila.structural import avaliar_nucleo
            from politica_rf import classify
            hard,alerts=classify(avaliar_nucleo(NucleoQuestao(**a["stem"]),r["reference"]["texto"]))
            a["nucleus_rf"]=hard;a["nucleus_alerts"]=alerts;save(path,r)
            if hard:a["error"]="núcleo bloqueado por RF";save(path,r);continue
            a["nucleus"]=oc.check(key,{"nucleo":a["stem"],"specification":r["specification"],"reference":r["reference"]["texto"]},
                {"gabarito_correto":"O gabarito proposto é tecnicamente correto e sustentado pelos fatos?","enunciado_claro":"As informações permitem determinar a resposta sem pressupostos?","alinhamento":"A tarefa exige o objetivo indicado?"})
            save(path,r)
        if all(v>=TH for v in a["nucleus"]["scores"].values()):
            r["stem"]=a["stem"];r["plans"]=a["plans"];r["status"]="preparado";save(path,r);return r
    r["status"]="nucleo_revisao";save(path,r);return r
def parse_one(raw):
    s=raw.strip()
    if s.startswith("{"):
        try:d=json.loads(s)
        except ValueError:return None
        if isinstance(d,dict) and set(d)=={"distratores"} and isinstance(d["distratores"],list) and len(d["distratores"])==1 and isinstance(d["distratores"][0],str):s=d["distratores"][0].strip()
        else:return None
    # Permit a single plain text option; refuse explanations and multiple lines.
    if not s or len(s)>350 or "\n" in s or re.match(r"(?i)^(?:[A-E][.)]|distrator:|alternativa:|resposta:)",s) or any(c in s for c in "{}"):return None
    return s
def refine(model,tok,arm,f,plan,n):
    import torch
    s=f["stem"]
    messages=[{"role":"system","content":"Reescreva UMA alternativa incorreta em português para representar o erro dado, sem mudar o significado errado. Preserve os fatos, formato, unidade e extensão da resposta correta. Retorne somente o texto da alternativa, sem letra, sem justificativa."},
              {"role":"user","content":f"Questão: {s['enunciado']}\nGabarito: {s['resposta_correta']}\nErro: {plan['erro']}\nProposta incorreta: {plan['proposta']}\nReescreva a proposta de forma clara e tecnicamente coerente com esse erro."}]
    ids=tok.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,return_tensors="pt",**({"enable_thinking":False} if arm=="smollm3" else {}))
    if isinstance(ids,Mapping):ids=ids["input_ids"]
    ids=ids.to(next(model.parameters()).device)
    seed=20261220+int(f["case_id"][1:])*100+n;torch.manual_seed(seed);t=time.perf_counter()
    with torch.inference_mode():out=model.generate(input_ids=ids,attention_mask=torch.ones_like(ids),max_new_tokens=128,do_sample=True,temperature=.4,top_p=.9,pad_token_id=tok.pad_token_id,use_cache=True)
    new=out[0,ids.shape[1]:]
    return {"raw":tok.decode(new,skip_special_tokens=True,clean_up_tokenization_spaces=False),"messages":messages,"seconds":round(time.perf_counter()-t,4),"input_tokens":int(ids.shape[1]),"output_tokens":int(len(new)),"seed":seed}
def assess(f,arm,key,c2,model=None,tok=None,meta=None):
    from auditoria import rubric
    from qualidade import INC,PLAUS,DIST
    cid=f["case_id"];path=OUT/arm/(cid+".json");h=digest([f,arm,meta,hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),oc.MODEL,TH])
    r=read(path) if path.exists() else {"protocol":h,"origin":"LLM_propostas" if arm=="llm" else "SLM_refinamento_de_proposta_LLM","arm":arm,"case_id":cid,"candidates":[],"status":"em_andamento","model_meta":meta}
    if r["protocol"]!=h:raise RuntimeError("Protocolo diferente.")
    if r["status"]!="em_andamento":return r
    for n,p in enumerate(f["plans"]):
        if n==len(r["candidates"]):
            g=refine(model,tok,arm,f,p,n) if arm!="llm" else None
            x=parse_one(g["raw"]) if g else p["proposta"]
            row={"plan":p,"generation":g,"text":x,"copy":norm(x)==norm(p["proposta"]) if x else None}
            if not x:row["blocking"]=[{"codigo":"formato_saida"}]
            else:
                hard,alerts=c2.candidate_rf(f,x)
                if any(norm(x)==norm(a["text"]) for a in r["candidates"] if a.get("text")):hard.append({"codigo":"duplicado"})
                row.update(blocking=hard,alerts=alerts)
            r["candidates"].append(row);save(path,r)
        row=r["candidates"][n]
        if not row["blocking"] and "individual" not in row:
            state={"enunciado":f["stem"]["enunciado"],"gabarito":f["stem"]["resposta_correta"],"referencia":f["reference"]["texto"],
                   "candidato":row["text"],"erro_previsto":p["erro"],"alternativas_anteriores":[a["text"] for a in r["candidates"][:n] if a.get("individual")]}
            row["individual"]=oc.check(key,state,{"incorreto":INC,"plausivel":PLAUS,"distinto":DIST});save(path,r)
        print(arm,cid,n+1,"bloqueado" if row["blocking"] else row["individual"]["scores"],flush=True)
    candidates=[a for a in r["candidates"] if "individual" in a]
    def score(x):d=x["individual"]["scores"];return (all(v>=TH for v in d.values()),min(d["incorreto"],d["distinto"]),d["plausivel"])
    if len(candidates)<4:r["status"]="sem_montagem";save(path,r);return r
    if "montage" not in r:
        for combo in sorted(itertools.combinations(candidates,4),key=lambda xs:tuple(sum(score(x)[i] for x in xs) for i in range(3)),reverse=True):
            q,flags,hard,alerts=c2.evaluate_rf(f,[x["text"] for x in combo])
            m={"question":q,"flags_original":flags,"blocking":hard,"alerts":alerts,"individuais_estritos":all(score(x)[0] for x in combo)}
            if not hard:break
        r["montage"]=m;save(path,r)
    m=r["montage"];q=m["question"]
    if m["blocking"]:r["status"]="bloqueada_rf"
    else:
        state,criteria=v2.dual.blind_input(q,f)
        if "blind" not in m:m["blind"]=oc.check(key,state,criteria);save(path,r)
        if "global" not in m:m["global"]=oc.check(key,{"questao":q,"specification":c2.spec_curta(f),"reference":c2.refs(f)},rubric(q,True));save(path,r)
        m["strict"]=m["individuais_estritos"] and c2.strict_ok(q,m["global"],m["blind"])
        r["status"]="aprovada_jev" if m["strict"] else "candidata_revisao"
    save(path,r);return r
def summary():
    result={}
    for arm in ("llm",*v2.ARMS):
        rs=[read(p) for p in sorted((OUT/arm).glob("Q*.json"))];cs=[a for r in rs for a in r["candidates"]]
        gens=[a["generation"] for a in cs if a["generation"]]
        calls=[a["individual"] for a in cs if "individual" in a]+[r["montage"][k] for r in rs if "montage" in r for k in ("global","blind") if k in r["montage"]]
        result[arm]={"estados":dict(Counter(r["status"] for r in rs)),"candidatos":len(cs),"bloqueados":sum(bool(a["blocking"]) for a in cs),
            "copias_proposta":sum(a["copy"] is True for a in cs) if arm!="llm" else None,
            "segundos_slm":sum(a["seconds"] for a in gens),"tokens_slm_entrada":sum(a["input_tokens"] for a in gens),"tokens_slm_saida":sum(a["output_tokens"] for a in gens),
            "jev":v2.usage(calls,"input_tokens","output_tokens")}
    save(OUT/"resumo.json",result);print(json.dumps(result,ensure_ascii=False,indent=2))
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--casos",type=int,default=1,choices=(1,3));ap.add_argument("--preparar",action="store_true");ap.add_argument("--mostrar",action="store_true");ap.add_argument("--testar",action="store_true");a=ap.parse_args()
    if a.testar:
        assert parse_one('{"distratores":["5 MSS"]}')=="5 MSS" and parse_one("4 MSS")=="4 MSS" and parse_one("A) 2 MSS")==None and parse_one("a\nb")==None
        print("OK: parser unitário, opção textual e JSON simples (simulado)");return
    if a.mostrar:return summary()
    import fcntl
    import haila
    import executar as c2
    from openai import OpenAI
    haila.__path__.insert(0,str(v2.OLD))
    key=os.environ.get("OPENCODE_API_KEY","").strip()
    if not key:raise RuntimeError("OPENCODE_API_KEY não configurada.")
    groq=os.environ.get("GROQ_API_KEY","").strip()
    OUT.mkdir(parents=True,exist_ok=True)
    with (OUT/".lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        fixtures=[]
        for i,p in enumerate(sorted((v2.OUT/"fixtures").glob("Q*.json"))[:a.casos]):
            source=read(p);path=OUT/"fixtures"/p.name
            if path.exists() and "stem" in read(path):f=read(path)
            else:
                if not groq:raise RuntimeError("GROQ_API_KEY é necessária para preparar núcleos.")
                if i:time.sleep(65)
                f=prepare(source,OpenAI(api_key=groq,base_url="https://api.groq.com/openai/v1",max_retries=0,timeout=120),key)
            print(p.stem,f["status"],flush=True)
            if f["status"]!="preparado":raise RuntimeError("Núcleo não passou; não iniciar SLM.")
            fixtures.append(f)
        if len(fixtures)!=a.casos:raise RuntimeError("Fixtures de origem insuficientes.")
        if a.preparar:return
        for f in fixtures:assess(f,"llm",key,c2)
        for arm in v2.ARMS:
            model,tok,meta=c2.load_model(arm)
            for f in fixtures:assess(f,arm,key,c2,model,tok,meta)
            del model,tok;gc.collect()
            import torch
            if torch.cuda.is_available():torch.cuda.empty_cache()
        summary()
if __name__=="__main__":main()
