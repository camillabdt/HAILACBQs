"""API do backend HAILA para geração e revisão de questões."""
from __future__ import annotations
import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, SecretStr
from .generator import slm_generator_from_env, stem_generator_from_env
from .iwf import evaluate_iwf
from .ablation import AblationCondition,run_condition
from .generator import BestOfNDistractorGenerator,DeterministicPoolSelector,QwenDistractorGenerator
from .domain import Estado
from .rag import rag_from_env
from .orchestrator import HailaOrchestrator
from .redflags import deterministic_analyzer_from_env
from .repository import HailaRepository
from .slm_config import resolve_adapter_path, runtime_status, slm_base_model, slm_backend
from .jev import jev_evaluator_from_env, jev_runtime_status
from .jev_repair import runtime_status as jev_repair_status
from .jury_integration import jury_runtime_status, run_optional_jury
from .human_jury import HumanJurySubmission, human_rubric, submit_human_jury

app=FastAPI(title="HAILA Backend",version="1.0.0")
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_DB = _PROJECT_ROOT / "runtime" / "haila.sqlite3"
_db_raw = Path(os.getenv("HAILA_DB", str(_DEFAULT_DB))).expanduser()
_DB_PATH = _db_raw if _db_raw.is_absolute() else _PROJECT_ROOT / _db_raw
repo=HailaRepository(str(_DB_PATH.resolve())); haila=HailaOrchestrator(repo)
API_BUILD="20261224-directed-repair-v2"

_OBJETIVO_GENERICO = {
    "analisar", "analise", "compreender", "entender", "saber", "responder",
    "conteudo", "assunto", "tema", "questao", "detalhadamente", "completa",
    "completo", "o", "a", "de", "do", "da", "e", "um", "uma",
}


def objetivo_generico(texto: str) -> bool:
    base = unicodedata.normalize("NFKD", texto.casefold())
    base = "".join(c for c in base if not unicodedata.combining(c))
    palavras = re.findall(r"[a-z]+", base)
    return not palavras or all(palavra in _OBJETIVO_GENERICO for palavra in palavras)

MODELOS_GROQ = {
    "openai/gpt-oss-120b": "Recomendado · maior modelo de produção",
    "qwen/qwen3.8-27b": "Alternativa experimental · raciocínio e JSON estrito",
    "openai/gpt-oss-20b": "Mais rápido e econômico",
}

class Solicitacao(BaseModel):
    solicitante_id:str; curso:str="Computação"; exame:Literal["ENADE"]="ENADE"
    componente:Literal["FORMACAO_GERAL","ESPECIFICO"]="ESPECIFICO"
    objetivo_pedagogico:str; dificuldade:int=Field(default=3,ge=1,le=5)
    competencia:str|None=None; habilidade:str|None=None; objeto_conhecimento:str|None=None
    restricoes:list[str]=Field(default_factory=list)
    max_tentativas:int=Field(default=0,ge=0,le=20)
    max_tentativas_distratores:int=Field(default=0,ge=0,le=20)

class ConfiguracaoGroq(BaseModel):
    api_key:SecretStr
    modelo:Literal["openai/gpt-oss-120b","qwen/qwen3.8-27b","openai/gpt-oss-20b"]="openai/gpt-oss-120b"

class AvaliacaoHumana(BaseModel):
    reviewer_role:Literal["PROFESSOR_RESPONSAVEL","PROFESSOR_CONVIDADO"]
    reviewer_name:str=Field(min_length=2,max_length=160)
    decision:Literal["APROVAR","REJEITAR"]
    audit_percentage:Literal[0,50,100]
    comments:str=Field(default="",max_length=5000)
    red_flags:list[str]=Field(default_factory=list)

class AvaliacaoAutomatica(BaseModel):
    question:dict[str,Any]
    reference:str=""

class AvaliacaoJev(BaseModel):
    question:dict[str,Any]
    specification:dict[str,Any]=Field(default_factory=dict)
    reference:dict[str,Any]=Field(default_factory=dict)

class AvaliacaoJuriOpcional(BaseModel):
    force:bool=False

class ExecucaoAblacao(BaseModel):
    condition:Literal["C1_LLM","C2_RAG_LLM","C3_RAG_LLM_SLM"]
    specification:dict[str,Any]
    seed:str="ablation"

_ABLATION_SLM=None

