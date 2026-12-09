# Métricas HAILA-CBQ — roteiro de reprodução

O pacote inclui os dados tabulares da comparação, código Python, tabelas CSV/JSON e seis gráficos em PDF e PNG. O recálculo é local, sem API e sem gerar questões. A planilha de definições foi conferida com o arquivo original do Drive (mesmos bytes). As linhas em negrito são tratadas como prioritárias.

## Executar

Com Python 3 e o arquivo original do banco histórico `HAILA_Fechamento_18nov2026.zip`:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python metricas.py itens.csv /caminho/HAILA_Fechamento_18nov2026.zip resultados
```

O banco histórico original é um insumo separado. O ZIP de entrega já inclui seus resultados calculados, sem precisar baixar novamente esse insumo para consultar os gráficos. Use o CSV original da campanha, com um registro por modelo e núcleo. O script testa a correspondência de hashes antes de comparar.

## Métricas calculadas e critérios de interpretação

| Métrica na planilha | Resultado e definição operacional |
|---|---|
| Pass Rate | Pareada: aprovados pelo JEV / 100 planejados por modelo, 0/100 nos dois. Mostre também 0/100 e 0/64 sobre itens avaliados, e cobertura de montagem de 100% e 64%. Os 36 restantes não receberam escore. No banco histórico, 100 registros concluídos não representam a taxa de aprovação de todas as solicitações. |
| **Red Flag Rate** | Histórico: 45/99 (45,45%) com ao menos um alerta no campo disponível; uma questão sem esse campo. Pareada: 9/100 núcleos sinalizados em cada braço (são os mesmos nove), e 0/100 e 0/64 nos últimos itens montados/avaliados. As fases não são equivalentes. |
| **Distribuição de Red Flags** | Histórico: 70 ocorrências em cinco categorias, podendo existir vários alertas por questão. Usado somente o campo `generation_result.red_flags` dos arquivos, sem imputar o ausente; um relatório anterior informa 47/100 e 74 ocorrências, números que não foram reproduzidos por essa extração. |
| **Regeneration Rate / tentativas** | Pareada: oito lotes por caso em ambos. Lote é uma chamada ao adaptador de geração no executor, não uma regeneração de núcleo. Histórico: média de 1,77 e mediana de 1,5 no contador de tentativas de distratores; 4 dos 98 registros com campo disponível têm reparo no filtro de qualidade. |
| **Self-BLEU** | Histórico: Self-BLEU-4 médio 0,5627, mediana 0,5946 (400 distratores). Cada hipótese usa os distratores de outros itens como referências; tokenização por palavras, pesos uniformes, contagem limitada pelo máximo das referências, suavização add-one e penalidade de comprimento. Pontuações altas indicam maior sobreposição nesse protocolo; textos curtos e suavização podem elevar o escore. Não compare com estudos que usem outro protocolo. |
| Duplicate Distractor Rate | Histórico: excedentes além da primeira ocorrência após NFKC, remoção de espaços nas bordas e casefold; 0/400 dentro dos itens, 12/400 (3%) no banco. Calculado sobre alternativas finais, não sobre todos os candidatos brutos. |
| JEV | Médias da primeira questão montada somente nos 64 pares julgados pela mesma versão. Escores automáticos, sem equivalência com RQUGE, avaliação docente ou adequação psicométrica. |

## Métricas ainda sem estimativa nesta entrega

| Métrica | Insumo e etapa necessários |
|---|---|
| **RQUGE** | Associar cada questão ao contexto recuperado da mesma execução e usar o avaliador do método, registrando sua versão e o tratamento do gabarito. Não usar o escore do JEV como substituto. |
| Faithfulness | Vincular contextos aos itens e avaliar, por afirmação, o suporte ao enunciado, ao gabarito e à justificativa; registrar casos sem contexto. |
| Context Relevance | Vincular o pedido/tópico aos trechos efetivamente recuperados e aplicar o avaliador de relevância aos pares. |
| **BERTScore, BLEU e ROUGE-L** | Definir pares entre saídas e referências válidas para o mesmo caso. Uma alternativa de outro modelo ou uma questão do mesmo tema não é automaticamente gold. Fixar regra de pareamento de distratores e unidade de agregação antes de calcular. |
| Similaridade cosseno | Extrair gabaritos e distratores textuais; fixar um modelo de embeddings para português e reportar a distribuição. Proximidade excessiva pode sinalizar equivalência; não há regra geral de “quanto maior, melhor”. |

Essas etapas podem avaliar itens já produzidos. Uma comparação semântica entre Qwen e SmolLM3 requer os JSONs por rodada com o texto das alternativas, pois `itens.csv` é um resumo numérico. As métricas de diversidade do banco histórico não devem ser atribuídas aos dois braços da campanha de dezembro.

## Arquivos de saída

- `resultados/graficos_HAILA.pdf` reúne os seis gráficos. Os PNGs individuais são adequados para inserir na dissertação ou apresentação.
- `resultados/indicadores.csv` guarda valores e denominadores; `indicadores.json` inclui estatísticas de tempo, lotes e Self-BLEU.
- `resultados/metricas_por_questao.csv` e `resumo_recalculado.json` documentam a extração do banco histórico.
