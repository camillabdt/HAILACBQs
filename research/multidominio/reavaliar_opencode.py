"""Auditoria pareada de avaliadores em itens congelados. OpenCode Jev 1.13 gratuito.
Nenhuma inferência por SLM ou LLM paga. Não sobrescreve resultados Jev 1.14.
"""
import argparse, hashlib, json, math, os, time, subprocess, tempfile
from pathlib import Path
import executar_v2 as v2
import diagnostico_sql_v4 as diag

ROOT=Path.cwd()
OUT=ROOT/"runtime/multidominio-opencode-jev113"
URL="https://opencode.ai/inference/systemone/v1/systemone"
MODEL="jev-1.13-free"
TH=.8
read,save,digest=v2.read,v2.save,v2.digest
def validate(raw,criteria):
    if raw.get("model")!=MODEL:raise ValueError("Modelo retornado inesperado: "+str(raw.get("model")))
    answers=raw.get("answers",{})
    if set(answers)!=set(criteria):raise ValueError("Critérios ausentes ou inesperados.")
    scores={}
    for k in criteria:
        value=answers[k].get("noul")
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not 0<=value<=1:raise ValueError("Escore inválido: "+k)
        scores[k]=value
    usage=raw.get("usage") or {}
    if usage.get("cost")!=0 or usage.get("opencode",{}).get("billing_source")!="free":
        raise RuntimeError("Resposta não confirmou faturamento gratuito; interrompido.")
    return scores
def check(key,state,criteria):
    payload={"model":MODEL,"state":state,"questions":{k:{"type":"noul","instructions":v,"criteria":{"true":"O critério está atendido.","false":"O critério não está atendido."}} for k,v in criteria.items()}}
    start=time.perf_counter()
    # Match the successful curl smoke test. The credential stays out of argv.
    # No automatic repeat: the remote service may have processed a failed call.
    if "\r" in key or "\n" in key:raise ValueError("Chave inválida.")
    with tempfile.TemporaryFile(mode="w+b") as headers:
        headers.write(("Authorization: Bearer "+key+"\nContent-Type: application/json\n").encode())
        headers.seek(0)
        proc=subprocess.run(["curl","-sS","--max-time","120","--request","POST",URL,
            "--header","@/proc/self/fd/"+str(headers.fileno()),"--data-binary","@-",
            "--write-out","\n%{http_code}"],input=json.dumps(payload,ensure_ascii=False).encode(),
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,pass_fds=(headers.fileno(),),check=False)
    if proc.returncode!=0:
        reason=proc.stderr.decode(errors="replace").replace(key,"[REDACTED]")[:350]
        raise RuntimeError("Falha no curl: "+reason+"; retome após resolver a conexão.")
    body,sep,status=proc.stdout.rpartition(b"\n")
    if not sep or len(status)!=3 or not status.isdigit():raise RuntimeError("Status HTTP ausente.")
    if status!=b"200":
        reason=body.decode(errors="replace").replace(key,"[REDACTED]")[:650]
        raise RuntimeError("OpenCode HTTP "+status.decode()+"; corpo: "+reason+"; respostas anteriores preservadas.")
    try:raw=json.loads(body)
    except ValueError:raise RuntimeError("Resposta HTTP 200 sem JSON válido.") from None
    return {"model":raw["model"],"provider":"opencode","scores":validate(raw,criteria),"usage":raw.get("usage"),"seconds":round(time.perf_counter()-start,4),"raw":raw}
def make_cases(only_controls):
    f=read(diag.SOURCE)
    cases,rows=diag.controls()
    for name,q in cases.items():
        p=diag.OUT/(name+".json")
        prior=read(p).get("jev_global",{}) if p.exists() else {}
        yield name,q,f,prior,"controle_manual",None
    if only_controls:return
    p=diag.BASE/"Q001.json"
    if p.exists():
        a=read(p)["attempts"][0].get("montage",{})
        if a.get("question") and not a.get("blocking"):
            prior_path=diag.OUT/"baseline_v3_Q001.json"
            prior=read(prior_path).get("jev_global",{}) if prior_path.exists() else a.get("jev_global",{})
            yield "baseline_v3_Q001",a["question"],f,prior,"LLM_v3",None
    for arm in v2.ARMS:
        for p in sorted((v2.OUT/arm).glob("Q*.json")):
            r=read(p);m=r.get("montage") or {}
            if not m.get("question") or m.get("blocking"):
                print(arm,p.stem,"sem montagem elegível; preservado",r.get("status"),flush=True);continue
            f=read(v2.OUT/"fixtures"/p.name)
            yield arm+"_"+p.stem,m["question"],f,m.get("jev_global",{}),arm,r.get("status")
