"""Optional, reproducible lexical+dense retrieval; legacy RAG remains default."""
from __future__ import annotations

import hashlib
import math
import os
import time
from collections import defaultdict
from pathlib import Path

from .contracts import ReferenciaRAG
from .rag import CorpusJsonlRAG, _ascii, _infer_area, _terms

EMBEDDING = "intfloat/multilingual-e5-small"
RERANKER = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
VERSION = "haila-rag-hybrid-rrf-v1"


def contextual_text(record):
    # Extractive context: existing metadata only, no generated facts.
    fields = ("area", "subarea", "objeto_conhecimento", "habilidade", "referencia")
    prefix = " | ".join(str(record[k]) for k in fields if record.get(k))
    return prefix + "\n" + record["texto"]


def queries(spec, stem=None):
    base = " ".join(str(spec.get(k) or "") for k in
                    ("objeto_conhecimento", "objetivo_pedagogico", "competencia", "habilidade")).strip()
    if not base:
        raise ValueError("Consulta sem objetivo ou tema.")
    if stem is None:
        return [base]
    key = stem.get("resposta_correta", "")
    explanation = stem.get("explicacao", "")
    topic = spec.get("objeto_conhecimento") or base
    # Distinct queries, anchored to the objective, not a hard-coded technical vocabulary.
    return list(dict.fromkeys([base, f"{topic}: {key} {explanation}"[:1600],
                              f"{topic}: conceitos relacionados, distinções e condições de aplicação. {key}"]))


class E5Encoder:
    """Native Transformers inference; no extra sentence-transformers installation."""
    def __init__(self, name, revision, device):
        from transformers import AutoModel, AutoTokenizer
        self.tokenizer=AutoTokenizer.from_pretrained(name,revision=revision,trust_remote_code=False)
        self.model=AutoModel.from_pretrained(name,revision=revision,trust_remote_code=False).to(device).eval()
        self.device=device
        self.revision=getattr(self.model.config,"_commit_hash",None) or revision
    def encode(self,texts,**kwargs):
        import numpy as np
        import torch
        result=[]
        with torch.inference_mode():
            for start in range(0,len(texts),16):
                batch=self.tokenizer(texts[start:start+16],max_length=512,padding=True,truncation=True,return_tensors="pt").to(self.device)
                hidden=self.model(**batch).last_hidden_state
                mask=batch["attention_mask"].unsqueeze(-1).to(hidden.dtype)
                pooled=(hidden*mask).sum(dim=1)/mask.sum(dim=1).clamp(min=1)
                result.append(torch.nn.functional.normalize(pooled,p=2,dim=1).float().cpu().numpy())
        return np.concatenate(result,axis=0)

class MultilingualCrossEncoder:
    def __init__(self,name,revision,device):
        from transformers import AutoModelForSequenceClassification,AutoTokenizer
        self.tokenizer=AutoTokenizer.from_pretrained(name,revision=revision,trust_remote_code=False)
        self.model=AutoModelForSequenceClassification.from_pretrained(name,revision=revision,trust_remote_code=False).to(device).eval()
        self.device=device
        self.revision=getattr(self.model.config,"_commit_hash",None) or revision
    def predict(self,pairs,**kwargs):
        import numpy as np
        import torch
        result=[]
        with torch.inference_mode():
            for start in range(0,len(pairs),8):
                block=pairs[start:start+8]
                batch=self.tokenizer([x[0] for x in block],[x[1] for x in block],max_length=512,padding=True,truncation=True,return_tensors="pt").to(self.device)
                logits=self.model(**batch).logits
                if logits.ndim!=2 or logits.shape[1]!=1:
                    raise ValueError("Reranker deve retornar um logit por par")
                result.append(logits[:,0].float().cpu().numpy())
        return np.concatenate(result)

