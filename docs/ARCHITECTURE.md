# Arquitetura do HAILA 1.0

O Studio recebe a especificação pedagógica e a API valida a entrada. No fluxo padrão, o orquestrador recupera uma referência do acervo local, gera e salva o núcleo da questão, reúne quatro distratores e encaminha a questão montada à revisão docente.

## Arquitetura do software

O HAILA usa uma arquitetura cliente-servidor. O backend é um monólito modular em camadas. A API e o executor local usam o mesmo ponto de execução para carregar os componentes e chamar o orquestrador, incluindo o JEV quando configurado.

```mermaid
flowchart TD
    S["Studio"] --> A["API HTTP"]
    A --> O["Backend · orquestração"]
    C["Executor local"] --> O
    O --> M["RAG, LLM, SLM e avaliação"]
    O --> P["Repositório SQLite"]
```

| Componente | Recebe | Entrega |
|---|---|---|
| RAG | Especificação pedagógica | Referência identificada e texto recuperado |
| LLM | Especificação, referência e feedback | Núcleo da questão e proveniência do modelo |
| SLM | Núcleo, feedback e textos a evitar | Candidatos a distrator e proveniência da geração |
| Red flags finais | Questão montada, especificação e referência | Alertas determinísticos e proveniência |
| JEV opcional | Questão montada, especificação e referência | Avaliação semântica e proveniência |

## Percurso da questão

```mermaid
flowchart TD
    S["Studio e API"] --> R["RAG · recupera uma referência"]
    R --> L["LLM · gera e registra o núcleo"]
    L --> D["SLM · propõe distratores"]
    D --> F{"Quatro distratores válidos?"}
    F -->|Faltam candidatos| D
    F -->|Conjunto completo| M["Montagem e validação estrutural"]
    M --> Q["Red flags finais"]
    Q --> H["Studio · revisão docente"]
    Q -.-> J["JEV · avaliação opcional"]
    J -.-> H
```

## Geração e retomada

O núcleo contém o enunciado, o gabarito e a explicação. A validação inicial registra alertas do núcleo e barra a montagem quando faltam campos essenciais. Um núcleo válido é salvo como checkpoint.

O SLM local propõe distratores em lotes. O orquestrador filtra candidatos inadequados ou duplicados, preserva os candidatos aproveitáveis e tenta completar o conjunto dentro do orçamento configurado. A montagem usa um gabarito e quatro distratores. Uma estrutura inválida interrompe a geração. Falhas transitórias de provedores permitem retomar a solicitação com os checkpoints já salvos.

## Qualidade e decisão docente

As verificações estruturais e a triagem de candidatos atuam durante a geração. Após a montagem, as red flags finais são registradas como alertas consultáveis no Studio. O JEV, se configurado, registra uma avaliação semântica da questão montada. O Júri é outro recurso opcional, acionado sob demanda no Studio. O professor registra seu parecer sobre uma versão da questão.

## Rastreabilidade e experimentos

A persistência registra solicitações, versões, referências, checkpoints, tentativas, artefatos, alertas e pareceres. O percurso acima descreve o fluxo incremental padrão do Studio. O executor legado e os experimentos podem aplicar outras políticas de bloqueio e reparo. As condições experimentais e os critérios de comparação estão em [evaluation/EXPERIMENT.md](../evaluation/EXPERIMENT.md).

### Um caso observado na campanha

O item **HAILA-DISS-007**, de redes sem fio, ilustra o reaproveitamento do núcleo. O registro mostra uma tentativa de núcleo, dois lotes de SLM, sete candidatos gerados e uma rejeição estrutural. A questão montada teve zero red flags finais. O JEV registrou 0,37 para plausibilidade dos distratores.

```mermaid
flowchart TD
    A["Redes sem fio · referência Wi-Fi"] --> B["Núcleo · uma tentativa"]
    B --> C["SLM · dois lotes e sete candidatos"]
    C --> D["Triagem · uma rejeição estrutural"]
    D --> E["Questão montada"]
    E --> F["Red flags finais · zero"]
    E --> G["JEV · plausibilidade 0,37"]
```

Fonte: [tabela da campanha por questão](metricas/campanha/tabela_mestra_corrigida.csv).

## Executar pelo terminal e exportar a trilha

Com o mesmo ambiente usado para iniciar a API, execute a partir da raiz do repositório:

```bash
PYTHONPATH=backend .venv/bin/python -m haila.cli \
  --objeto 'Filas e pilhas' \
  --objetivo 'Selecionar estruturas de dados para processamento em ordem de chegada' \
  --historico --saida runtime/piloto-haila.json
```

O teste de paridade usa a mesma especificação na API e no executor local, com componentes simulados. Ele compara os estados, os tipos de artefato e os alertas registrados. O executor de ablação C1–C3 mantém seu protocolo próprio, que omite componentes conforme a condição.

## Piloto com a API do Studio

Com a API configurada e em execução, o comando a seguir envia uma solicitação pelos mesmos endpoints do Studio e salva a especificação, a configuração pública da API, o ID, a questão e o histórico disponível.

```bash
.venv/bin/python scripts/piloto_operacional.py --saida runtime/piloto-operacional.json
```

Se o provedor interromper uma tentativa, rode o mesmo comando com `--retomar` para usar a solicitação já registrada. Após corrigir uma configuração apontada pelo diagnóstico, `--retomar` também reaproveita o arquivo de saída anterior. Uma execução independente usa um arquivo de saída novo.

## Piloto de arquitetura com banco de distratores

O piloto de reparo localizado parte de um núcleo congelado e uma questão já montada. A integração com a API e o preenchimento automático do banco são etapas seguintes. Neste piloto, o banco de reserva contém candidatos preparados manualmente para anomalias de isolamento.

```mermaid
flowchart TD
    A["Núcleo aprovado na pré-validação"] --> B["Montar com distratores iniciais"]
    B --> C{"Red flags determinísticas?"}
    C -->|Não| D["JEV · questão e cada distrator"]
    C -->|Defeito estrutural| E["Buscar substituto no banco"]
    D -->|Todos os critérios aprovados| F["Questão aprovada pelo JEV"]
    D -->|Distrator reprovado| E
    D -->|Critério do núcleo reprovado| G["Encaminhar núcleo para revisão"]
    E -->|Candidato disponível| C
    E -->|Banco esgotado| H["Registrar esgotamento do banco"]
```

Cada intervenção troca uma alternativa e preserva o enunciado, a explicação, o gabarito e a posição das demais. O executor aplica a pré-validação à nova montagem antes de consultar o JEV e registra os 17 critérios no limiar de 0,80. Se o coletivo reprovar sem um distrator individual reprovado, o executor registra esse desfecho para inspeção. Na proposta de integração, o SLM gera uma substituição quando o banco não oferece candidato adequado, e o LLM revisa o núcleo quando o problema pertence ao enunciado ou ao gabarito.