def comparison(r):
    new=r.get("global",{}).get("scores",{});old=r.get("old",{}).get("scores",{})
    if not new:return {}
    return {k:round(new[k]-old[k],4) for k in new if k in old}
def run_one(key,name,q,f,prior,origin,old_status):
    import executar as c2
    from auditoria import rubric
    path=OUT/"casos"/(name+".json")
    state={"questao":q,"specification":c2.spec_curta(f),"reference":c2.refs(f)}
    criteria=rubric(q,True)
    blind_state,blind_criteria=v2.dual.blind_input(q,f)
    h=digest([MODEL,state,criteria,blind_state,blind_criteria,prior,TH,origin])
    r=read(path) if path.exists() else {"protocolo":h,"id":name,"origin":origin,"old_status":old_status,"question":q,"old":prior}
    if r["protocolo"]!=h:raise RuntimeError("Protocolo diferente; preservar pasta anterior.")
    for field,st,cr in (("global",state,criteria),("blind",blind_state,blind_criteria)):
        if field not in r:
            r[field]=check(key,st,cr);save(path,r)
    r["blind_ok"]=c2.blind_ok(r["blind"]["scores"],q["correta"])
    r["all_global_ge_080"]=all(v>=TH for v in r["global"]["scores"].values())
    r["strict_global_blind"]=c2.strict_ok(q,r["global"],r["blind"])
    r["delta"]=comparison(r)
    save(path,r)
    print(name,"cego",r["blind_ok"],"plausibilidade",r["global"]["scores"].get("plausibilidade_conjunto"),
          "sem_pista",r["global"]["scores"].get("sem_pista_lexical"),"global_e_cego",r["strict_global_blind"],
          "delta",json.dumps({k:v for k,v in r["delta"].items() if "plausiv" in k or "pista" in k}),flush=True)
def summary():
    rows=[read(p) for p in sorted((OUT/"casos").glob("*.json"))]
    calls=[r[k] for r in rows for k in ("global","blind") if k in r]
    by={r["id"]:r for r in rows}
    result={"model":MODEL,"provider":"opencode","casos_registrados":len(rows),"casos_completos":sum("strict_global_blind" in r for r in rows),
            "chamadas":len(calls),"segundos":sum(r["seconds"] for r in calls),
            "tokens_entrada":sum(r["usage"]["input_tokens"] for r in calls),"tokens_saida":sum(r["usage"]["output_tokens"] for r in calls),
            "custo_reportado":sum(r["usage"]["cost"] for r in calls),"casos":{r["id"]:{k:r.get(k) for k in ("origin","blind_ok","all_global_ge_080","strict_global_blind","delta")} for r in rows},
            "nota":"Reavaliação dos mesmos itens; não é geração nova nem aprovação dupla. Controles manuais não são questões HAILA. Nenhum limiar foi ajustado."}
    names=("manual_erros_de_execucao","controle_distrator_absurdo","controle_pista_explicita")
    if all("global" in by.get(k,{}) for k in names):
        good,bad,cue=[by[k]["global"]["scores"] for k in names]
        result["contrastes"]={"plausibilidade":round(good["d0_plausivel"]-bad["d0_plausivel"],4),"sem_pista":round(good["sem_pista_lexical"]-cue["sem_pista_lexical"],4)}
    save(OUT/"resumo.json",result);print(json.dumps(result,ensure_ascii=False,indent=2))
def selftest():
    cr={"teste":"A afirmação está correta?"}
    raw={"model":MODEL,"answers":{"teste":{"noul":.98}},"usage":{"cost":0,"opencode":{"billing_source":"free"}}}
    assert validate(raw,cr)=={"teste":.98}
    for bad in ({**raw,"model":"jev-1.14"},{**raw,"answers":{}},{**raw,"usage":{"cost":1}},{**raw,"answers":{"teste":{"noul":True}}}):
        try:validate(bad,cr)
        except (ValueError,RuntimeError):pass
        else:raise AssertionError("Deveria rejeitar.")
    print("OK: validação simulada de versão, critérios, escores e faturamento gratuito.")
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--testar",action="store_true");ap.add_argument("--somente-controles",action="store_true");ap.add_argument("--mostrar",action="store_true");a=ap.parse_args()
    if a.testar:return selftest()
    if a.mostrar:return summary()
    key=os.environ.get("OPENCODE_API_KEY","").strip()
    if not key:raise RuntimeError("Configure OPENCODE_API_KEY; não use chave OpenRouter.")
    import fcntl
    OUT.mkdir(parents=True,exist_ok=True)
    with (OUT/".lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:
            for args in make_cases(a.somente_controles):run_one(key,*args)
        finally:summary()
if __name__=="__main__":main()
