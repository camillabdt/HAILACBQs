#!/usr/bin/env python3
"""Campanha pareada: mesmo orquestrador Studio, núcleos e RAG2 compartilhados."""
import argparse, collections, csv, fcntl, gc, hashlib, importlib.metadata, json, os, re, sys, time, uuid
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from datetime import datetime, timezone
from haila.contracts import NucleoQuestao, RedFlag, ReferenciaRAG
from haila.generator import QwenDistractorGenerator, BestOfNDistractorGenerator, DeterministicPoolSelector, EnadeStemGenerator
from haila.hybrid import HybridDistractorGenerator
from haila.orchestrator import HailaOrchestrator, _candidate_key
from haila.repository import HailaRepository
from haila.rag import rag_from_env
from haila.redflags import deterministic_analyzer_from_env
from haila.novos_controles import VERSION, flags_item
from haila.reparo_local import VERSION as REPAIR_VERSION, LOCAL_BUDGET
from haila.slm_config import resolve_adapter_path
from campanha_consolidada_rf import natureza
import campanha_studio_final as old

BASE=Path("runtime/campanha-pareada-rf-nemotron-reparo-local")
REMOTE_MODEL="nvidia/nemotron-3.5-super-vl:free"
REMOTE_URL="https://openrouter.ai/api/v1/chat/completions"
REMOTE_PARAMS={"temperature":0.7,"max_tokens":8192,"response_format":{"type":"json_object"},"provider":{"only":["nvidia"],"allow_fallbacks":False,"require_parameters":True}}
SOURCE=Path("runtime/campanha-studio-final-v2-multidominio")
ARMS=("qwen_rag2","smollm3_rag2","qwen_sem_rag2")
N=50
COMPLETE="GENERATION_COMPLETED"
QWEN="Qwen/Qwen2.5-1.5B-Instruct"
SMOL="HuggingFaceTB/SmolLM3-3B"


class RemoteError(RuntimeError):
    def __init__(self,status,headers,message):
        self.status_code=status
        self.response=type("Response",(),{"headers":headers})()
        super().__init__(message)

def retry_wait(headers):
    import math
    from email.utils import parsedate_to_datetime
    candidates=[]
    for k in ("retry-after","x-ratelimit-reset"):
        val=headers.get(k)
        if not val:continue
        try:
            n=float(val)
            if k=="x-ratelimit-reset":
                n=n/1000 if n>1e12 else n
                n=n-time.time()
            if math.isfinite(n) and n>0:candidates.append(n)
        except (ValueError,TypeError):
            try:candidates.append(max(0,parsedate_to_datetime(val).timestamp()-time.time()))
            except (ValueError,TypeError,OverflowError):pass
    return max(candidates,default=300)+5

