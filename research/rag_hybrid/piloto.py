"""RAG2 ablation: use frozen original C2 nuclei, same SLM adapters and C2 judge.
No overwrite of original C2; no regeneration of nuclei in this experiment.
"""
import argparse
import csv
import hashlib
import json
import os
import sys
import time
from pathlib import Path

from haila.rag_semantic import SemanticRAG
from haila.rag import rag_from_env

ROOT=Path.cwd()
OLD=ROOT/"runtime/campanha-final"
SOURCE=ROOT/"runtime/campanha-pareada-100"
sys.path.insert(0,str(OLD))

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--casos",type=int,default=2)
    p.add_argument("--mode",choices=["hybrid","rerank"],default="rerank")
    p.add_argument("--arm",choices=["qwen","smollm3"])
    p.add_argument("--gerar",action="store_true",help="Executa SLMs e Jev; por padrão só recupera.")
    p.add_argument("--corpus",type=Path,default=ROOT/"backend/fontes_rag.jsonl")
    a=p.parse_args()
    if not 1<=a.casos<=100:p.error("casos 1 a 100")
    if not OLD.is_dir() or not SOURCE.is_dir():p.error("requer campanha-final e campanha-pareada-100 em runtime/")
    import campanha
    import executar as c2
    import auditoria
    from haila import rag_semantic
    out=ROOT/"runtime/rag-hybrid"/a.mode
    out.mkdir(parents=True,exist_ok=True)
    import fcntl
    lock=(out/".lock").open("a")
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise RuntimeError("Outra execução em andamento nessa condição.") from None
    protocol_hash=hashlib.sha256(Path(__file__).read_bytes()+Path(rag_semantic.__file__).read_bytes()+
                                 Path(rag_from_env.__code__.co_filename).read_bytes()+
                                 b"".join(x.read_bytes() for x in sorted(OLD.glob("*.py")))).hexdigest()
    settings={"protocol":protocol_hash,"corpus":sha(a.corpus),"mode":a.mode,
              "env":{k:os.getenv(k) for k in ("HAILA_RAG_EMBED_MODEL","HAILA_RAG_EMBED_REVISION","HAILA_RAG_RERANK_MODEL","HAILA_RAG_RERANK_REVISION","HAILA_RAG_DEVICE","HAILA_RAG_DENSE_MIN","HAILA_RAG_TOP_K","HAILA_RAG_MIN_SCORE","HAILA_RAG_MIN_FOCUS_COVERAGE")}}
    config=out/"protocolo.json"
    if config.exists() and json.loads(config.read_text())!=settings:
        raise RuntimeError("Protocolo ou corpus mudou. Preserve a pasta anterior e use nova execução.")
    auditoria.save(config,settings)
    inputs=list(campanha.cases(SOURCE).items())[:a.casos]
    ready={}
    rag=None
    for cid,(digest,f) in inputs:
        pth=out/"referencias2"/(cid+".json")
        old_path=OLD/"resultados/referencias2"/(cid+".json")
        if not old_path.exists():raise RuntimeError(f"{cid}: referência C2 ausente")
        old=json.loads(old_path.read_text())
        if old["sha256"]!=digest:raise RuntimeError(f"{cid}: núcleo C2 alterado")
        if old.get("corpus_sha256")!=settings["corpus"]:
            raise RuntimeError(f"{cid}: corpus difere do usado em C2; comparação controlada inválida. Restaure o corpus original.")
        if pth.exists():
            r=json.loads(pth.read_text())
            if r["input_sha256"]!=digest:raise RuntimeError(f"{cid}: fixture divergente")
        else:
            if rag is None:
                rag=SemanticRAG(a.corpus,mode=a.mode)
                models={"embedding":rag.embedding_id,"embedding_revision":rag.embedding_revision,
                        "reranker":rag.reranker_id if a.mode=="rerank" else None,
                        "reranker_revision":rag.reranker_revision if a.mode=="rerank" else None}
                mp=out/"modelos_rag.json"
                if mp.exists() and json.loads(mp.read_text())!=models:
                    raise RuntimeError("Revisões dos modelos RAG mudaram; não misture resultados.")
                auditoria.save(mp,models)
                if not rag.embedding_revision or (a.mode=="rerank" and not rag.reranker_revision):
                    print("AVISO: revisão não resolvida; informe HAILA_RAG_EMBED_REVISION / HAILA_RAG_RERANK_REVISION para campanha definitiva.",flush=True)
            try:
                ref=rag(f["specification"],stem=f["stem"]).to_dict()
                r={"input_sha256":digest,"reference2":ref,"rag2_status":"recuperado"}
            except ValueError as exc:
                r={"input_sha256":digest,"reference2":None,"rag2_status":"sem_evidencia","error":str(exc)}
            r["baseline_ids"]=(old.get("reference2") or {}).get("metadados",{}).get("fontes_ids",[])
            auditoria.save(pth,r)
        ids=(r.get("reference2") or {}).get("metadados",{}).get("fontes_ids",[])
        print(cid,r["rag2_status"],"C2:",r["baseline_ids"],"novo:",ids,flush=True)
        if r["reference2"] is not None:
            ready[cid]=(digest,{**f,"reference2":r["reference2"],"rag2_status":r["rag2_status"]})
    auditoria.save(out/"preparacao.json",{"planejados":len(inputs),"recuperados":len(ready),"sem_evidencia":len(inputs)-len(ready),"casos_recuperados":list(ready)})
    if not a.gerar:
        print("Apenas recuperação. Sem SLM/Jev. Para gerar, use --gerar.")
        return
    if not ready:raise RuntimeError("Nenhum caso com evidência; nenhuma questão gerada.")
    del rag
    import gc
    gc.collect()
    from haila.jev import JevSemanticEvaluator
    key=(os.getenv("OPENROUTER_API_KEY") or os.getenv("TYPESAFE_API_KEY") or "").strip()
    if not key.startswith("sk-or-"):raise RuntimeError("Configure OpenRouter no .env")
    judge=JevSemanticEvaluator(api_key=key,endpoint="https://openrouter.ai/api/v1/decisions",model="typesafe/jev-1.14",mode="shadow",max_retries=2)
    # Reuse unmodified C2 generation/validation and seed/budget; isolate output/provenance.
    import haila
    haila.__path__.insert(0,str(OLD))
    c2.OUT=out
    c2.protocol=lambda:protocol_hash
    for arm in ([a.arm] if a.arm else c2.MODELOS):
        start=time.perf_counter()
        try:
            model,tok,meta=c2.load_model(arm);meta["adapter"]="ativo"
            for cid,(digest,f) in ready.items():
                print(arm,cid,"iniciando/retomando",flush=True)
                r=c2.attempt(f,digest,arm,meta,lambda n,feedback:c2.generate(model,tok,arm,f,n,feedback),judge,out/arm/(cid+".json"))
                print(arm,cid,r["status"],flush=True)
            del model,tok
            gc.collect()
            import torch
            if torch.cuda.is_available():torch.cuda.empty_cache()
        finally:
            with (out/"tempos_execucao.jsonl").open("a") as log:
                log.write(json.dumps({"arm":arm,"seconds":round(time.perf_counter()-start,4),"epoch":time.time()})+"\n")
            c2.summary()
            # Original summary uses 100 planned per model; rectify for the current pilot.
            s=json.loads((out/"resumo.json").read_text())
            for arm_name,row in s.items():
                row["planejadas"]=len(inputs);row["sem_evidencia_rag2"]=len(inputs)-len(ready)
            auditoria.save(out/"resumo.json",s)
            print(json.dumps(s,ensure_ascii=False,indent=2))
    lock.close()

if __name__=="__main__":main()
