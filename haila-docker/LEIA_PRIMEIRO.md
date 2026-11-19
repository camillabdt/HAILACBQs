# HAILA com Docker: escolha Qwen ou SmolLM3

Um comando inicia a configuração inteira. Não é necessário manter três terminais abertos. O front continua em http://127.0.0.1:4173/studio.html.

## O que este pacote faz

- SmolLM3: três serviços, frontend, backend e servidor llama.cpp CPU.
- Qwen: frontend e backend, sem carregar o servidor SmolLM3.
- O backend espera o servidor SmolLM3 responder ao healthcheck.
- Ao trocar de modelo, o script encerra o modo anterior, preservando os dados.
- O código, adapters e modelos são montados do projeto local. Não baixamos nem convertemos os modelos novamente.
- Banco, versões e resultados permanecem em ~/HAILA/runtime. O mesmo banco é usado nos dois modos para preservar o histórico. Diferencie as versões pela rastreabilidade.
- As chaves do arquivo .env são fornecidas somente ao backend em execução. Não entram nas imagens. O .env não é alterado por este pacote.
- O backend usa uma cópia do cliente CPU corrigida para aceitar BatchEncoding e para acessar o serviço interno smollm3. Os arquivos atuais do HAILA não são sobrescritos.

## Pré-requisitos

Docker Engine e Docker Compose plugin v2.24 ou posterior, com acesso ao daemon pelo usuário atual. Confira:

```bash
docker --version
docker compose version
docker info
```

Se Docker ainda não estiver instalado, siga o procedimento oficial para Ubuntu: https://docs.docker.com/engine/install/ubuntu/ . Não execute a instalação de drivers NVIDIA, pois esta configuração usa CPU.

A primeira construção exige Internet e espaço adicional para imagens e dependências. Usa torch CPU e compila a revisão fixada do llama.cpp. Pode levar vários minutos. Os comandos seguintes reutilizam as imagens quando os arquivos não mudam.

## Instalação

Baixe o ZIP e extraia na raiz do projeto:

```bash
cd ~/HAILA
unzip "$HOME/Downloads/HAILA_Docker.zip" -d .
python3 haila-docker/instalar.py
```

O instalador valida os caminhos e cria apenas `haila-docker/local.env`, com UID, GID e caminho do cache Hugging Face. Esse arquivo não contém a chave Groq. O código espera o front em frontend/server.py e frontend/public/studio.html, como na versão inspecionada. Os modelos já preparados precisam permanecer em seus caminhos atuais.

Antes da primeira execução Docker, pare com Ctrl+C os processos manuais do HAILA: front, backend e servidor SmolLM3. Isso libera portas e RAM. O script não mata processos automaticamente.

## Escolher SmolLM3

```bash
cd ~/HAILA
bash haila-docker/iniciar.sh smollm3
```

O comando constrói as imagens, inicia os serviços em segundo plano e aguarda os healthchecks. Depois abra:

http://127.0.0.1:4173/studio.html

## Trocar para Qwen

```bash
cd ~/HAILA
bash haila-docker/iniciar.sh qwen
```

O mesmo comando também faz a troca de volta: `bash haila-docker/iniciar.sh smollm3`.

A seleção acontece na inicialização, não em um botão novo na interface. A UI continua igual. O script mantém apenas um backend e desliga o servidor SmolLM3 no modo Qwen.

## Logs e encerramento

```bash
bash haila-docker/logs.sh
bash haila-docker/parar.sh
```

O comando de logs acompanha os serviços até Ctrl+C. Isso não encerra os containers. O comando parar.sh encerra os containers sem apagar modelos ou dados. Não é preciso usar `down -v`.

Se uma inicialização falhar, consulte os logs. O modo ativo fica em runtime/docker/modelo-ativo depois de uma inicialização bem-sucedida. Para inspecionar uma falha na primeira inicialização, use o modo correspondente explicitamente:

```bash
docker compose --project-name haila-local --project-directory "$PWD" --env-file haila-docker/local.env -f haila-docker/compose.yml -f haila-docker/compose.smollm3.yml logs --tail=80
```

## Comparação e recursos

A interface gera pelo mesmo pipeline do projeto local. Cada inicialização bem-sucedida também salva um registro em runtime/docker/sessao-*.json, com modelo selecionado, hashes do código e IDs das imagens. Não copia o .env nesse registro.

Qwen continua com o carregador Transformers original em CPU. SmolLM3 usa Q4_K_M mais LoRA F16 em llama.cpp. A comparação é entre essas configurações do HAILA, não entre modelos com quantização e runtime iguais. Também existe diferença no auditor semântico local. Registre essas condições na dissertação.

Mantenha as mesmas especificações nos dois modos e verifique, na rastreabilidade, as contribuições de modelo, regras e memória. Para isolar a geração de distratores, use os mesmos núcleos em teste separado. Não conclua superioridade a partir de uma questão de pilha.

Docker facilita iniciar e parar. Ele não aumenta a RAM. Há limites de 6 GiB para o servidor SmolLM3, 4 GiB para seu backend e 12 GiB para o backend Qwen. Esses são limites preventivos, não garantias de encaixe na memória. Feche aplicações pesadas. Se o container encerrar por falta de memória, não remova os limites sem investigar os logs.

## Estado de validação

Os dois modos foram validados com Docker Compose v2.39.4 (`config`). A interface e seu proxy `/api/health` passaram em teste local com um backend simulado. A normalização de tokens foi coberta por testes. O daemon Docker não está disponível no ambiente de preparação: as imagens e o fluxo real com pesos ainda precisam ser construídos e testados no computador da autora. Este pacote não declara uma geração Docker já concluída.

As imagens são geradas para CPU x86-64 com AVX2, compatível com o i5-1135G7 identificado. O llama.cpp está fixado na mesma revisão da conversão existente. O backend fixa bibliotecas principais, mas os IDs das imagens devem ser guardados para documentar o ambiente executado.

Fontes técnicas: https://docs.docker.com/compose/how-tos/startup-order/ e https://docs.docker.com/reference/compose-file/services/ .
