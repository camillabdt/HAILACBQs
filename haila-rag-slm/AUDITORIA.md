# Acervo RAG e dados do SmolLM3

Inspeção em 19/11/2026 dos arquivos recebidos e dos resultados de treinamento disponíveis nesta conversa.

| Conjunto | Quantidade | Conteúdo |
|---|---:|---|
| Treino SmolLM3 v3 | 738 | Questões, gabarito e distratores de treinamento |
| Validação SmolLM3 v3 | 20 | Questões de validação usadas no desenvolvimento |
| Acervo RAG recebido | 136 | Registros rotulados ACERVO_CONCEITUAL_HAILA |
| Áreas declaradas no RAG | 15 | Metadados do acervo |

## Comparação lexical

- IDs compartilhados entre treino e validação: 0.
- Enunciados idênticos após normalização entre treino e validação: 0.
- IDs compartilhados entre o RAG e os conjuntos de treino/validação: 0.
- Texto integral do documento RAG idêntico ao enunciado normalizado de treino/validação: 0.
- Enunciados idênticos de treino/validação nas 20 questões da comparação exploratória: 0.

Normalização: NFKD, conversão ASCII, letras minúsculas e separação por palavras. Triagem complementar com Jaccard de sequências de cinco palavras. O maior Jaccard documento RAG × enunciado de treino/validação foi 0,025641. Para validação × treino, 0,046667. Para as 20 questões geradas × treino/validação, 0,028571. Esses índices não medem equivalência semântica nem probabilidade de vazamento.

O relatório JSON inclui os hashes dos arquivos e o vizinho lexical mais próximo de cada documento/questão. A comparação entre textos de formatos diferentes pode ter baixa similaridade mesmo quando tratam do mesmo conceito. Não conclui ausência absoluta de contaminação, memorização, compartilhamento de fontes ou exposição no pré-treinamento do modelo.

## Implicação para o teste

Os arquivos recebidos não são o mesmo conjunto de registros: o RAG é um acervo conceitual, e o treinamento usa questões. O piloto entregará ao SLM até duas referências conceituais recuperadas, sem acrescentar questões de treino como exemplos. É uma mudança experimental do prompt do SmolLM3 e exige medir o efeito real.

A qualidade factual do acervo ainda requer revisão. Não tratamos rótulos de fonte como certificação de qualidade. Não medimos melhora do RAG antes da execução local.
