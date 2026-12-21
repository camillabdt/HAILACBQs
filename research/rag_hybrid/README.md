# HAILA — RAG híbrido experimental V1

Branch experimental; a configuração operacional padrão continua lexical. O corpus
original não é alterado. Comparações C2 mantêm o núcleo, RAG1, adaptadores LoRA,
seeds, orçamento de 3 lotes, red flags e rubrica Jev de 0,80 do código original.
A única intervenção na geração é a referência RAG2. Não é um novo treino.

## Componentes

- E0: RAG lexical original (BM25, aliases, fuzzy, metadados).
- E1: E0 + embeddings multilingual-e5-small (mean pooling, normalização L2,
  prefixos query/passage do E5) e Reciprocal Rank Fusion (RRF, k=60).
- E2: E1 + reranking mMARCO multilingual MiniLM. O escore é um logit,
  não probabilidade de correção.
- RAG2 contrastivo: três consultas ancoradas no objetivo, gabarito e explicação;
  os documentos originais permanecem inalterados. Metadados servem como contexto
  extrativo; isto não é o Contextual Retrieval com contextualização gerada por LLM.
- Filtro por área/curso/componente/exame; sem evidência acima do limiar exploratório,
  bloqueia. Não se trata de certificação de relevância nem de CRAG com web.

Modelos executados via Transformers/Torch já usados no HAILA; não é necessário
instalar sentence-transformers. Primeira execução poderá baixar os pesos do HF.
Utilize CPU por padrão para evitar conflito com os SLMs. A escolha de modelo e
limiar (cosine 0,78) é exploratória; calibrar em dados independentes antes do
experimento definitivo. Os modelos padrão são
https://huggingface.co/intfloat/multilingual-e5-small e
https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1 .
As revisões são registradas quando disponíveis; configure explicitamente
HAILA_RAG_EMBED_REVISION e HAILA_RAG_RERANK_REVISION para a campanha definitiva.

## Testes sem custo de APIs

Na raiz da cópia local HAILA-1.0 (com .venv e backend):
```bash
export PYTHONPATH="$PWD/backend"
export HAILA_RAG_DEVICE=cpu
.venv/bin/python research/rag_hybrid/testar.py
.venv/bin/python research/rag_hybrid/benchmark.py --mode all
```
O benchmark usa 11 objetivos e âncoras de relevância manuais não exaustivas;
os resultados em runtime/rag-hybrid/benchmark distinguem cobertura de âncoras,
MRR@3, nDCG@3, latência e inicialização. Não há avaliação docente nem qualidade
gerada nesta etapa. O baseline real foi executado: 11/11 hit@3, recall das âncoras
0,9394, MRR 0,8636. As seis regressões usam modelos simulados; embeddings e reranker
reais ainda devem rodar no PC com pesos disponíveis.

## Piloto C2 pareado com RAG2

Requer runtime/campanha-final e runtime/campanha-pareada-100 originais.
A preparação verifica SHA256 de cada núcleo e do corpus C2, congela novos documentos
e registra os IDs antigos e novos. Não modifica resultados C2.
```bash
export PYTHONPATH="$PWD/backend"
export HAILA_RAG_DEVICE=cpu
.venv/bin/python research/rag_hybrid/piloto.py --casos 2 --mode rerank
```
Examine runtime/rag-hybrid/rerank/preparacao.json e referencias2/ antes da geração.
Para gerar com ambos os SLMs e Jev:
```bash
(
  set -a; . ./.env; set +a
  export PYTHONPATH="$PWD/backend"
  export HAILA_RAG_DEVICE=cpu
  .venv/bin/python research/rag_hybrid/piloto.py --casos 2 --mode rerank --gerar
)
```
Somente casos recuperados seguem para geração. Mesmo comando retoma o checkpoint;
o protocolo impede misturar código/corpus/revisões distintas. Use --arm qwen ou
--arm smollm3 para um braço específico. Saídas: runtime/rag-hybrid/rerank/ (ou
hybrid/), com referências, métricas, registros completos, modelos, protocolo e resumo.
A geração consome crédito do Jev. A preparação/benchmark não usam API paga.
O backend só passa a usar E1/E2 em RAG1 se HAILA_RAG_MODE=hybrid/rerank; não ativar
no backend em produção até verificar o experimento. RAG2 contrastivo está no
executor experimental, ainda não integrado ao fluxo operacional da API.
