# HAILA · Avaliação semântica das questões já geradas

## Reproduzir em CPU (Linux x86-64 com AVX2, Python 3.11+)

Use os dois ZIPs originais de novembro. Nenhuma etapa chama a API do HAILA ou reexecuta a geração.

    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt
    base='https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/resolve/e8f8c211226b894fcb81acc59f3b34ba3efd5f42'
    mkdir -p modelos
    curl -fL "$base/tokenizer.json" -o modelos/tokenizer.json
    curl -fL "$base/onnx/model_quint8_avx2.onnx" -o modelos/model.onnx
    python calcular.py /caminho/HAILA_Fechamento_18nov2026.zip modelos/model.onnx modelos/tokenizer.json resultados
    python piloto.py /caminho/comparacao-exploratoria-10-pares-20261119-183337-375503.zip modelos/model.onnx modelos/tokenizer.json resultados

Confira SHA-256 dos pesos, do tokenizador e das entradas nos resumos. Os CSVs contêm IDs e valores; não copiam o conteúdo dos enunciados e alternativas.

## Lote histórico: 100 questões, 400 distratores

Usamos a última versão da questão e a referência registrada para a solicitação. O cosseno usa embeddings do MiniLM multilíngue quantizado. O texto é dividido em blocos de até 126 tokens úteis, mais dois tokens especiais. Excluímos padding na média das representações, normalizamos cada bloco, calculamos a média ponderada pelo tamanho dos blocos e normalizamos o vetor final.

- Objetivo–referência: média **0,719**, mediana **0,729**. No controle, a referência é substituída pela próxima referência textualmente distinta na ordem circular dos IDs. Média **0,321**, mediana **0,318**. A referência registrada superou o controle em **100/100** casos. É um controle simples; não substitui avaliação com referências concorrentes difíceis, métricas de recuperação top-k ou validação humana.
- Enunciado–referência: média **0,611**, mediana **0,622**. Proximidade semântica não demonstra suporte factual.
- Distrator–gabarito: média **0,472**, mediana **0,449**, P10 **0,199** e P90 **0,794**. Proximidade não determina plausibilidade, falsidade ou unicidade do gabarito.

## Piloto: 10 pares por solicitação, com enunciados diferentes

Cosseno distrator–gabarito: mediana **0,476** no Qwen e **0,733** no SmolLM3 (40 distratores por modelo). P90: **0,800** versus **0,936**. Os dez pares têm enunciados diferentes; o resultado indica quais casos priorizar para revisão, mas não isola o efeito do SLM e não classifica alternativas como boas ou ruins.

| Indicador | Estado |
|---|---|
| Cosseno semântico e indicador de relevância temática do contexto | Calculados no histórico; cosseno dos distratores calculado também no piloto. |
| Context Relevance por avaliador e Faithfulness por afirmação | Não executados; exigem avaliação própria. |
| RQUGE | Não executado; exige o avaliador com seus pesos e verificação da adequação ao português. |
| BERTScore, BLEU e ROUGE-L | Não calculados; falta uma referência textual pareada para o objeto avaliado. |
| Ablação de quatro configurações | Não calculada; faltam saídas comparáveis das quatro condições. |
| Self-BLEU, duplicação, Pass Rate, Red Flags, regeneração | Ver pacote de métricas operacionais e seus denominadores. |
| Tokens de LLM, SLM e JEV | Ver pacote de tokens. O CSV agregado da campanha pareada traz contagem de avaliações JEV; para procurar contadores de tokens são necessários os JSONs originais. |

**Para a dissertação:** No lote histórico, a similaridade entre o objetivo pedagógico e a referência recuperada superou a do controle com referência trocada em 100 de 100 casos. Esse resultado indica alinhamento temático na comparação adotada. Fidelidade factual e qualidade dos distratores exigem avaliação própria.