class RemoteCaller:
    def __init__(self,root):
        self.root=root;self.last_usage=None;self.last_meta={};self.owner=None
    def log(self,event):
        self.root.mkdir(parents=True,exist_ok=True)
        with (self.root/"llm_chamadas.jsonl").open("a",encoding="utf-8") as f:
            f.write(json.dumps(event,ensure_ascii=False)+"\n")
            f.flush();os.fsync(f.fileno())
    def __call__(self,system,user):
        self.last_usage=None;self.last_meta={}
        key=os.environ["OPENROUTER_API_KEY"]
        event={"call_id":str(uuid.uuid4()),"id":self.owner.case_id,"anchor":self.owner.anchor,"modelo_solicitado":REMOTE_MODEL,
               "inicio_utc":datetime.now(timezone.utc).isoformat(),"prompt_sha256":digest([system,user])}
        self.log({**event,"status":"iniciada"})
        t=time.monotonic()
        request=Request(REMOTE_URL,data=json.dumps({"model":REMOTE_MODEL,"messages":[{"role":"system","content":system},{"role":"user","content":user}],**REMOTE_PARAMS}).encode(),headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
        try:
            with urlopen(request,timeout=180) as resp:
                data=json.load(resp)
            if data.get("error"):
                err=data["error"];raise RemoteError(int(err.get("code",500)),{},str(err.get("message","erro remoto")))
            self.last_usage=data.get("usage") or {}
            self.last_meta={"modelo_retornado":data.get("model"),"provedor":data.get("provider"),"response_id":data.get("id"),"segundos":time.monotonic()-t}
            event.update(self.last_meta,usage=self.last_usage)
            if data.get("model")!=REMOTE_MODEL or str(data.get("provider","")).casefold()!="nvidia":
                raise RuntimeError("Proveniência remota inesperada; campanha pausada: "+str(self.last_meta))
            choice=data["choices"][0]
            event["finish_reason"]=choice.get("finish_reason")
            if choice.get("finish_reason")!="stop":
                raise ValueError("Saída remota não concluída: "+str(choice.get("finish_reason")))
            content=choice["message"].get("content")
            if not isinstance(content,str) or not content.strip():
                raise ValueError("Saída remota vazia")
            event["saida"]=content
            self.log({**event,"status":"ok","segundos":time.monotonic()-t})
            return content
        except HTTPError as e:
            headers={str(k).lower():v for k,v in e.headers.items()}
            raw=e.read().decode(errors="replace")
            # Não persistir headers de autenticação nem chaves.
            safe={k:v for k,v in headers.items() if k in ("retry-after","x-ratelimit-reset","x-request-id")}
            self.log({**event,"status":"erro_http","http":e.code,"headers":safe,"segundos":time.monotonic()-t})
            raise RemoteError(e.code,safe,raw[:1000].replace(key,"[redigido]")) from None
        except BaseException as e:
            self.log({**event,"status":"erro","tipo":type(e).__name__,"segundos":time.monotonic()-t})
            raise

class RemoteStem(EnadeStemGenerator):
    def __init__(self,caller):
        super().__init__(caller,REMOTE_MODEL);self.case_id=None;self.anchor=None;caller.owner=self
    def __call__(self,*args,**kw):
        try:
            n,prov=super().__call__(*args,**kw)
            for field in ("enunciado","resposta_correta","explicacao","competencia","habilidade","objeto_conhecimento","contexto_distratores"):
                if not isinstance(getattr(n,field),str):raise ValueError("Campo não textual: "+field)
            if not isinstance(n.tem_imagem,bool) or (n.recurso_visual is not None and not isinstance(n.recurso_visual,str)):
                raise ValueError("Tipos de recurso visual inválidos")
            if n.contexto_distratores:raise ValueError("Núcleo remoto contém contexto RAG2 indevido")
        except (TypeError,AttributeError) as e:
            raise ValueError("Contrato de núcleo inválido: "+str(e)) from e
        return n,{**prov,"remote_provider":"openrouter","remote_metadata":self.caller.last_meta}

def make_remote_stem(root):return RemoteStem(RemoteCaller(root))

def release_ok(h):
    arts=h.get("artifacts",[]);v=h.get("latest_version") or {};q=v.get("question") or {}
    deterministic=next((a["payload"] for a in reversed(arts) if a["kind"]=="DETERMINISTIC_RED_FLAGS"),None)
    summary=next((a["payload"] for a in reversed(arts) if a["kind"]=="QUALITY_SUMMARY"),None)
    gate=(summary or {}).get("distractor_quality_gate") or {}
    return bool(q) and deterministic==[] and (summary or {}).get("warning_count")==0 and h.get("quality_trace",{}).get("final_warning_count")==0 and not flags_item(q) and v.get("provenance",{}).get("llm")==REMOTE_MODEL and gate.get("verified") is True and gate.get("parse_ok") is True

def digest(o):return hashlib.sha256(json.dumps(o,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
def hash_file(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def read(p):return json.loads(p.read_text())
def save(p,o):old.write(p,o)
def table(p,rows,fields=None):
    if not rows and not fields:return
    fields=fields or list(dict.fromkeys(k for row in rows for k in row))
    p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix(".tmp")
    with tmp.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fields,extrasaction="ignore");w.writeheader();w.writerows(rows)
    tmp.replace(p)
def specs():
    out={}
    for i in range(1,N+1):
        cid=f"Q{i:03}"
        r=read(SOURCE/"casos"/(cid+".json"))
        if r["case_id"]!=cid:raise ValueError("ID divergente: "+cid)
        s=dict(r["specification"])
        for k in ("solicitante_id","max_tentativas","max_tentativas_distratores"):s.pop(k,None)
        out[cid]=s
    return out

def adapter_paths():
    q=resolve_adapter_path(backend="qwen")
    s=Path(os.getenv("HAILA_SMOLLM3_ADAPTER_PATH","runtime/kaggle-smollm3/smollm3-haila-1.0-qlora/adapter")).expanduser().resolve()
    for model,p in ((QWEN,q),(SMOL,s)):
        if not p or not all((p/n).is_file() for n in ("adapter_config.json","adapter_model.safetensors")):
            raise ValueError(f"Adapter ausente/incompleto: {model} em {p}")
        if read(p/"adapter_config.json").get("base_model_name_or_path")!=model:
            raise ValueError("Adapter incompatível: "+str(p))
    return q,s

def memory_mode():
    mode=os.getenv("HAILA_PAREADA_MEMORIA","auto")
    if mode not in ("auto","serial","residentes"):raise ValueError("HAILA_PAREADA_MEMORIA: auto, serial ou residentes")
    if mode=="auto":
        info=Path("/proc/meminfo")
        total=int(re.search(r"MemTotal:\s+(\d+)",info.read_text()).group(1))*1024 if info.exists() else 0
        mode="residentes" if total>=26*1024**3 else "serial"
    return mode

def protocol(plan, q,s):
    root=Path("backend/haila")
    if REPAIR_VERSION!="haila-reparo-local-v2" or any("# HAILA_REPARO_LOCAL_V2" not in (root/f).read_text() for f in ("orchestrator.py","generator.py","hybrid.py")):raise ValueError("Instale o reparo local V2.")
    if VERSION!="haila-controles-regressao-20261227-v1" or "HAILA_CONTROLES_REGRESSAO_20261227" not in (root/"structural.py").read_text() or "HAILA_FEEDBACK_CORRETIVO_CONSOLIDADO" not in (root/"generator.py").read_text():
        raise ValueError("Instale controles de regressão e feedback consolidado.")
    if os.getenv("HAILA_STEM_MODEL",REMOTE_MODEL)!=REMOTE_MODEL:raise ValueError("Configure HAILA_STEM_MODEL="+REMOTE_MODEL)
    os.environ["HAILA_STEM_MODEL"]=REMOTE_MODEL
    defaults={"HAILA_SUSTAINABLE_PIPELINE":"1","HAILA_RAG_MODE":"hybrid","HAILA_USE_CURATED_MEMORY":"1","HAILA_USE_DETERMINISTIC_DISTRACTOR_RULES":"1","HAILA_DISTRACTOR_QUALITY_GATE":"1","HAILA_JEV_REPAIR_ENABLED":"1"}
    for name,val in defaults.items():
        if os.getenv(name,val)!=val:raise ValueError("Configuração incompatível: "+name)
        os.environ[name]=val
    if not os.getenv("OPENROUTER_API_KEY"):raise ValueError("OPENROUTER_API_KEY ausente")
    corpus=Path(os.getenv("HAILA_RAG_CORPUS","backend/fontes_rag.jsonl")).resolve()
    # Arquivos da implementação, adaptadores e parâmetros não secretos.
    paths=[p for p in root.rglob("*.py") if p.is_file()]
    paths += [Path(__file__),Path(__file__).with_name("campanha_consolidada_rf.py"),Path(old.__file__),corpus]
    for p in (q,s):paths += sorted(x for x in p.iterdir() if x.is_file())
    env={k:v for k,v in os.environ.items() if k.startswith("HAILA_") and not any(z in k for z in ("API_KEY","PASSWORD","SECRET","AUTH","CREDENTIAL","ACCESS_TOKEN"))}
    # Os parâmetros são hashes para não exportar valores ambientais potencialmente sensíveis.
    return {"protocolo":"pareada-rf-nemotron-super-vl","nucleo_remoto":{"modelo":REMOTE_MODEL,"url":REMOTE_URL,"parametros":REMOTE_PARAMS,"timeout_s":180},"planejadas":N,"bracos":list(ARMS),"specs_sha256":digest(plan),
      "controle_rf":VERSION,"politica_reparo":REPAIR_VERSION,"orcamento_local_grupo_estagnacao":LOCAL_BUDGET,"hashes":{str(p):hash_file(p) for p in sorted(set(paths))},
      "parametros_sha256":digest(env),"configuracao":defaults,"qwen":QWEN,"smollm3":SMOL,
      "auditor_fixo":QWEN,"modo_memoria":memory_mode(),"geracao_dtype":"float32 CPU ambos, PEFT ativo sem fusao","memoria_regras":True,
      "versoes":{k:importlib.metadata.version(k) for k in ("torch","transformers","peft")},
      "nota":"Mesmo orquestrador; 0 limites globais. Núcleo compartilhado por rodada. Se qualquer braço exigir novo núcleo, todos são refeitos e os históricos anteriores permanecem."}

# Mesmo prompt, amostragem, parser, filtro e feedback do gerador Qwen.
# Smol usa seu template nativo com modo thinking desabilitado.
class TemplateWithoutThinking:
    def __init__(self,tok):self.tok=tok
    def __getattr__(self,key):return getattr(self.tok,key)
    def __call__(self,*args,**kwargs):return self.tok(*args,**kwargs)
    def apply_chat_template(self,*args,**kwargs):
        kwargs["enable_thinking"]=False
        return self.tok.apply_chat_template(*args,**kwargs)

class TracedGenerator(QwenDistractorGenerator):
    def __init__(self,base,path,telemetry):
        super().__init__(base,path);self.telemetry=telemetry;self.phase=None;self.before=lambda _:None
    def _load(self):
        start_load=time.monotonic()
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        from peft import PeftModel
        if self.base_model==SMOL:
            info=Path("/proc/meminfo")
            if info.exists():
                avail=int(re.search(r"MemAvailable:\s+(\d+)",info.read_text()).group(1))*1024
                if avail<14*1024**3:raise RuntimeError("RAM livre insuficiente para SmolLM3 FP32. Pare outros processos/backend; não há fallback.")
        torch.set_num_threads(int(os.getenv("HAILA_SLM_THREADS","4")))
        tok=AutoTokenizer.from_pretrained(str(self.adapter_path),use_fast=True)
        tok.pad_token=tok.pad_token or tok.eos_token
        cfg=self.adapter_path/"haila_inferencia.json"
        rev=read(cfg).get("revisao") if cfg.exists() else None
        model=AutoModelForCausalLM.from_pretrained(self.base_model,dtype=torch.float32,low_cpu_mem_usage=True,revision=rev)
        # PEFT ativo sem fusão nos dois braços para mesma política de carregamento.
        self._model=PeftModel.from_pretrained(model,str(self.adapter_path),is_trainable=False).eval()
        self._model.config.use_cache=True
        self._tokenizer=TemplateWithoutThinking(tok) if self.base_model==SMOL else tok
        repo,rid=self.telemetry()
        rev=getattr(self._model.config,"_commit_hash",None)
        repo.save_artifact(rid,"PAIR_MODEL_LOAD",{"modelo":self.model,"segundos":time.monotonic()-start_load,"fase":self.phase,"revision":rev,"dtype":str(next(self._model.parameters()).dtype),"device":str(next(self._model.parameters()).device)},{})
        original=self._model.generate
        def traced(*args,**kwargs):
            repo,rid=self.telemetry()
            call_id=str(uuid.uuid4());t=time.monotonic()
            ids=kwargs.get("input_ids")
            inp=int(ids.shape[-1]) if ids is not None else None
            repo.save_artifact(rid,"PAIR_INFERENCE_STARTED",{"id":call_id,"fase":self.phase,"modelo":self.model,"input_tokens":inp},{})
            try:
                out=original(*args,**kwargs)
            except BaseException as e:
                repo.save_artifact(rid,"PAIR_INFERENCE_FINISHED",{"id":call_id,"fase":self.phase,"modelo":self.model,"status":"erro","tipo":type(e).__name__,"segundos":time.monotonic()-t},{})
                raise
            output=int(out.shape[-1])-inp if inp is not None else None
            raw=self._tokenizer.decode(out[0,inp:],skip_special_tokens=True) if inp is not None else None
            repo.save_artifact(rid,"PAIR_INFERENCE_FINISHED",{"id":call_id,"fase":self.phase,"modelo":self.model,"status":"ok","input_tokens":inp,"output_tokens":output,"segundos":time.monotonic()-t,"saida_bruta":raw},{})
            return out
        self._model.generate=traced
    def generate_candidates(self,*a,**kw):
        self.phase="geracao_slm";self.before(self)
        return super().generate_candidates(*a,**kw)
    def validate_candidates_quality(self,*a,**kw):
        self.phase="auditoria_qwen";self.before(self)
        return super().validate_candidates_quality(*a,**kw)

class HybridAudited(HybridDistractorGenerator):
    def __init__(self, slm, auditor):
        super().__init__(slm,use_memory=True,use_rules=True);self.auditor=auditor
    def validate_candidates_quality(self,nucleo,candidates):
        return self.auditor.validate_candidates_quality(nucleo,candidates)
    def generate_candidates(self,*a,**kw):
        candidates,p=super().generate_candidates(*a,**kw)
        idx=0;origins={}
        for f in p["fontes"]:
            count=f["adicionados"]
            source=f["fonte"]
            tp="regras" if source.startswith("deterministic") else ("memoria" if "memory" in source or "memoria" in source else "slm" if source==self.slm.model else "desconhecida")
            for d in candidates[idx:idx+count]:origins[_candidate_key(d.texto)]={"tipo":tp,"fonte":source}
            idx+=count
        if idx!=len(candidates):raise RuntimeError("Proveniência do lote incompatível")
        return candidates,{**p,"origens_candidatos":origins}

class RagWithoutSecond:
    def __init__(self,rag):self.rag=rag
    def __call__(self,spec):return self.rag(spec)

class SharedRag:
    def __init__(self,rag,reference2):self.rag=rag;self.reference2=reference2
    def __call__(self,spec):return self.rag(spec)
    def retrieve_distractor_context(self,spec,nucleo):return self.reference2

class LockedStem:
    model=REMOTE_MODEL
    def __call__(self,*a,**kw):raise RuntimeError("Tentativa de alterar núcleo compartilhado sem reiniciar o par")

def get_or_create(repo,orchestrator,name,spec):
    # Recuperação também se a execução cair entre INSERT e gravação do checkpoint JSON.
    with repo._connect() as db:
        rows=db.execute("SELECT id FROM requests WHERE solicitante_id=?",(name,)).fetchall()
    if len(rows)>1:raise RuntimeError("IDs duplicados: "+name)
    if rows:
        rid=rows[0]["id"]
        if repo.get_request(rid)["specification"]!=spec:raise RuntimeError("Especificação divergente")
        return rid
    return orchestrator.solicitar(name,spec,0,0)["id"]

def ensure_seed(repo,rid,kind,data,prov):
    a=repo.latest_artifact(rid,kind)
    if a is None:repo.save_artifact(rid,kind,data,prov)
    elif a["payload"]!=data:raise RuntimeError("Checkpoint compartilhado divergiu: "+kind)

def latest_core_repair(repo,rid):
    return next((a for a in reversed(repo.artifacts_by_kind(rid,"DETERMINISTIC_REPAIR")) if a["payload"]["target"]=="NUCLEO"),None)

def shared_step(repo,rid,kind,call):
    before=repo.latest_artifact(rid,kind);start=time.monotonic();status="ok"
    try:return call()
    except BaseException:
        status="erro";raise
    finally:
        after=repo.latest_artifact(rid,kind)
        repo.save_artifact(rid,"PAIR_SHARED_STEP",{"etapa":kind,"status":status,"novo_artefato":bool(after and (not before or before["id"]!=after["id"])),"segundos":time.monotonic()-start},{})

def paired_case(root,repo,orc,cid,spec,rag,stem,models,activate=lambda rid:None):
    p=root/"pares"/(cid+".json")
    d=read(p) if p.exists() else {"id":cid,"specification":spec,"rodadas":[]}
    if d["specification"]!=spec:raise RuntimeError("Especificação alterada")
    if d.get("final"):return d
    analyzer=deterministic_analyzer_from_env()
    # O anchor armazena todos os núcleos tentados e a recuperação primária.
    anchor=get_or_create(repo,orc,cid+"-nucleo-compartilhado",spec)
    d["anchor"]=anchor;save(p,d)
    if isinstance(stem,RemoteStem):stem.case_id=cid;stem.anchor=anchor
    while not d.get("final"):
        # Reparo compartilhado idempotente: o antigo par nunca é apagado.
        if d["rodadas"] and d["rodadas"][-1].get("reiniciar"):
            previous=d["rodadas"][-1]
            done=any(a.get("provenance",{}).get("pair_round")==previous["numero"] for a in repo.artifacts_by_kind(anchor,"DETERMINISTIC_REPAIR"))
            if not done:
                flags=previous["reiniciar"]["flags"]
                repo.save_artifact(anchor,"DETERMINISTIC_REPAIR",{"target":"NUCLEO","flags":flags,"retained_pool":[],"rejected_texts":[],"jev_hints":[]},{"pair_round":previous["numero"],"gate":"paired_restart"})
        if not d["rodadas"] or d["rodadas"][-1].get("reiniciar"):
            ref=shared_step(repo,anchor,"REFERENCE",lambda:orc._load_reference(anchor,repo.get_request(anchor),rag))
            while True:
                try:n,fs=shared_step(repo,anchor,"STEM_CHECKPOINT",lambda:orc._load_or_generate_stem(anchor,repo.get_request(anchor),ref,stem))
                except ValueError as ex:
                    fs=[RedFlag("formatacao_quebrada","NUCLEO","saida_llm",str(ex)[:500],"NUCLEO")]
                    repo.record_flags(anchor,[f.to_dict() for f in fs])
                if not fs:break
                orc._block_and_plan(anchor,fs)
            if n.contexto_distratores:raise RuntimeError("Núcleo contém contexto RAG2 antes da recuperação")
            ref2=shared_step(repo,anchor,"REFERENCE_DISTRACTORS",lambda:orc._load_distractor_reference(anchor,spec,rag,n))
            if ref2 is None:raise RuntimeError("RAG2 indisponível")
            d["rodadas"].append({"numero":len(d["rodadas"])+1,"nucleo":n.to_dict(),"nucleo_sha256":digest(n.to_dict()),"rag1":ref.to_dict(),"rag2":ref2.to_dict(),"bracos":{}})
            save(p,d)
        rd=d["rodadas"][-1]
        n=NucleoQuestao(**rd["nucleo"]);ref2=ReferenciaRAG(**rd["rag2"])
        for arm in ARMS:
            rid=get_or_create(repo,orc,f"{cid}-r{rd['numero']}-{arm}",spec)
            entry=rd["bracos"].setdefault(arm,{"id":rid,"tempo_s":0,"state":"REQUESTED"})
            if entry["id"]!=rid:raise RuntimeError("Solicitação divergente")
            save(p,d)
            ensure_seed(repo,rid,"REFERENCE",rd["rag1"],{"anchor":anchor})
            ensure_seed(repo,rid,"STEM_CHECKPOINT",rd["nucleo"],{"anchor":anchor,"quality_flags":[],"locked":True,"modelo":LockedStem.model})
            if arm!="qwen_sem_rag2":
                # Mesmo fingerprint do orquestrador: recuperação RAG2 é compartilhada.
                ensure_seed(repo,rid,"REFERENCE_DISTRACTORS",rd["rag2"],{"nucleus_sha256":rd["nucleo_sha256"],"anchor":anchor,"phase":"rag2"})
            # O orquestrador usa o checkpoint da referência e a mesma montagem.
            rr=RagWithoutSecond(rag) if arm=="qwen_sem_rag2" else SharedRag(rag,ref2)
            activate(rid)
            # Nunca chamar o gerador de núcleo de dentro de um braço.
            while True:
                if latest_core_repair(repo,rid):
                    repair=latest_core_repair(repo,rid)["payload"]
                    rd["reiniciar"]={"braco":arm,"flags":repair["flags"]};entry["state"]="RECOMECO_PAREADO";save(p,d);break
                if repo.get_request(rid)["state"]==COMPLETE:break
                t=time.monotonic()
                try:result=orc._executar_attempt(rid,rr,LockedStem(),models[arm],analyzer,None)
                finally:
                    entry["tempo_s"]+=time.monotonic()-t;entry["state"]=repo.get_request(rid)["state"];save(p,d)
                if result.get("retry"):continue
                if result.get("state")!=COMPLETE:raise RuntimeError(f"{cid}/{arm}: estado sem liberação: {result.get('state')}")
            if rd.get("reiniciar"):break
            h=repo.history(rid);v=h["latest_version"];q=v["question"]
            if not release_ok(h):raise RuntimeError(f"{cid}/{arm}: liberação divergente")
            if (q["enunciado"],q["alternativas"][q["correta"]],q["explicacao"])!=(n.enunciado,n.resposta_correta,n.explicacao):raise RuntimeError("Núcleo final não é o compartilhado")
            if v["provenance"].get("rag_id")!=rd["rag1"]["id"] or v["provenance"].get("rag2_id")!=(None if arm=="qwen_sem_rag2" else rd["rag2"]["id"]):raise RuntimeError("RAG divergente")
            entry.update(state=COMPLETE,version_id=v["id"]);save(p,d)
            print(cid,arm,COMPLETE,"rodada",rd["numero"],flush=True)
        if rd.get("reiniciar"):
            print(cid,"reinício de todos os braços:",rd["reiniciar"]["braco"],flush=True);continue
        if set(rd["bracos"])!=set(ARMS):raise RuntimeError("Par incompleto")
        d["final"]=rd["numero"];save(p,d)
    return d

def reports(root,repo,plan):
    rows=[];rf=[];repairs=[];calls=[];sources=[];qrows=[];anchors=[];shared=[]
    for cid,spec in plan.items():
        p=root/"pares"/(cid+".json")
        if not p.exists():continue
        d=read(p)
        if not d.get("anchor"):continue
        entries=[("nucleo",0,d["anchor"],False,sum(a["payload"]["segundos"] for a in repo.artifacts_by_kind(d["anchor"],"PAIR_SHARED_STEP")))]
        for rd in d["rodadas"]:
            for arm,e in rd["bracos"].items():entries.append((arm,rd["numero"],e["id"],d.get("final")==rd["numero"],e["tempo_s"]))
        for arm,rnd,rid,final,seconds in entries:
            h=repo.history(rid);arts=h["artifacts"];v=h["latest_version"] or {};state=h["request"]["state"]
            flags=h["red_flags"];m=h["quality_trace"].get("metrics",{})
            for f in flags:rf.append({"id":cid,"braco":arm,"rodada":rnd,"final":final,"natureza":natureza(f),**f})
            for a in arts:
                if a["kind"]=="PAIR_SHARED_STEP":shared.append({"id":cid,**a["payload"]})
                if a["kind"]=="DETERMINISTIC_REPAIR":
                    repairs.append({"id":cid,"braco":arm,"rodada":rnd,"final":final,"alvo":a["payload"]["target"],"gate":a["provenance"].get("gate"),"flags":json.dumps(a["payload"]["flags"],ensure_ascii=False)})
            starts={a["payload"]["id"]:a["payload"] for a in arts if a["kind"]=="PAIR_INFERENCE_STARTED"}
            finishes={a["payload"]["id"]:a["payload"] for a in arts if a["kind"]=="PAIR_INFERENCE_FINISHED"}
            for key,x in starts.items():calls.append({"id":cid,"braco":arm,"rodada":rnd,"final":final,"call_id":key,**{k:w for k,w in x.items() if k!="id"},**{k:w for k,w in finishes.get(key,{"status":"incompleta"}).items() if k not in ("id","saida_bruta")}})
            origin={}
            src_count=collections.Counter()
            for a in arts:
                if a["kind"] in ("DISTRACTOR_CANDIDATE_ACCEPTED","DISTRACTOR_CANDIDATE_RESERVE"):
                    key=_candidate_key(a["payload"]["texto"]);info=a["provenance"].get("source",{}).get("origens_candidatos",{}).get(key,{"tipo":"desconhecida","fonte":None})
                    origin[key]=info;src_count[info["tipo"]]+=1
            q=v.get("question",{})
            final_source=collections.Counter()
            if final and state==COMPLETE:
                for i,alt in enumerate(q["alternativas"]):
                    if i==q["correta"]:continue
                    info=origin.get(_candidate_key(alt),{"tipo":"desconhecida","fonte":None})
                    final_source[info["tipo"]]+=1;sources.append({"id":cid,"braco":arm,"rodada":rnd,"indice":i,"alternativa":alt,**info})
                dest=root/arm/"casos"/(cid+".json")
                save(dest,{"case_id":cid,"specification":spec,"request_ids":[rid],"status":state,"history":h,"generation_seconds":seconds})
                qrows.append({"id":cid,"braco":arm,"rodada":rnd,"versao":v["id"],"enunciado":q["enunciado"],"alternativas":json.dumps(q["alternativas"],ensure_ascii=False),"gabarito":q["correta"]})
            row={"id":cid,"braco":arm,"rodada":rnd,"final":final,"estado":state,"rf_historicas":len(flags),"rf_deterministicas":sum(natureza(f)=="deterministica" for f in flags),"rf_finais":h["quality_trace"].get("final_warning_count") if state==COMPLETE else None,"tentativas_nucleo":h["request"]["stem_attempts"],"tentativas_distratores":h["request"]["distractor_attempts"],"reparos":sum(a["kind"]=="DETERMINISTIC_REPAIR" for a in arts),"rejeicoes_semanticas":sum(a["kind"]=="DISTRACTOR_CANDIDATE_REJECTED_QUALITY" for a in arts),"inferencias_geracao":sum(x["fase"]=="geracao_slm" for x in starts.values()),"inferencias_auditoria":sum(x["fase"]=="auditoria_qwen" for x in starts.values()),"inferencias_incompletas":len(starts.keys()-finishes.keys()),"llm_tokens_entrada_observados":sum((a["provenance"].get("token_usage_remote") or {}).get("prompt_tokens",0) or 0 for a in arts if a["kind"]=="STEM"),"llm_tokens_saida_observados":sum((a["provenance"].get("token_usage_remote") or {}).get("completion_tokens",0) or 0 for a in arts if a["kind"]=="STEM"),"cargas_modelo":sum(a["kind"]=="PAIR_MODEL_LOAD" for a in arts),"tempo_carga_s":sum(a["payload"]["segundos"] for a in arts if a["kind"]=="PAIR_MODEL_LOAD"),"tempo_s":seconds}
            for tp in ("memoria","regras","slm","desconhecida"):
                row["aceitos_"+tp]=src_count[tp];row["finais_"+tp]=final_source[tp]
            rows.append(row)
            if arm=="nucleo":anchors.append(row)
    freq=collections.Counter((x["braco"],x["code"],x["natureza"]) for x in rf)
    table(root/"frequencia_rf.csv",[{"braco":arm,"codigo":code,"natureza":nature,"ocorrencias":n,"questoes_afetadas":len({x["id"] for x in rf if (x["braco"],x["code"],x["natureza"])==(arm,code,nature)})} for (arm,code,nature),n in sorted(freq.items())],["braco","codigo","natureza","ocorrencias","questoes_afetadas"])
    table(root/"etapas_compartilhadas.csv",shared);table(root/"rastreio.csv",rows);table(root/"red_flags.csv",rf);table(root/"reparos.csv",repairs);table(root/"inferencias.csv",calls);table(root/"origem_distratores_finais.csv",sources);table(root/"questoes_finais.csv",qrows)
    summary={"modelo_nucleo":REMOTE_MODEL,"planejadas_pares":N,"pares_concluidos":len(qrows)//len(ARMS),"questoes_finais":len(qrows),"tentativas_nucleo_compartilhado":sum(x["tentativas_nucleo"] for x in anchors),"bracos":{}}
    for arm in ARMS:
        vals=[x for x in rows if x["braco"]==arm];finals=[x for x in vals if x["final"]]
        summary["bracos"][arm]={"liberadas":len(finals),"rf_finais":sum(x["rf_finais"] or 0 for x in finals),"rf_historicas_todas_rodadas":sum(x["rf_historicas"] for x in vals),"reparos_todas_rodadas":sum(x["reparos"] for x in vals),"inferencias_geracao_todas_rodadas":sum(x["inferencias_geracao"] for x in vals),"inferencias_auditoria_todas_rodadas":sum(x["inferencias_auditoria"] for x in vals),"pares_com_inferencia_slm_final":sum(x["inferencias_geracao"]>0 for x in finals),"origem_finais":{tp:sum(x["finais_"+tp] for x in finals) for tp in ("memoria","regras","slm","desconhecida")}}
    for arm in ARMS:
        if (root/arm/"casos").exists():old.metrics(root/arm,N)
    remote_log=root/"llm_chamadas.jsonl"
    if remote_log.exists():
        events=[json.loads(line) for line in remote_log.read_text().splitlines() if line.strip()]
        started={x["call_id"]:x for x in events if x["status"]=="iniciada"}
        ended={x["call_id"]:x for x in events if x["status"]!="iniciada"}
        usage=[x.get("usage",{}) for x in ended.values() if x.get("usage")]
        summary["llm_remota"]={"chamadas_iniciadas":len(started),"chamadas_incompletas":len(started.keys()-ended.keys()),"status":dict(collections.Counter(x["status"] for x in ended.values())),"tokens_entrada_observados":sum(x.get("prompt_tokens",0) or 0 for x in usage),"tokens_saida_observados":sum(x.get("completion_tokens",0) or 0 for x in usage),"custo_reportado":sum(x.get("cost",0) or 0 for x in usage),"n_custo_reportado":sum(x.get("cost") is not None for x in usage)}
    save(root/"resumo_pareado.json",summary);print(json.dumps(summary,indent=2,ensure_ascii=False),flush=True)
    return summary

def run():
    p=argparse.ArgumentParser();p.add_argument("--casos",type=int,choices=range(1,N+1),default=N)
    p.add_argument("--fase",choices=("verificar","gerar","metricas","juri"),default="gerar")
    p.add_argument("--aguardar-cota",action="store_true");a=p.parse_args()
    root=BASE;root.mkdir(parents=True,exist_ok=True);plan=specs()
    with (root/".lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        repo=HailaRepository(root/"experimento.sqlite3")
        if a.fase=="metricas":reports(root,repo,plan);return
        q,s=adapter_paths();pr=protocol(plan,q,s)
        manifest=root/"protocolo.json"
        if manifest.exists() and read(manifest)!=pr:raise RuntimeError("Protocolo divergiu. Restaure configuração; não misture dados.")
        if a.fase=="verificar":print("Compatibilidade, adaptadores, corpus e protocolo: OK. Nenhum modelo carregado.");return
        if not manifest.exists():save(manifest,pr);save(root/"especificacoes.json",plan)
        orc=HailaOrchestrator(repo)
        if a.fase=="juri":
            from haila import jury_integration
            jury_integration.JURY_DATA_DIR=root/"jury"
            run_optional_jury=jury_integration.run_optional_jury
            try:
                for cid in list(plan)[:a.casos]:
                    d=read(root/"pares"/(cid+".json"))
                    if not d.get("final"):raise RuntimeError(cid+": par não concluído")
                    for arm in ARMS:
                        rid=d["rodadas"][-1]["bracos"][arm]["id"]
                        run_optional_jury(repo,rid,False);print(cid,arm,"júri registrado",flush=True)
            finally:reports(root,repo,plan)
            return
        active={"rid":None}
        def telemetry():return repo,active["rid"]
        qgen=TracedGenerator(QWEN,q,telemetry);sgen=TracedGenerator(SMOL,s,telemetry)
        if memory_mode()=="serial":
            def unload_other(current):
                other=sgen if current is qgen else qgen
                if other._model is not None:
                    other._model=None;other._tokenizer=None;gc.collect()
            qgen.before=sgen.before=unload_other
        print("Modo de memória:",memory_mode(),flush=True)
        qhy=BestOfNDistractorGenerator(HybridAudited(qgen,qgen),DeterministicPoolSelector())
        shy=BestOfNDistractorGenerator(HybridAudited(sgen,qgen),DeterministicPoolSelector())
        models={"qwen_rag2":qhy,"smollm3_rag2":shy,"qwen_sem_rag2":qhy}
        rag=rag_from_env(default_mode="hybrid");stem=make_remote_stem(root)
        try:
            for cid,spec in list(plan.items())[:a.casos]:
                while True:
                    try:
                        paired_case(root,repo,orc,cid,spec,rag,stem,models,lambda rid:active.update(rid=rid));break
                    except Exception as e:
                        if getattr(e,"status_code",None)!=429 and type(e).__name__!="RateLimitError":raise
                        response=getattr(e,"response",None);headers=getattr(response,"headers",{}) or {}
                        delay=headers.get("retry-after")
                        print("Cota da OpenRouter/NVIDIA atingida; checkpoints preservados. Retry-After:",delay,flush=True)
                        with (root/"provider_errors.jsonl").open("a") as f:f.write(json.dumps({"id":cid,"status":429,"retry_after":delay})+"\n")
                        if not a.aguardar_cota:raise SystemExit(1)
                        wait=retry_wait(headers)
                        print(f"Aguardando {wait:.0f}s antes de retomar.",flush=True);time.sleep(wait)
        finally:reports(root,repo,plan)
if __name__=="__main__":run()
