# HAILA-CBQ — resultados da comparação pareada de distratores

**Análise de 8 de dezembro de 2026.** Foram analisadas 200 execuções, correspondentes a 100 núcleos aplicados ao Qwen e ao SmolLM3. O Qwen reuniu distratores suficientes para enviar 100 itens ao JEV; o SmolLM3, 64. Nenhum dos dois atingiu a aprovação automática da campanha. O gargalo comum nos itens avaliados foi a plausibilidade do conjunto; no SmolLM3, também houve dificuldade em reunir os quatro distratores que passassem pelo filtro inicial.

## Protocolo e verificação

Cada par compartilhou o mesmo identificador e SHA-256, conferidos também contra os 100 núcleos do pacote da campanha. A entrada fixou o enunciado, a resposta correta e a explicação. Dos 100 núcleos, 99 vieram de checkpoints anteriores e um foi reconstruído (Q010). A formação retrospectiva da amostra não garante independência em relação aos dados de treino. A campanha comparou as configurações instaladas dos geradores locais com LoRA, usando os prompts e carregadores próprios de cada um, sem memória curada, alternativas produzidas por regras ou LLM de recuperação. Os resultados refletem essas configurações e esse protocolo experimental.

Os 200 casos consumiram oito lotes cada. O avaliador registrado foi o JEV 1.14.0 em todas as 536 avaliações. A aprovação integral exigia atingir 0,80 em todos os 17 critérios: cinco relativos à questão e três para cada um dos quatro distratores. Um mesmo caso podia ter mais de uma avaliação ao longo das tentativas de reparo; a unidade da comparação é o núcleo, não cada chamada ao JEV.

## Geração e custo

| Indicador | Qwen | SmolLM3 |
|---|---:|---:|
| Núcleos processados | 100 | 100 |
| Lotes executados | 800 | 800 |
| Candidatos retornados pelos geradores | 2.325 | 388 |
| Candidatos aceitos após deduplicação e filtro individual | 2.055 (88,4%) | 332 (85,6%) |
| Casos que chegaram a uma avaliação do JEV | 100/100 | 64/100 |
| Casos que não chegaram ao JEV | 0/100 | 36/100 |
| Avaliações do JEV, incluindo novas tentativas | 471 | 65 |
| Casos com mais de uma avaliação do JEV | 98/100 | 1/100 |
| Questões aprovadas pelo JEV sobre as entradas planejadas | 0/100 | 0/100 |
| Aprovação entre os casos efetivamente avaliados | 0/100 | 0/64 |
| Tempo acumulado da SLM por caso, mediana | 286,50 s | 124,38 s |
| Tempo acumulado da SLM por caso, percentil 90 | 405,53 s | 169,80 s |
| Lotes com contagem de tokens disponível | 704/800 | 800/800 |
| Tokens de entrada da SLM registrados | 517.959 | 397.011 |
| Tokens de saída da SLM registrados | 32.666 | 48.135 |

A contagem de candidatos retornados começa na saída do adaptador do gerador e não inclui o que ele descartou internamente. A percentagem de aceitação usa os candidatos retornados de cada modelo como denominador. Nos 36 casos do SmolLM3 que não chegaram ao JEV, oito não reuniram nenhum candidato que passasse pelo filtro, cinco reuniram um, onze reuniram dois e doze reuniram três. A ausência de escore nesses 36 casos representa ausência de avaliação, e não escore zero.

O SmolLM3 teve menor tempo de SLM em 99 dos 100 pares. A mediana do tempo acumulado da SLM foi 56,6% menor em relação ao Qwen. Esses tempos não incluem RAG, geração do núcleo, carregamento inicial do modelo, espera entre execuções ou falhas sem duração registrada. O custo por questão aprovada não é calculável, pois o denominador é zero nos dois braços.

A mediana do tempo acumulado registrado do JEV foi 1,85 s no Qwen (100 casos avaliados) e 0,38 s no SmolLM3 (64 avaliados). O número de chamadas ao JEV por caso foi diferente, portanto essa comparação é de tempo acumulado por caso avaliado e não de latência de uma chamada isolada. Houve dois registros de erro técnico no Qwen e nenhum no SmolLM3; todos os casos atingiram um estado terminal. Os totais de tokens são parciais no Qwen, devido a 96 lotes sem contagem.

## Qualidade automática entre os pares avaliáveis

A comparação usa a primeira questão montada e avaliada para cada modelo, com o JEV na mesma versão, nos 64 núcleos em que ambos montaram um item. A diferença usa **SmolLM3 menos Qwen**, em unidades da escala de 0 a 1.

| Critério do JEV | Qwen: média | SmolLM3: média | Diferença |
|---|---:|---:|---:|
| Plausibilidade do conjunto | 0,4581 | 0,5109 | +0,0528 |
| Gabarito único | 0,6212 | 0,6403 | +0,0191 |
| Enunciado claro | 0,8945 | 0,8948 | +0,0003 |
| Alinhamento | 0,9306 | 0,9347 | +0,0041 |
| Sem ambiguidade | 0,7972 | 0,8092 | +0,0120 |

