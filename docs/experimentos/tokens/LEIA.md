# HAILA-CBQ — métricas e tokens, complemento

## Reproduzir sem nova geração
```bash
python3 -m pip install -r requirements.txt
python3 complemento.py /caminho/HAILA_Fechamento_18nov2026.zip /caminho/itens.csv resultados
```

Use o ZIP histórico e o CSV da campanha pareada do pacote de reprodução. As saídas prontas estão em `resultados`. Os indicadores operacionais, Self-BLEU e duplicação já calculados estão no pacote anterior `HAILA_metricas_codigo_e_graficos.zip`.

## Proveniência dos tokens

- Histórico: LLM lê exclusivamente artefatos STEM (sem contar STEM_CHECKPOINT outra vez); SLM lê lotes de geração separadamente do filtro local de qualidade. Os 146 registros de geração com contagem cobrem 91 casos. Resultados sem contador não valem zero. A contagem representa o que foi registrado, não uma estimativa de chamadas ou custo não instrumentados.
- Histórico: JEV usa avaliações bem-sucedidas de `jev.jsonl` em shadow, deduplicadas por pedido e instante da avaliação. Seus tokens são da avaliação separada; não confundir com tokens do filtro local.
- Pareada: Qwen tem contagem em 704/800 lotes, SmolLM3 em 800/800; só os tokens contabilizados são somados. Os núcleos foram congelados; o LLM que gerou o núcleo não voltou a ser chamado. Não atribuir zero aos tokens JEV: o CSV só traz o número de avaliações.
- Para o JEV da campanha pareada, use os JSONs originais (não precisa repetir a campanha):
```bash
python3 jev_pareada.py /caminho/runtime/haila-pareado/resultados/completo > tokens_jev_pareada.json
```
A saída informa cobertura e retorna null quando não há contagem. Compare a cobertura com as 471 avaliações do Qwen e 65 do SmolLM3.

## Qualidade textual: medido e pendente

O cosseno TF-IDF foi calculado entre gabarito e distrator no banco histórico (400 pares; média 0,0671). Há também cosseno enunciado–referência e cobertura lexical do gabarito pela referência (100 casos cada). Esses são indicadores **lexicais exploratórios**: não são cosseno com embeddings semânticos, Context Relevance, Faithfulness ou RQUGE. Nenhum limiar pedagógico foi aplicado.

| Métrica pendente | O que falta |
|---|---|
| Cosseno semântico | Embeddings de um modelo versionado; para comparar os dois braços, também os textos das alternativas dos JSONs originais. |
| RQUGE | Execução do avaliador RQUGE com o contexto alinhado ao enunciado. |
| Faithfulness | Confirmar que a referência salva foi usada na geração e aplicar o avaliador por afirmação. |
| Context Relevance | Confirmar o contexto por execução e aplicar o avaliador de relevância dado o pedido original. |
| BERTScore, BLEU, ROUGE-L | Gold validado e pareado por caso, com regra para os distratores de referência. Um gabarito congelado ou um enunciado do mesmo tema não estabelece gold para os distratores. |
| Ablação de quatro configurações | Saídas e proveniência dos quatro braços comparáveis; os dois braços da campanha pareada não são esse desenho. |

A ausência desses resultados não deve virar zero em tabelas nem ser preenchida pelos diagnósticos lexicais.
