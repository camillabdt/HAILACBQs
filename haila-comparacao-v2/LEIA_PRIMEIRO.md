# Comparação HAILA Qwen × SmolLM3 — protocolo v2

## Instalar e testar
Na raiz do projeto, após extrair este pacote:

```bash
python3 haila-comparacao-v2/testes.py
python3 haila-comparacao-v2/teste_fluxo_simulado.py
python3 haila-comparacao-v2/instalar.py
bash haila-docker/iniciar.sh smollm3
python3 -u comparar_slms_100_v2.py smollm3 --limite 3
```

Depois de examinar os três casos novos, continuar até 100:

```bash
python3 -u comparar_slms_100_v2.py smollm3
```

Quando terminar esse braço, trocar o modelo e executar o mesmo piloto:

```bash
bash haila-docker/iniciar.sh qwen
python3 -u comparar_slms_100_v2.py qwen --limite 3
python3 -u comparar_slms_100_v2.py qwen
```

Não troque o modelo enquanto uma campanha estiver gerando. Não execute simultaneamente pelo front. O executor roda no terminal do host e depende de Docker e do script existente `experimento_100_haila_jev_pareado.py`. Não precisa de torch no Python do host. Manter o computador ligado, sem suspensão e o terminal da campanha aberto. Ctrl+C interrompe o executor, mas uma geração já enviada pode continuar no backend: a retomada consulta o estado antes de gerar novamente.

## Política experimental
- 100 especificações para cada configuração (200 resultados possíveis, incluindo falhas). Não se substituem casos malsucedidos até obter 100 sucessos.
- O gerador original fornece 12 objetivos distintos repetidos ao longo dos 100 casos. Portanto, não são 100 objetivos curriculares independentes. A matriz pedagógica é congelada e compartilhada.
- Núcleos da LLM são gerados novamente para cada braço. A comparação é entre configurações completas do HAILA; não é comparação isolada e pareada de distratores sob o mesmo enunciado.
- Memória e regras permanecem como configuradas, com verificação da mesma política nos dois braços. Questões servidas apenas pela memória não são atribuídas à geração do SLM.
- Qwen CPU FP32 e SmolLM3 Q4_K_M + LoRA F16 são configurações diferentes, inclusive em quantização, tamanho e geração. Latência não isola efeito da arquitetura do modelo.
- JEV e auditor semântico local ficam desligados igualmente nas duas configurações, pelo Compose. Isso é uma ablação explícita, não calibração do auditor. O auditor antigo continua disponível fora dessa política, mas não deve certificar a campanha.
- Os filtros estruturais continuam ativos. Cada questão recebe aviso `auditoria_semantica_nao_executada`. Isso não é um defeito novo do texto nem uma rejeição de conteúdo: reportar separadamente das red flags sobre o item.
- JSON/estrutura e conclusão não comprovam plausibilidade, unicidade semântica ou correção do gabarito. A avaliação semântica comum, humana ou validada, ainda é etapa separada e pendente. Não há vencedor demonstrado.
- Piloto v1 preservado como diagnóstico. Casos já inspecionados foram usados para desenvolver a integração; a v2 reutiliza essas especificações, não constitui teste independente dessa etapa de desenvolvimento.

## Correções
1. SmolLM3 mantém ordinal de amostra por núcleo na instância. Primeira geração sem exclusões pode ser greedy; reposições e chamadas posteriores avançam para amostragem. Não modifica o template treinado. Não garante candidatos novos ou qualidade.
2. Erros de lote transportam proveniência, resposta bruta, tokens e razões de rejeição até `DISTRACTOR_BATCH_ERROR`.
3. Aviso explícito quando auditor semântico está desligado/indisponível.
4. Executor v2 tem pasta própria, bloqueio contra execução concorrente, matriz congelada, hashes de código/corpus/configuração, ambiente selecionado sem segredos e histórico completo por caso. Falhas terminais por pool insuficiente permitem avançar; erros técnicos/429 pausam.
5. Antes de repetir um POST após interrupção, consulta histórico. Caso terminal é recuperado sem nova geração; caso não terminal com tentativa anterior exige inspeção. Evita presumir que timeout cancela execução no backend.

## Saídas e métricas
`evaluation/results/comparacao-slms-100-v2/{smollm3,qwen}/Q001.json` etc. Mantém históricos, alternativas, eventos, alertas, respostas brutas quando disponíveis, tentativas e tempos. `configuracao.json` congela hashes e política. `.env`, chaves, modelos e banco não são exportados.

A análise posterior deve incluir cobertura das especificações, falhas por etapa, estrutura, duplicação, alertas por questão, fontes dos candidatos e custos/tempos com indicação de dados ausentes. Deduplicar aliases `DISTRACTOR_SEMANTIC_GATE`/`DISTRACTOR_QUALITY_GATE`, e não somar tokenização de artefatos de checkpoint como se fosse nova inferência. Não confundir os 12 objetivos planejados com cobertura curricular validada. Tempos recuperados após interrupção não equivalem ao tempo completo da geração. Preservar tentativas e não calcular latência a partir apenas do último POST de retomada.

## Segurança da instalação e validação
Instalador verifica SHA256 das duas versões recebidas e recusa arquivos locais desconhecidos antes de escrever. Backup em `runtime/comparacao-v2-backups/`. Não toca no `.env`, pesos, banco nem resultados v1. Copia um executor novo; não substitui o v1. Não altera Qwen/generator/hybrid.

Testado aqui: 7 testes de regressão com doubles e simulações de instalação idempotente, proteção de edição local, falha terminal, continuação, retomada e recuperação de resposta perdida. Sem inferência real de modelos ou Docker nesta validação. O piloto na máquina da usuária ainda é necessário.

Para restaurar, use somente os arquivos correspondentes do backup indicado pelo instalador e reinicie os serviços. Resultados não devem ser removidos nem misturados após mudança de protocolo.