def ablation_slm():
    global _ABLATION_SLM
    if _ABLATION_SLM is None:
        backend = slm_backend()
        if backend != "qwen":
            raise RuntimeError("A ablação C3 atual requer backend Qwen.")
        base = slm_base_model(backend)
        adapter = resolve_adapter_path(backend=backend)
        _ABLATION_SLM=BestOfNDistractorGenerator(
            QwenDistractorGenerator(base, adapter),
            DeterministicPoolSelector(),
        )
    return _ABLATION_SLM

def executar(acao):
    try:return acao()
    except KeyError as exc:raise HTTPException(404,str(exc)) from exc
    except (ValueError,RuntimeError) as exc:raise HTTPException(409,str(exc)) from exc

@app.get("/health")
def health():
    slm = runtime_status()
    jev = jev_runtime_status()
    return {
        "status":"ok",
        "service":"HAILA",
        "build":API_BUILD,
        "llm_configured":bool(os.getenv("GROQ_API_KEY")),
        "slm_backend":slm["backend"],
        "slm_configured":slm["configured"],
        "slm_base_model":slm["base_model"],
        "slm_adapter_path":slm["adapter_path"],
        "slm_adapter_loaded":slm["adapter_loaded"],
        "slm_mode":slm["mode"],
        "distractor_memory":os.getenv("HAILA_USE_CURATED_MEMORY","1") == "1",
        "distractor_rules":os.getenv("HAILA_USE_DETERMINISTIC_DISTRACTOR_RULES","1") == "1",
        "rag_corpus":os.getenv("HAILA_RAG_CORPUS",str(Path(__file__).resolve().parents[1]/"fontes_rag.jsonl")),
        "red_flags":"deterministic-v3.2-directed-repair",
        "deterministic_release_policy":"blocking_before_release_v3",
        "deterministic_retry_policy":"until_clear_if_request_limits_zero",
        "deterministic_repair_routing":"field-aware-local-first-v2",
        "jev_enabled":False,  # Studio does not call the historical final Jev
        "jev_repair":jev_repair_status(),
        "rag_mode":os.getenv("HAILA_RAG_MODE", "hybrid"),
        "rag2_enabled":os.getenv("HAILA_SUSTAINABLE_PIPELINE", "1") == "1",
        "jev_configured":jev["configured"],
        "jev_mode":jev["mode"],
        "jev_model":jev["model"],
        "jev_fail_policy":jev["fail_policy"],
        "jury_enabled":jury_runtime_status()["enabled"],
        "jury_configured":jury_runtime_status()["configured"],
        "jury_mode":jury_runtime_status()["mode"],
        "jury_profile_id":jury_runtime_status()["profile_id"],
        "database":"configured",
        "generation_pipeline":(
            "sustainable-quality-v4-directed-repair"
            if os.getenv("HAILA_SUSTAINABLE_PIPELINE", "1") == "1"
            else "legacy-retry-v1"
        ),
        "checkpoint_resume":os.getenv("HAILA_SUSTAINABLE_PIPELINE", "1") == "1",
        "incremental_distractor_pool":os.getenv("HAILA_SUSTAINABLE_PIPELINE", "1") == "1",
        "local_semantic_distractor_gate":os.getenv("HAILA_DISTRACTOR_QUALITY_GATE", os.getenv("HAILA_LOCAL_SEMANTIC_GATE", "1")) == "1",
        "distractor_quality_gate":os.getenv("HAILA_DISTRACTOR_QUALITY_GATE", os.getenv("HAILA_LOCAL_SEMANTIC_GATE", "1")) == "1",
        "distractor_quality_criteria":["terminologia_padronizada","mesmo_dominio","plausibilidade","incorrecao_contextual","unicidade_do_gabarito"],
        "candidate_reserve_bank":True,
        "quality_gate_policy":"block_on_local_rejection_or_inconclusive_then_retry",
        "manual_regeneration":True,
        "quality_trace_ui":True,
    }

@app.get("/settings/groq")
def consultar_groq():
    return {
        "configured": bool(os.getenv("GROQ_API_KEY")),
        "modelo": os.getenv("HAILA_STEM_MODEL", "openai/gpt-oss-120b"),
        "recomendado": "openai/gpt-oss-120b",
        "modelos": [{"id": chave, "descricao": descricao} for chave,descricao in MODELOS_GROQ.items()],
        "persistencia": "memoria_da_sessao",
    }

