"""Catálogo tipado de conceitos; não é prova de incorreção ou plausibilidade."""
import json
import re
import unicodedata
from pathlib import Path

PATH=Path(__file__).with_name("catalogo.json")

def norm(s):
    s=unicodedata.normalize("NFKD",s.casefold())
    return " ".join(re.findall(r"[a-z0-9]+","".join(c for c in s if not unicodedata.combining(c))))

def load():
    data=json.loads(PATH.read_text())
    index={}
    for c in data["concepts"]:
        for name in [c["label"],*c["aliases"]]:
            k=norm(name)
            if k in index and index[k]!=c["id"]:raise ValueError("alias ambíguo")
            index[k]=c["id"]
        if c["source"] not in data["sources"]:raise ValueError("fonte ausente")
    return data,index

def resolve(text,index):
    return index.get(norm(text))

def prepare(f,reference,data,index):
    stem=f["stem"]; key=resolve(stem["resposta_correta"],index)
    topic=norm(f["specification"].get("objeto_conhecimento",""))
    if not key or "isolamento" not in topic or "anomalia" not in topic:
        raise ValueError("Catálogo não cobre este tipo de núcleo.")
    if "anomalia" not in norm(stem["enunciado"]):
        raise ValueError("Não é comando explícito de classificação de anomalia.")
    # Prefixo compacto: o executor C2 usa apenas 1800 caracteres do RAG2 no prompt.
    content="Catálogo de anomalias (conceito: definição):\n"+"\n".join(c["label"]+": "+c["definition"] for c in data["concepts"])
    # Preserve primary source metadata and the original retrieved material.
    extended={**reference,"texto":content+"\n\n"+reference["texto"],
              "metadados":{**reference.get("metadados",{}),"catalogo":data}}
    return {**f,"reference2":extended,"rag2_status":"recuperado","catalog_key":key}

def flags(f,text,index):
    cid=resolve(text,index)
    if cid is None:return [{"codigo":"catalogo_rotulo_nao_documentado","severidade":"bloqueante","evidencia":text,"reparo":"DISTRATORES"}]
    if cid==f["catalog_key"]:return [{"codigo":"catalogo_equivalente_gabarito","severidade":"bloqueante","evidencia":text,"reparo":"DISTRATORES"}]
    return []

def duplicate_concepts(texts,index):
    resolved=[resolve(t,index) for t in texts]
    return len(set(resolved))!=len(resolved)