Na plausibilidade, o primeiro item do SmolLM3 obteve escore maior em 44 dos 64 pares, igual em um e menor em 19. O intervalo descritivo de 95% para a diferença média foi [0,0181; 0,0892], por reamostragem *bootstrap* de 10.000 conjuntos de pares com reposição (semente 61208, percentis 2,5 e 97,5). Ele descreve a incerteza da diferença no subconjunto avaliável, sob reamostragem dos núcleos; não corrige a seleção dos 36 casos ausentes e não é evidência de superioridade pedagógica. Como os enunciados foram fixos, diferenças nos escores de clareza e alinhamento não medem melhoria do enunciado por um dos geradores.

### Primeiro e último item avaliado, por modelo

Cada célula conta os casos com escore ≥ 0,80 no critério, sobre todos os casos avaliados pelo respectivo modelo.

| Critério | Qwen: primeiro → último (n=100) | SmolLM3: primeiro → último (n=64) |
|---|---:|---:|
| Plausibilidade do conjunto | 0 → 0 | 0 → 0 |
| Gabarito único | 0 → 3 | 2 → 2 |
| Enunciado claro | 99 → 99 | 63 → 63 |
| Alinhamento | 100 → 100 | 64 → 64 |
| Sem ambiguidade | 58 → 65 | 43 → 43 |

Essa análise compara os extremos registrados; não identifica a melhor tentativa intermediária. O último item é o próprio primeiro quando o caso teve apenas uma avaliação. Não se pode isolar o efeito do reparo sem um braço separado sem reparo ou os históricos por rodada.

## Red flags e limites da evidência

O filtro do núcleo registrou nove red flags nos mesmos nove núcleos nos dois braços. Nas verificações determinísticas dos itens já montados, foram registrados zero alertas no primeiro e no último item dos 100 casos do Qwen e dos 64 do SmolLM3. Esses itens já tinham passado por triagem individual antes de chegar ao JEV. O contraste entre zero alertas nessa etapa e os escores baixos do JEV indica que as verificações observadas cobrem critérios diferentes. Não permite identificar falsos negativos, falsos positivos ou qual método está correto sem uma referência independente.

Este experimento observou uma etapa isolada do HAILA-CBQ. Como RAG e LLM que produziu o núcleo não foram executados novamente, o lote não mede recuperação do RAG nem qualidade atribuível a uma nova geração de núcleo. Também não fornece precisão, recall ou concordância com docentes, nem mede dificuldade ou discriminação com estudantes. O limiar de 0,80 é operacional e não deve ser interpretado como um ponto de corte validado pedagogicamente.

## Texto sugerido para o capítulo de resultados

> Em uma comparação com 100 núcleos fixos e até oito lotes de geração por núcleo e modelo, o Qwen reuniu distratores suficientes para encaminhar todos os casos ao avaliador JEV, enquanto o SmolLM3 encaminhou 64. O SmolLM3 apresentou menor tempo de geração registrado em 99 dos 100 pares, com medianas de 124,38 s e 286,50 s para SmolLM3 e Qwen, respectivamente. Nos 64 pares com uma primeira avaliação em ambos os braços, o SmolLM3 obteve maior escore médio de plausibilidade do conjunto de distratores (0,511 contra 0,458). Nenhuma questão foi aprovada pelo JEV segundo o limiar operacional de 0,80 em todos os critérios. Os resultados evidenciam diferenças entre as configurações quanto à capacidade de montar itens e ao tempo de geração, enquanto a qualidade semântica permanece uma questão para avaliação independente.

## Próxima análise recomendada

Antes de repetir a campanha, recuperar os JSONs por caso e por rodada para verificar por que o SmolLM3 não acumulou quatro candidatos em 36 casos e quais erros conceituais levaram às reprovações de plausibilidade nos itens montados. Uma revisão cega de uma amostra que inclua casos de alto e baixo escore automático permitiria examinar separadamente o núcleo, cada distrator e o conjunto. Os casos sem item montado devem permanecer contabilizados como falhas de geração; eventuais mudanças do protocolo devem ser testadas em nova rodada, preservando esta como resultado de referência.

### Proveniência dos arquivos analisados

- `itens.csv`: 200 registros, SHA-256 `614eeef65909d3e7bd4cec71588126e1b38ba86e48877dd63cafd0d8532d0956`.
- `resumo.json`: 100 entradas por modelo, SHA-256 `79f7b3fc1a0fa1ed10ff32b06a0352aacccd6dc5c06dc698eac837230e5e324a`.
- `HAILA_campanha_pareada.zip`: protocolo de execução e manifestos dos núcleos.
