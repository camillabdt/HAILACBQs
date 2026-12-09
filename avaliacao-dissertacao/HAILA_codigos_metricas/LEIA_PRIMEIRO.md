# Códigos de métricas HAILA

Este pacote reúne os códigos, resultados e dados disponíveis. Não gera novas questões.
O CSV e o JSON fornecidos pela Camilla estão em dados; para os resultados já publicados o script operacional usa HAILA_metricas/itens.csv, cuja identidade com o CSV fornecido deve ser conferida.

1. Operacionais, red flags, Self-BLEU e duplicatas: siga HAILA_metricas/LEIA.md. Ao executar, use como ZIP histórico ../dados/HAILA_Fechamento_18nov2026.zip se estiver dentro da pasta HAILA_metricas.
2. Tokens e diagnóstico lexical: siga HAILA_complemento/LEIA.md. A extração de tokens JEV da campanha pareada requer os JSONs originais da campanha.
3. Similaridade semântica e gráficos: siga HAILA_semantica/LEIA.md. Os dois ZIPs de entrada estão em dados; o modelo é baixado conforme as instruções.
4. exportar_protocolo.py: extrai a proveniência dos JSONs da campanha pareada, caso estejam disponíveis.

Os LEIAs foram escritos em momentos distintos: sobre similaridade semântica, prevalece HAILA_semantica/LEIA.md. RQUGE, Faithfulness, Context Relevance por avaliador, BERTScore, BLEU, ROUGE-L e ablação completa não foram implementados ou calculados neste pacote. Seus insumos e limitações são descritos nos LEIAs. Não usar valores ausentes como zero.

Os registros históricos podem conter conteúdo do corpus: revise permissões antes de publicar os dados. Código e resultados não foram adicionados ao Git.