@app.post("/settings/groq")
def configurar_groq(payload:ConfiguracaoGroq):
    chave=payload.api_key.get_secret_value().strip()
    if len(chave)<20:
        raise HTTPException(422,"Chave Groq inválida ou incompleta.")
    try:
        from openai import OpenAI
        modelos={m.id for m in OpenAI(api_key=chave,base_url="https://api.groq.com/openai/v1",timeout=20,max_retries=0).models.list().data}
    except Exception as exc:
        raise HTTPException(400,"A Groq recusou a chave ou não respondeu. Confira a chave e tente novamente.") from exc
    if payload.modelo not in modelos:
        raise HTTPException(409,f"O modelo {payload.modelo} não está disponível nesta conta Groq.")
    os.environ["GROQ_API_KEY"]=chave
    os.environ["HAILA_STEM_MODEL"]=payload.modelo
    return {"configured":True,"modelo":payload.modelo,"persistencia":"memoria_da_sessao"}

@app.post("/requests",status_code=201)
def criar_solicitacao(payload:Solicitacao):
    if objetivo_generico(payload.objetivo_pedagogico):
        raise HTTPException(422,
            "Descreva a habilidade e o conceito a avaliar. Exemplo: diferenciar leitura suja de leitura não repetível.")
    data=payload.model_dump(); ma=data.pop("max_tentativas"); md=data.pop("max_tentativas_distratores")
    return executar(lambda:haila.solicitar(payload.solicitante_id,data,ma,md))

@app.post("/requests/{request_id}/regenerate",status_code=201)
def regenerar(request_id:str):
    return executar(lambda:haila.regenerar(request_id))

@lru_cache(maxsize=1)
def _cached_studio_rag(config, corpus_version):
    return rag_from_env(default_mode="hybrid")


def _studio_rag():
    corpus = Path(os.getenv("HAILA_RAG_CORPUS", str(_PROJECT_ROOT / "backend/fontes_rag.jsonl"))).expanduser()
    if not corpus.is_absolute():
        corpus = _PROJECT_ROOT / corpus
    config = tuple(sorted((k,v) for k,v in os.environ.items() if k.startswith("HAILA_RAG_")))
    return _cached_studio_rag(config, (str(corpus.resolve()), corpus.stat().st_mtime_ns))


@app.post("/requests/{request_id}/generate")
def gerar(request_id:str):
    try:
        return executar(lambda:haila.executar(
            request_id,
            _studio_rag(),
            stem_generator_from_env(),
            slm_generator_from_env(),
            deterministic_analyzer_from_env(),
            None,  # final evaluation belongs to the optional jury, not Jev
        ))
    except HTTPException:
        raise
    except Exception as exc:
        rate_limited = getattr(exc,"status_code",None)==429 or exc.__class__.__name__=="RateLimitError"
        timed_out = exc.__class__.__name__ in {"APITimeoutError", "APIConnectionError"}
        if rate_limited or timed_out:
            status = 429 if rate_limited else 504
            code = "groq_rate_limit" if rate_limited else "groq_timeout"
            message = (
                "Limite da Groq atingido. Aguarde a renovação da cota ou escolha outro modelo."
                if rate_limited else
                "A Groq não respondeu dentro do limite de tempo. Tente novamente mais tarde."
            )

            # Observabilidade apenas: preserva mensagem e headers do provedor.
            response = getattr(exc, "response", None)
            headers = getattr(response, "headers", None) or {}
            wanted_headers = (
                "retry-after",
                "x-ratelimit-limit-requests",
                "x-ratelimit-remaining-requests",
                "x-ratelimit-reset-requests",
                "x-ratelimit-limit-tokens",
                "x-ratelimit-remaining-tokens",
                "x-ratelimit-reset-tokens",
                "x-request-id",
            )
            provider_headers = {
                key: headers.get(key)
                for key in wanted_headers
                if headers.get(key) is not None
            }
            provider_details = {
                "error_type": exc.__class__.__name__,
                "provider_message": str(exc)[:4000],
                "provider_body": repr(getattr(exc, "body", None))[:4000],
                "headers": provider_headers,
            }

            if rate_limited:
                print(
                    "[GROQ_RATE_LIMIT_DIAGNOSTIC]",
                    {"request_id": request_id, **provider_details},
                    flush=True,
                )

            repo.save_artifact(request_id,"provider_error",{
                "code":code,
                "status":status,
                "message":message,
                "provider_details":provider_details,
            },{"provider":"groq"})
            # Erros transitórios do provedor NÃO encerram a solicitação.
            # O RAG, o núcleo já aceito e o banco incremental de distratores
            # permanecem no SQLite; um novo POST /generate retoma do checkpoint.
            repo.save_artifact(
                request_id,
                "PROVIDER_RETRYABLE",
                {
                    "code": code,
                    "status": status,
                    "message": message,
                    "resume_supported": True,
                },
                {"provider": "groq", "terminal": False},
            )
            raise HTTPException(status,message) from exc
        raise

