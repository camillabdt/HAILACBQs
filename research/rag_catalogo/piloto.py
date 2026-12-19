"""New experimental arm: curated contrastive vocabulary + label constraint.
Uses frozen hybrid RAG2 refs; no changes to historical outputs.
"""
import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from catalogo import load,prepare,flags,duplicate_concepts

ROOT=Path.cwd()
OLD=ROOT/"runtime/campanha-final"
SOURCE=ROOT/"runtime/campanha-pareada-100"
HYBRID=ROOT/"runtime/rag-hybrid/hybrid"
OUT=ROOT/"runtime/rag-catalogo/isolamento-v1"
sys.path.insert(0,str(OLD))

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--gerar",action="store_true")
    p.add_argument("--arm",choices=["qwen","smollm3"])
    a=p.parse_args()
    import campanha
    import executar as c2
    import auditoria
    import fcntl
    data,index=load()
    OUT.mkdir(parents=True,exist_ok=True)
    lock=(OUT/".lock").open("a")
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise RuntimeError("Outra execução em andamento.") from None
    h=hashlib.sha256(b"".join(x.read_bytes() for x in sorted(Path(__file__).parent.glob("*.py")))+
                     Path(__file__).with_name("catalogo.json").read_bytes()+
                     b"".join(x.read_bytes() for x in sorted(OLD.glob("*.py")))).hexdigest()
    inputs=campanha.cases(SOURCE)
    ready={}
    for cid in ("Q001","Q002"):
        digest,f=inputs[cid]
        ref_path=HYBRID/"referencias2"/(cid+".json")
        ref=json.loads(ref_path.read_text())
        if ref["input_sha256"]!=digest or ref.get("reference2") is None:
            raise RuntimeError(cid+": referência híbrida inválida")
        fixture=prepare(f,ref["reference2"],data,index)
        ready[cid]=(digest,fixture)
        frozen={"input_sha256":digest,"fixture":fixture,"hybrid_ref_sha256":hashlib.sha256(ref_path.read_bytes()).hexdigest(),"protocol":h}
        dst=OUT/"fixtures"/(cid+".json")
        if dst.exists() and json.loads(dst.read_text())!=frozen:
            raise RuntimeError(cid+": fixture mudou, preserve saída anterior.")
        auditoria.save(dst,frozen)
        print(cid,"conceito correto:",fixture["catalog_key"],"opções possíveis:",len(data["concepts"])-1,flush=True)
    if not a.gerar:
        print("Preparado sem SLM/Jev. Para gerar, use --gerar.");return
    from haila.jev import JevSemanticEvaluator
    key=(os.getenv("OPENROUTER_API_KEY") or os.getenv("TYPESAFE_API_KEY") or "").strip()
    if not key.startswith("sk-or-"):raise RuntimeError("Configure OpenRouter no .env")
    judge=JevSemanticEvaluator(api_key=key,endpoint="https://openrouter.ai/api/v1/decisions",model="typesafe/jev-1.14",mode="shadow",max_retries=2)
    import haila
    haila.__path__.insert(0,str(OLD))
    c2.OUT=OUT
    c2.protocol=lambda:h
    c2.SYSTEM += " Para questões de classificação use exclusivamente os rótulos técnicos do catálogo inserido na referência2, exatamente como escritos, sem inventar rótulos. Selecione quatro conceitos diferentes do gabarito e entre si, próximos do fenômeno descrito. Não use propriedades ACID ou mecanismos de bloqueio como opções de uma questão sobre anomalias."
    original_candidate=c2.candidate_rf
    original_evaluate=c2.evaluate_rf
    def candidate(f,text):
        hard,alerts=original_candidate(f,text)
        return hard+flags(f,text,index),alerts
    def evaluate(f,ds):
        q,raw,hard,alerts=original_evaluate(f,ds)
        if duplicate_concepts(ds,index):
            hard.append({"codigo":"catalogo_conceitos_equivalentes","severidade":"bloqueante","evidencia":ds,"reparo":"DISTRATORES"})
        return q,raw,hard,alerts
    c2.candidate_rf=candidate
    c2.evaluate_rf=evaluate
    for arm in ([a.arm] if a.arm else c2.MODELOS):
        start=time.perf_counter()
        try:
            model,tok,meta=c2.load_model(arm);meta["adapter"]="ativo"
            for cid,(digest,f) in ready.items():
                print(arm,cid,"iniciando/retomando",flush=True)
                r=c2.attempt(f,digest,arm,meta,lambda n,feedback:c2.generate(model,tok,arm,f,n,feedback),judge,OUT/arm/(cid+".json"))
                print(arm,cid,r["status"],flush=True)
            del model,tok
            import gc,torch
            gc.collect()
            if torch.cuda.is_available():torch.cuda.empty_cache()
        finally:
            with (OUT/"tempos_execucao.jsonl").open("a") as log:
                log.write(json.dumps({"arm":arm,"seconds":round(time.perf_counter()-start,4),"epoch":time.time()})+"\n")
            c2.summary()
            s=json.loads((OUT/"resumo.json").read_text())
            for row in s.values():row["planejadas"]=2
            auditoria.save(OUT/"resumo.json",s)
            print(json.dumps(s,ensure_ascii=False,indent=2))
    lock.close()

if __name__=="__main__":main()
