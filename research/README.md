# Pesquisa e avaliação experimental

Esta pasta contém protocolos que não fazem parte da execução do HAILA.

Aqui devem ficar a comparação entre pareceres de professores e modelos, os instrumentos de avaliação, scripts de análise, amostras congeladas e resultados. Um parecer de LLM é uma medida experimental; ele não aprova questões no sistema e não integra o catálogo de red flags determinísticas.

O desenho recomendado registra, para cada questão e avaliador: correção do gabarito, clareza, alinhamento ao objetivo, plausibilidade dos distratores, aderência ao formato ENADE, decisão global e justificativa. O conjunto de questões deve ser idêntico para avaliadores humanos e automáticos, com ordem controlada e versões congeladas.

## Estudo de técnicas de prompt

[Estudo de prompts](estudo-prompts/) preserva o código e os dados versionados do artigo anterior, importados do repositório [HAILA](https://github.com/camillabdt/HAILA/tree/a46e5680afdc1490542b32ec18d3317653b622d1). O diretório contém o gerador, o avaliador cruzado, a página de avaliação e o banco de questões do artigo. A dissertação usa seus próprios experimentos e avaliações.
