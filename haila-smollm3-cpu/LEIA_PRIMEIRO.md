# SmolLM3 com o LoRA HAILA em CPU

Este pacote prepara a execução dentro do HAILA no Intel i5-1135G7 com 15 GiB de RAM. O backend usa llama.cpp em CPU, modelo base Q4_K_M e o LoRA treinado convertido para GGUF F16. Não usa um modelo genérico no lugar do adapter, não repete treino e não exige NVIDIA.

## Antes de começar

- Pare o backend HAILA com Ctrl+C no terminal onde ele está rodando. Isso libera o Qwen da memória. Não execute os dois modelos simultaneamente para comparar latência.
- Feche aplicativos pesados. O último diagnóstico tinha 5,8 GiB disponíveis.
- A primeira preparação pede pelo menos 18 GiB de disco livres para downloads, ambiente de conversão e arquivos intermediários.
- A preparação baixa cerca de 6 GB de pesos do modelo base, além das dependências. Não há prazo fixo: depende da Internet e da compilação.
- O teste completo de inferência e velocidade ainda precisa ocorrer no computador da autora. Os testes feitos aqui verificam cliente, integridade do prompt, configuração e instalação.

## 1. Instalar e converter

Extraia este ZIP na pasta do projeto e execute:

```bash
cd ~/HAILA
unzip "$HOME/Downloads/HAILA_SmolLM3_CPU.zip" -d .
python3 haila-smollm3-cpu/preparar_cpu.py
```

Se faltar compilador, o script para com a instrução correspondente. Se o sistema não conseguir criar o ambiente Python, instale o suporte apropriado com `sudo apt install python3-venv`. O ambiente de conversão fica separado do `.venv` do HAILA. Não instale drivers NVIDIA.

A preparação preserva a configuração ativa. A revisão do modelo é `a07cc9a04f16550a088caea529712d1d335b0ac1`. A versão do llama.cpp também é fixada. O manifesto guarda hashes dos arquivos gerados e do LoRA original.

## 2. Iniciar o servidor local

Em um terminal:

```bash
cd ~/HAILA
bash haila-smollm3-cpu/iniciar_cpu.sh
```

Deixe esse terminal aberto. O servidor fica restrito a 127.0.0.1:8089, usa quatro threads e um contexto de 4.096 tokens. O log fica em `runtime/smollm3-cpu-server.log`.

## 3. Testar o modelo com o adapter

Em outro terminal, depois de o servidor terminar de carregar:

```bash
cd ~/HAILA
bash haila-smollm3-cpu/testar_cpu.sh
```

Esse teste usa o mesmo template de chat do treino, verifica se os tokens HF e GGUF coincidem e pede quatro distratores. O LoRA é aplicado explicitamente na requisição. O registro fica em `runtime/smollm3-cpu-smoke.json`. Se falhar, não ative: envie esse registro e o final do log. JSON válido não é aprovação semântica.

## 4. Ativar dentro do HAILA

Somente depois do teste:

```bash
cd ~/HAILA
python3 haila-smollm3-cpu/instalar_cpu.py --activate
make backend
```

Use a interface HAILA habitual. O RAG, a LLM do núcleo, os wrappers híbridos, os filtros estruturais e a persistência continuam no fluxo. A SLM de distratores passa a ser o SmolLM3 local. Cada geração registra engine, revisão, quantização, hashes e consumo de tokens.

A auditoria semântica local é experimental: usa o SmolLM3 base com escala zero no adapter de geração e registra essa condição. Ela não tem validação independente. Respostas fora do schema tornam a auditoria inconclusiva. O Qwen já usava seu próprio auditor, portanto comparar essas configurações não isola exclusivamente a qualidade intrínseca dos modelos.

## 5. Voltar ao Qwen

Pare o backend SmolLM3 com Ctrl+C. Pare o servidor llama.cpp também com Ctrl+C para liberar memória. Depois:

```bash
cd ~/HAILA
python3 haila-smollm3-cpu/instalar_cpu.py --restore-qwen
make backend
```

Os pesos e o carregador Qwen permanecem preservados. A alteração de modelo exige reiniciar o backend para descartar o cache de geradores.

## Comparação no HAILA

Primeiro gere uma mesma especificação com Qwen e com SmolLM3 para verificar funcionamento. Depois use uma lista fixa de especificações e salve, para cada configuração, as versões finais, alertas, número de tentativas, tempo, tokens e origem dos distratores. Mesmas especificações não garantem o mesmo núcleo da LLM. Uma comparação pareada dos distratores deve reutilizar os mesmos núcleos, em uma execução separada.

A comparação principal será entre configurações completas do HAILA: Qwen no carregador original e SmolLM3 Q4_K_M com LoRA F16 no llama.cpp. Essa diferença deve aparecer na metodologia. Para atribuir diferenças somente ao gerador, será necessário controlar também os núcleos, quantização e auditor. Não comparar latências com os dois modelos ocupando memória ao mesmo tempo.

## Limitações e testes

- Não fornecemos pesos base GGUF prontos neste ZIP. Eles são gerados localmente a partir da revisão exata, preservando a procedência.
- A quantização altera a precisão numérica e pode alterar respostas. Não presumimos equivalência ao NF4 do Kaggle.
- O limiar inicial de 4 GiB livres é preventivo e não garante ausência de falta de memória.
- Verificações de prompt, LoRA por requisição e instalador passaram em testes simulados. A conversão integral e a geração real deste modelo ainda precisam passar na máquina de destino.
- Para rodar testes sem carregar pesos: `python3 haila-smollm3-cpu/TESTES.py`.

Fontes técnicas consultadas em 18/11/2026:
- https://github.com/ggml-org/llama.cpp/blob/0a76757469ea94ad5f88d14e18cc7370b9931f99/conversion/llama.py
- https://github.com/ggml-org/llama.cpp/blob/0a76757469ea94ad5f88d14e18cc7370b9931f99/convert_lora_to_gguf.py
- https://github.com/ggml-org/llama.cpp/blob/0a76757469ea94ad5f88d14e18cc7370b9931f99/tools/server/README.md
