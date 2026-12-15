# Arquitetura do HAILA 1.0

O Studio recebe a especificação pedagógica e a API valida a entrada. No fluxo padrão, o orquestrador recupera uma referência do acervo local, gera e salva o núcleo da questão, reúne quatro distratores e encaminha a questão montada à revisão docente.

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
