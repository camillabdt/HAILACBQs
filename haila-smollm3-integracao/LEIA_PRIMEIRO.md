# SmolLM3 v3 no HAILA — integração experimental

O pacote contém o adapter v3 treinado, tokenizer, prompt e revisão exata do modelo base. Não é necessário treinar novamente nem copiar arquivos do Kaggle. O modelo base (~6 GB de download) é baixado pelo Transformers no primeiro carregamento.

## Instalar e testar

1. Pare o backend atual com Ctrl+C no terminal em que make backend está rodando. Isso libera a RAM do Qwen. Não use kill indiscriminado na porta 8000.
2. Descompacte este ZIP dentro de ~/HAILA. A pasta haila-smollm3-integracao deve ficar nesse diretório.
3. Execute:

```bash
cd ~/HAILA
python3 haila-smollm3-integracao/instalar.py
bash haila-smollm3-integracao/testar.sh
```

A instalação inicial mantém a seleção do Qwen no .env. O teste imprime o device e verifica memória sem carregar os pesos. Em CPU FP32, o carregador exige conservadoramente 14 GiB disponíveis; em CUDA FP16, 8 GiB livres. Se faltar memória, o carregamento é bloqueado. Não desative essa proteção apenas para forçar o teste. Um computador com 8 GB de RAM total não comporta este carregamento CPU.

4. Se o teste de recursos passar, instale as dependências no MESMO ambiente do backend, preservando a instalação atual do PyTorch:

```bash
.venv/bin/python -m pip install 'transformers==4.56.2' 'peft==0.17.1' 'accelerate==1.10.1'
bash haila-smollm3-integracao/testar.sh --generate
```

Não instale bitsandbytes para este teste local: o código usa FP32 em CPU ou FP16 em GPU, sem NF4. A avaliação Kaggle usou NF4, portanto diferenças numéricas e de desempenho precisam ser registradas. O teste local não chama Groq ou Jev; ele gera uma resposta curta para verificar carregamento. JSON válido não comprova qualidade semântica.

5. Se o carregamento e a geração concluírem, ative e inicie:

```bash
python3 haila-smollm3-integracao/instalar.py --activate
make backend
```

Em outro terminal:

```bash
cd ~/HAILA
make frontend
```

Gere uma questão curta no HAILA, por exemplo sobre filas FIFO. Confira o rastreamento para distinguir os candidatos vindos do SmolLM3 daqueles vindos da memória curada ou das regras. As regras, memória e os filtros existentes do HAILA continuam ativos. Eles não garantem detectar toda alternativa semanticamente correta.

## O que o carregador faz

- Usa HAILA_SLM_BACKEND=smollm3 e a revisão a07cc9a04f16550a088caea529712d1d335b0ac1 do SmolLM3-3B.
- Preserva o Qwen e seu adapter.
- Usa exatamente o system, prompt e template /no_think do experimento v3; não injeta feedback no texto do prompt.
- Não trunca enunciados. O limite de entrada padrão é 2048 tokens e o de saída é 768.
- Primeira amostra gulosa; tentativas seguintes com amostragem, até três por padrão, configuráveis por HAILA_SMOLLM3_MAX_AMOSTRAS. Registra essa diferença em relação ao experimento guloso do Kaggle.
- Rejeita JSON fora do contrato, cópias normalizadas do gabarito, candidatos já rejeitados e repetições. Encaminha os candidatos restantes aos filtros existentes. Pode retornar pool insuficiente: isso é rejeição de qualidade, não motivo para inventar alternativas nem forçar aprovação.
- Mantém rastros de respostas, tokens, tentativas, tempo e possível truncamento.
- Não funde o adapter nos pesos base, para evitar pico adicional de RAM na fusão.

## Backup e retorno

Cada execução que modifica arquivos imprime um diretório de backup e o comando exato de rollback. O rollback verifica se os arquivos foram alterados depois, para não sobrescrever trabalho posterior. Os backups do .env ficam em pasta privada no runtime; não compartilhe esses arquivos.

Para apenas voltar ao Qwen, restaure no .env as três configurações que usava antes (estão no backup). Depois reinicie o backend. Não rode dois backends simultaneamente na porta 8000.

## Verificação realizada na preparação

Sintaxe, patches ancorados, instalação idempotente, rollback, seleção dos backends, contrato de candidatos e igualdade do prompt com o experimento v3 foram verificados sem carregar o modelo real. A geração real e o uso de memória precisam ser confirmados no seu computador.

Referências técnicas:
https://huggingface.co/docs/peft/v0.17.0/en/package_reference/peft_model
https://huggingface.co/HuggingFaceTB/SmolLM3-3B/raw/main/chat_template.jinja