@app.get("/requests/{request_id}")
def consultar(request_id:str):return executar(lambda:repo.history(request_id))

@app.post("/requests/{request_id}/reviews",status_code=201)
def registrar_avaliacao(request_id:str,payload:AvaliacaoHumana):
    def salvar():
        if repo.get_request(request_id)["state"] != Estado.GENERATION_COMPLETED.value:
            raise ValueError("Parecer disponível somente para geração concluída.")
        version=repo.latest_version(request_id)
        return repo.add_review(
            request_id,version["id"],payload.reviewer_role,payload.reviewer_name,"HUMANO",
            payload.decision,payload.audit_percentage,payload.comments,payload.red_flags,
        )
    return executar(salvar)

@app.post("/evaluations/iwf")
def avaliar_iwf(payload:AvaliacaoAutomatica):
    generator=stem_generator_from_env()
    return executar(lambda:evaluate_iwf(payload.question,generator.caller,payload.reference))

@app.get("/settings/jev")
def consultar_jev():
    return jev_runtime_status()

@app.post("/evaluations/jev")
def avaliar_jev(payload:AvaliacaoJev):
    evaluator=jev_evaluator_from_env()
    if evaluator is None:
        raise HTTPException(
            409,
            "Jev desativado. Defina HAILA_JEV_ENABLED=1.",
        )
    result, provenance=evaluator(
        payload.question,
        payload.specification,
        payload.reference,
    )
    return {"result":result,"provenance":provenance}

@app.get("/settings/jury")
def consultar_juri():
    return {**jury_runtime_status(), "human_jury_available": True,
            "human_jury_mode": "independent_on_demand", "human_rubric": human_rubric()}

@app.post("/requests/{request_id}/human-jury-evaluation",status_code=201)
def avaliar_juri_humano(request_id:str,payload:HumanJurySubmission):
    return executar(lambda:submit_human_jury(repo,request_id,payload))

@app.post("/requests/{request_id}/jury-evaluation",status_code=201)
def avaliar_juri_opcional(request_id:str,payload:AvaliacaoJuriOpcional):
    try:
        return run_optional_jury(repo,request_id,force=payload.force)
    except KeyError as exc:
        raise HTTPException(404,str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409,str(exc)) from exc
    except RuntimeError as exc:
        message=str(exc)
        status=429 if "Limite temporário" in message else 409
        raise HTTPException(status,message) from exc

@app.post("/evaluations/ablation/run")
def executar_ablacao(payload:ExecucaoAblacao):
    stem=stem_generator_from_env(); condition=AblationCondition(payload.condition)
    try:
        return executar(lambda:run_condition(
            condition,payload.specification,llm_call=stem.caller,model=stem.model,
            rag=rag_from_env() if condition is not AblationCondition.C1_LLM else None,
            stem_generator=stem if condition is AblationCondition.C3_RAG_LLM_SLM else None,
            distractor_generator=ablation_slm() if condition is AblationCondition.C3_RAG_LLM_SLM else None,
            seed=payload.seed,
        ))
    except HTTPException:
        raise
    except Exception as exc:
        status=getattr(exc,"status_code",None); name=exc.__class__.__name__
        if status==429 or name=="RateLimitError":
            raise HTTPException(429,"Limite temporário da Groq; aguarde antes de tentar novamente.") from exc
        if name in {"APITimeoutError","APIConnectionError"}:
            raise HTTPException(504,f"Falha temporária de comunicação com a Groq: {name}.") from exc
        raise HTTPException(500,f"{name}: {exc}") from exc



