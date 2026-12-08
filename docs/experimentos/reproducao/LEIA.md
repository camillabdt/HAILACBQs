# HAILA-CBQ — reprodução da geração e das métricas

## 1. O que cada arquivo faz

- `HAILA_campanha_pareada.zip`: executor original `campanha.py`, launcher do piloto `executar.sh`, teste simulado `testar.py`, manifesto SHA-256 e os 100 núcleos congelados. Qwen e SmolLM3 recebem os mesmos núcleos.
- `HAILA_executar_100.sh`: launcher efetivamente usado na campanha completa. Exige que os seis casos do piloto tenham avaliação JEV registrada, mas aceita zero aprovações. Usa o mesmo `campanha.py`, sem alterar limiar ou orçamento.
- `HAILA_metricas_codigo_e_graficos.zip`: código da análise, CSV de entrada da campanha, tabelas e gráficos já calculados.
- `dados/HAILA_Fechamento_18nov2026.zip`: arquivo histórico separado, usado como entrada para métricas históricas. O protocolo abaixo reproduz a campanha pareada, não a geração retrospectiva desse banco.

## 2. Reproduzir a geração pareada

Pré-requisitos: checkout HAILA na revisão usada no experimento, Docker com a configuração de `haila-docker/iniciar.sh`, os dois modelos e adaptadores LoRA instalados, e JEV configurado no backend por credencial local. Este pacote não contém o checkout completo, imagens Docker, pesos nem credenciais. O limite foi de oito lotes por caso e o limiar JEV, 0,80. A comparação mantém o núcleo fixo; não reexecuta o RAG ou o LLM que o gerou.

Na máquina configurada, para uma repetição independente use um checkout de trabalho separado com a mesma configuração e uma pasta de resultados inicialmente vazia. Substitua /caminho/pacote pelo diretório deste LEIA:

```bash
cd ~/HAILA
unzip -n /caminho/pacote/HAILA_campanha_pareada.zip -d runtime
bash runtime/haila-pareado/executar.sh piloto
bash /caminho/pacote/HAILA_executar_100.sh --verificar
bash /caminho/pacote/HAILA_executar_100.sh
```

Os resultados são salvos em `runtime/haila-pareado/resultados/completo`. Se os registros originais estiverem presentes, a execução retoma e pula estados terminais. Os comandos são documentação; não é necessário executar o piloto nem a campanha para recalcular os resultados publicados.

## 3. Arquivar a configuração realmente usada

No checkout que rodou a campanha, execute somente a leitura abaixo. O script extrai dos JSONs por questão os hashes do executor, módulos e adaptadores, os nomes dos modelos, parâmetros permitidos e as versões resolvidas do JEV, quando disponíveis. Ele não chama modelos e não copia as questões nem a credencial.

```bash
cd ~/HAILA
python3 /caminho/pacote/exportar_protocolo.py \
  runtime/haila-pareado/resultados/completo > protocolo_executado.json
git rev-parse HEAD
git status --short
```

Guarde o commit e eventuais mudanças locais junto ao protocolo. Também preserve as revisões dos modelos base, os arquivos de configuração dos adaptadores, a versão/digest das imagens e o hardware. O CSV agregado não comprova essas versões sozinho; a proveniência vem dos JSONs e da máquina de origem. Se houver alterações locais, o SHA do commit sozinho não basta. A reprodução do protocolo não garante texto ou latência idênticos em hardware, dependências ou serviço JEV diferentes.

## 4. Recalcular as métricas existentes sem gerar de novo

A partir do diretório ao lado deste LEIA:

```bash
unzip -n HAILA_metricas_codigo_e_graficos.zip -d metricas
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r metricas/requirements.txt
python metricas/metricas.py metricas/itens.csv \
  dados/HAILA_Fechamento_18nov2026.zip metricas/resultados
```

As saídas já vêm prontas no ZIP de métricas. O LEIA interno descreve os denominadores e as métricas que não tiveram estimativa.
