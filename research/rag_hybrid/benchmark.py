"""Retrieval-only pilot; no LLM/JEV or GPU required for baseline."""
import argparse
import csv
import json
import math
import statistics
import time
from pathlib import Path
from haila.rag import CorpusJsonlRAG
from haila.rag_semantic import SemanticRAG

ROOT = Path(__file__).resolve().parents[2]
# Small, manually specified anchor set, not an exhaustive relevance annotation.
# Hypotheses for exploratory retrieval; no generation quality claim.
CASES = [
    ("isolamento", "Banco de Dados", "Anomalias de isolamento de transações", "Distinguir leitura suja, leitura não repetível e leitura fantasma", ["seed-banco-de-dados-anomalias-de-isolamento","rag-bd-transacoes-005"]),
    ("rollback", "Banco de Dados", "Atomicidade e recuperação", "Explicar como desfazer modificações parciais após uma falha antes de confirmar a transação", ["rag-bd-transacoes-005","seed-banco-de-dados-propriedades-acid","seed-banco-de-dados-log-commit-e-recuperao"]),
    ("bloqueios", "Banco de Dados", "Serialização e bloqueios", "Identificar quais acessos concorrentes são compatíveis", ["seed-banco-de-dados-bloqueios-e-serializao"]),
    ("normalizacao", "Banco de Dados", "Normalização de relações", "Reduzir redundâncias decorrentes de dependências funcionais", ["rag-bd-modelagem-006","seed-banco-de-dados-normalizao-e-dependncias-funcionais"]),
    ("tcp", "Redes de Computadores", "TCP e UDP", "Distinguir entrega ordenada e confiável de datagramas sem garantia de ordem", ["rag-redes-transporte-007","seed-redes-de-computadores-tcp-conexo-e-confiabilidade","seed-redes-de-computadores-udp-e-comunicao-sem-conexo"]),
    ("dns", "Redes de Computadores", "DNS", "Explicar como o nome de um domínio é associado a um endereço", ["seed-redes-de-computadores-dns-e-resoluo-de-nomes"]),
    ("cidr", "Redes de Computadores", "Endereçamento e máscaras IPv4", "Determinar a quantidade de bits disponíveis para endereços de hosts a partir de um prefixo", ["seed-redes-de-computadores-mscara-de-sub-rede-e-cidr","seed-redes-de-computadores-subnetting-ipv4","seed-redes-de-computadores-endereo-de-rede-broadcast-e-hosts-ipv4"]),
    ("dhcp", "Redes de Computadores", "Configuração dinâmica de rede", "Identificar o protocolo que atribui parâmetros de IP, máscara e gateway ao cliente", ["seed-redes-de-computadores-dhcp-e-configurao-automtica"]),
    ("corrida", "Sistemas Operacionais", "Sincronização", "Identificar risco de acesso concorrente a uma variável compartilhada e mecanismos de exclusão mútua", ["rag-so-concorrencia-001"]),
    ("paginacao", "Sistemas Operacionais", "Memória virtual", "Relacionar a tradução de endereços a faltas de página", ["rag-so-memoria-002"]),
    ("complexidade", "Algoritmos e Estruturas de Dados", "Complexidade de algoritmos", "Analisar crescimento do tempo de execução conforme o tamanho da entrada", ["rag-algoritmos-complexidade-003"]),
]

def evaluate(rag, mode, corpus):
    universe = {r["id"] for r in rag.registros}
    rows = []
    for cid,area,topic,goal,anchors in CASES:
        if not set(anchors)<=universe:
            raise ValueError(f"{cid}: âncoras ausentes no corpus: {set(anchors)-universe}")
        spec = {"area":area,"objeto_conhecimento":topic,"objetivo_pedagogico":goal}
        t=time.perf_counter()
        try:
            result=rag(spec); ids=result.metadados["fontes_ids"]; error=None
        except ValueError as exc:
            ids=[];error=str(exc);result=None
        hit=[int(i in anchors) for i in ids]
        rr=next((1/j for j,h in enumerate(hit,1) if h),0)
        dcg=sum(h/math.log2(i+2) for i,h in enumerate(hit))
        ideal=sum(1/math.log2(i+2) for i in range(min(rag.top_k,len(anchors))))
        rows.append({"id":cid,"mode":mode,"anchors":anchors,"retrieved":ids,"hit_at_k":bool(sum(hit)),
                     "anchor_precision_at_k":sum(hit)/rag.top_k,"anchor_recall_at_k":sum(hit)/len(anchors),
                     "mrr_at_k":rr,"anchor_ndcg_at_k":dcg/ideal,"elapsed_s":round(time.perf_counter()-t,5),"error":error,
                     "retrieval_metadata":result.metadados if result else None})
    return rows

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--mode",choices=["lexical","hybrid","rerank","all"],default="all")
    p.add_argument("--corpus",type=Path,default=ROOT/"backend/fontes_rag.jsonl")
    p.add_argument("--out",type=Path,default=ROOT/"runtime/rag-hybrid/benchmark")
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    import hashlib
    corpus_hash=hashlib.sha256(a.corpus.read_bytes()).hexdigest()
    for mode in (["lexical","hybrid","rerank"] if a.mode=="all" else [a.mode]):
        start=time.perf_counter()
        rag=CorpusJsonlRAG(a.corpus) if mode=="lexical" else SemanticRAG(a.corpus,mode=mode)
        init_s=time.perf_counter()-start
        rows=evaluate(rag,mode,a.corpus)
        keys=["hit_at_k","anchor_precision_at_k","anchor_recall_at_k","mrr_at_k","anchor_ndcg_at_k","elapsed_s"]
        summary={"mode":mode,"n":len(rows),"top_k":rag.top_k,"corpus_sha256":corpus_hash,"records":len(rag),
                 "initialization_s":round(init_s,5),**{k:round(statistics.mean(r[k] for r in rows),5) for k in keys},
                 "note":"Âncoras manuais exploratórias e não exaustivas; métricas limitadas às âncoras. Não equivalem à relevância global nem à avaliação docente."}
        (a.out/f"{mode}.json").write_text(json.dumps({"summary":summary,"cases":rows},ensure_ascii=False,indent=2),encoding="utf8")
        with (a.out/f"{mode}.csv").open("w",encoding="utf8",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=[k for k in rows[0] if k!="retrieval_metadata"]);writer.writeheader()
            for r in rows:writer.writerow({k:v for k,v in r.items() if k!="retrieval_metadata"})
        print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)

if __name__=="__main__":main()