class SemanticRAG(CorpusJsonlRAG):
    def __init__(self, caminho, *, mode="rerank", encoder=None, reranker=None,
                 dense_min=None, candidate_k=12):
        super().__init__(caminho)
        if mode not in ("hybrid", "rerank"):
            raise ValueError("mode deve ser hybrid ou rerank")
        self.mode = mode
        self.dense_min = float(os.getenv("HAILA_RAG_DENSE_MIN", ".78")) if dense_min is None else dense_min
        if not -1 <= self.dense_min <= 1 or candidate_k < self.top_k:
            raise ValueError("Configuração inválida de recuperação")
        self.candidate_k = candidate_k
        self.corpus_sha256 = hashlib.sha256(Path(caminho).read_bytes()).hexdigest()
        self.embedding_id = os.getenv("HAILA_RAG_EMBED_MODEL", EMBEDDING)
        self.reranker_id = os.getenv("HAILA_RAG_RERANK_MODEL", RERANKER)
        self.embedding_revision = os.getenv("HAILA_RAG_EMBED_REVISION") or None
        self.reranker_revision = os.getenv("HAILA_RAG_RERANK_REVISION") or None
        self.device = os.getenv("HAILA_RAG_DEVICE", "cpu")
        self.injected = encoder is not None or reranker is not None
        if encoder is None:
            encoder = E5Encoder(self.embedding_id,self.embedding_revision,self.device)
        if mode == "rerank" and reranker is None:
            reranker = MultilingualCrossEncoder(self.reranker_id,self.reranker_revision,self.device)
        self.encoder = encoder
        self.reranker = reranker
        self.embedding_revision = getattr(encoder,"revision",None) or self.embedding_revision
        self.reranker_revision = getattr(reranker,"revision",None) or self.reranker_revision
        self.texts = [contextual_text(r) for r in self.registros]
        start = time.perf_counter()
        self.vectors = self._encode(["passage: " + t for t in self.texts])
        self.index_seconds = round(time.perf_counter()-start, 6)

    def _encode(self, texts):
        import numpy as np
        a = np.asarray(self.encoder.encode(texts, normalize_embeddings=True,
                       convert_to_numpy=True, show_progress_bar=False), dtype="float32")
        if a.ndim != 2 or a.shape[0] != len(texts) or not np.isfinite(a).all():
            raise ValueError("Embeddings inválidos")
        norms = np.linalg.norm(a, axis=1, keepdims=True)
        if (norms <= 0).any():
            raise ValueError("Embedding com norma zero")
        return a/norms

    def _eligible(self, spec, area, r):
        if any(spec.get(k) and r.get(k) and _ascii(spec[k]) != _ascii(r[k]) for k in ("curso", "componente")):
            return False
        if spec.get("exame") and r.get("exame") in {"ENADE", "ENEM"} and r["exame"] != spec["exame"]:
            return False
        return not (area and r.get("area") and _ascii(area) != _ascii(r["area"]))

    def retrieve_distractor_context(self, specification, stem):
        return self(specification, stem=stem)

    def __call__(self, specification, *, stem=None):
        import numpy as np
        started = time.perf_counter()
        qs = queries(specification, stem)
        focus = {t for t in _terms(specification.get("objeto_conhecimento")) if "__" not in t}
        base_uni = {t for t in _terms(qs[0]) if "__" not in t}
        area = specification.get("area") or _infer_area(base_uni | focus)
        eligible = [i for i,r in enumerate(self.registros) if self._eligible(specification,area,r)]
        if not eligible:
            raise ValueError("RAG sem fonte compatível com a especificação.")
        dense = self._encode(["query: "+q for q in qs]) @ self.vectors.T
        fused = defaultdict(float)
        evidence = {}
        for n,q in enumerate(qs):
            terms = _terms(q); uni = {t for t in terms if "__" not in t}
            lexical = []
            semantic = []
            for i in eligible:
                r = self.registros[i]
                score, common, coverage, fuzzy, ok = self._score(terms,uni,focus,area,r,self._docs[i],self._uni[i],self._doc_texts[i])
                cosine = float(dense[n,i])
                e = evidence.setdefault(i, {"bm25_heuristico":0., "cosine":-1., "focus_coverage":0., "ranks":[]})
                e["bm25_heuristico"] = max(e["bm25_heuristico"],score)
                e["cosine"] = max(e["cosine"],cosine)
                e["focus_coverage"] = max(e["focus_coverage"],coverage)
                if ok and score >= self.min_score:
                    lexical.append((i,score))
                if cosine >= self.dense_min:
                    semantic.append((i,cosine))
            # RRF uses positions, not incomparable raw scores. Each query has equal weight.
            for label, channel in (("lexical",lexical),("dense",semantic)):
                for rank,(i,_) in enumerate(sorted(channel,key=lambda x:(-x[1],self.registros[x[0]]["id"]))[:self.candidate_k],1):
                    fused[i] += 1/(60+rank)
                    evidence[i]["ranks"].append({"query":n,"channel":label,"rank":rank})
        if not fused:
            raise ValueError("RAG sem evidência lexical ou semântica acima do limiar exploratório.")
        candidate = sorted(fused,key=lambda i:(-fused[i],self.registros[i]["id"]))[:self.candidate_k]
        rerank = {}
        if self.mode == "rerank":
            # Score each query-document pair, then mean scores by document.
            pairs = [(q,self.texts[i]) for i in candidate for q in qs]
            values = np.asarray(self.reranker.predict(pairs,show_progress_bar=False),dtype=float).reshape(-1)
            if len(values)!=len(pairs) or not np.isfinite(values).all():
                raise ValueError("Reranker retornou valores inválidos")
            rerank = dict(zip(candidate, values.reshape(len(candidate),len(qs)).mean(axis=1).tolist()))
            candidate.sort(key=lambda i:(-rerank[i],-fused[i],self.registros[i]["id"]))
        chosen = candidate[:self.top_k]
        def describe(i):
            r=self.registros[i]
            return {"id":r["id"],"area":r.get("area"),"objeto_conhecimento":r.get("objeto_conhecimento"),
                    "referencia":r.get("referencia"),"score":float(fused[i]),**evidence[i],
                    "rerank_score":rerank.get(i)}
        primary=self.registros[chosen[0]]
        blocks=[f"[Fonte {j}: {self.registros[i]['id']} | {self.registros[i].get('area') or 'sem área'} | {self.registros[i].get('objeto_conhecimento') or 'sem objeto'}]\n{self.registros[i]['texto']}" for j,i in enumerate(chosen,1)]
        meta={"retrieval":VERSION,"mode":self.mode,"phase":"rag2_contrastivo" if stem is not None else "rag1",
              "corpus_sha256":self.corpus_sha256,"corpus":str(self.caminho),"area_inferida":area,
              "top_k":len(chosen),"fontes_ids":[self.registros[i]["id"] for i in chosen],
              "fontes":[describe(i) for i in chosen],"ranking":[describe(i) for i in candidate],
              "queries":qs,"dense_min":self.dense_min,"candidate_k":self.candidate_k,
              "embedding_model":self.embedding_id,"embedding_revision":self.embedding_revision,
              "reranker_model":self.reranker_id if self.mode=="rerank" else None,
              "reranker_revision":self.reranker_revision if self.mode=="rerank" else None,
              "device":self.device,"injected_test_models":self.injected,
              "index_seconds":self.index_seconds,"retrieval_seconds":round(time.perf_counter()-started,6),
              "contextualization":"metadata_extractiva; sem LLM de contextualização",
              "query_fingerprint":hashlib.sha256("\n".join(qs).encode()).hexdigest()[:16]}
        return ReferenciaRAG(id=primary["id"],texto="\n\n".join(blocks),exame=primary["exame"],ano=primary["ano"],metadados=meta)
