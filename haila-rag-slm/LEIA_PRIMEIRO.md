# SmolLM3 com e sem RAG: piloto de 10 núcleos

## Instalar e executar

Com o HAILA Docker usando SmolLM3, a campanha pausada e sem geração pelo front em paralelo:

```bash
cd ~/HAILA
unzip "$HOME/Downloads/HAILA_RAG_SLM_10_Casos.zip" -d .
python3 haila-rag-slm/instalar.py
bash haila-rag-slm/executar.sh --limit 3
```

O lançador usa as mesmas travas do experimento JEV anterior e da campanha de 100. É preciso ter TYPESAFE_API_KEY no ambiente do contêiner. Não muda HAILA_JEV_ENABLED da campanha. Não compartilhe a chave. Este teste faz chamadas ao JEV e usa a cota/custo da conta, mas não chama a Groq para gerar novos núcleos.

O instalador adiciona módulos e dados exclusivos do teste. Não modifica corpus original, API, geradores existentes, Compose, .env nem a campanha atual. Não exige reiniciar o backend. Inclui uma correção no auxiliar do teste anterior: importa o analisador determinístico do módulo correto e carrega a mesma adaptação CPU Docker usada pelo backend. O instalador aceita substituir a versão anterior conhecida com backup. Não inclui a correção da exportação do frontend, entregue no pacote JEV anterior.

O piloto imprime a pasta em runtime/rag-slm-tests. Para continuar ATÉ OS 10 CASOS na mesma pasta, copie o caminho impresso:

```bash
bash haila-rag-slm/executar.sh --resume runtime/rag-slm-tests/NOME_DA_PASTA --limit 10
```

Não execute sem --resume para continuar: isso cria outro experimento. Não interrompa docker exec, pois o processo no contêiner pode continuar. Se o relatório tiver RUNNING ou CLIENT_INTERRUPTED, o lançador pede inspeção antes de repetir. Falhas técnicas do JEV precisam de diagnóstico, sem tentativas ilimitadas. Resultados de falha permanecem salvos.

## Desenho

Os 10 núcleos são os mesmos casos SmolLM3 do ZIP comparativo fornecido. São questões geradas anteriormente e usadas no desenvolvimento, não um conjunto de teste independente. A generalização exige um conjunto novo separado.

1. Uma avaliação compartilhada do núcleo usa as red flags estruturais do HAILA e o JEV.
2. Núcleo com falha essencial ou avaliação JEV abaixo do limiar bloqueia os dois braços, com registro CORE_STRUCTURE ou CORE_REVIEW. Não regeneramos o núcleo para manter a comparação. Erro do serviço JEV não é falha de qualidade do núcleo.
3. O braço sem_rag chama DIRETAMENTE o SmolLM3 com seu prompt original.
4. O braço com_rag chama o mesmo SmolLM3 e acrescenta até duas referências conceituais. Usa o recuperador do HAILA, com consulta formada pelos metadados do objetivo, enunciado e gabarito. Examina até cinco referências e filtra cópias lexicais próximas antes de incluir duas.
5. Os dois braços usam filtros estruturais, avaliação JEV por candidato, até UMA rodada de reparo localizado e a mesma avaliação JEV final da questão.

A mudança entre braços é o contexto conceitual no prompt. Memória curada e regras de GERAÇÃO não participam, para isolar melhor o SLM. Os validadores determinísticos continuam ativos. O gerador preserva os aceitos e exclui os rejeitados. Cada geração usa o limite de 2048 tokens de entrada e os parâmetros já configurados do SmolLM3.

No braço RAG, se as duas referências não couberem, tenta uma. Se nenhuma couber, registra falha sem cortar o núcleo, sem truncar silenciosamente documentos e sem fingir que houve RAG quando não houve. Registra conteúdo, IDs, pontuação e hash do prompt. O sistema usa a checagem HF/GGUF já existente. A condição sem RAG conserva o prompt original.

A ordem alterna entre casos: no primeiro sem/com, no segundo com/sem. Os braços rodam em processos separados e bancos separados. O llama.cpp já está em execução. Cache do sistema e efeitos de ordem ainda podem existir. Os seeds seguem os ordinais de amostra do carregador atual (42,43,...), mas os candidatos e o número de tentativas podem divergir.

O limiar JEV 0,8 e uma rodada são escolhas EXPERIMENTAIS sem calibração docente. Pode fixar outros valores antes de iniciar:

```bash
bash haila-rag-slm/executar.sh --limit 3 --threshold 0.85 --max-repairs 1
```

Ao retomar, repita os valores escolhidos. Mudanças na configuração ou código interrompem a retomada para não misturar condições.

## Relatórios

Na pasta impressa:

- `policy.json`: configuração e hashes usados no experimento.
- `P01/core.json` até `P10/core.json`: avaliação compartilhada do núcleo.
- `Pxx/sem_rag.json` e `Pxx/com_rag.json`: histórico, respostas brutas, contexto, tokens, chamadas e resultados.
- `Pxx/*.sqlite3`: bancos separados por braço.
- `resumo.json`: estados, conclusão, passagem pelos critérios JEV e tempos.
- `avaliacao_cega.csv`: formulário para revisão das questões concluídas, sem o rótulo da condição.
- `chave_avaliacao_manter_separada.json`: correspondência com cada braço. Mantenha separado de quem avaliar.

O denominador planejado é 10 por condição. Falhas e núcleos bloqueados permanecem nos resultados. Após o piloto de 3, os sete seguintes ficam PENDING. Não compare apenas as questões que passaram, descartando as falhas. Não chame taxa de passagem no JEV de taxa de qualidade docente.

O tempo do braço inclui carga do cliente do modelo, geração, recuperação (quando aplicável), avaliações e reparos. O resumo também soma a duração compartilhada da avaliação do núcleo para estimar o custo por fluxo. RAG e geração remota ORIGINAL do núcleo ficam fora dessa medida, pois reutilizamos os núcleos. O tempo total real da campanha não é a soma dos tempos que incluem o núcleo compartilhado duas vezes.

`final_jev_all_criteria_pass` significa somente passagem por todos os critérios automáticos. QUALITY_SUMMARY mantém os avisos determinísticos. Mesmo uma questão que passa no JEV pode ter alertas e problemas não detectados. Avaliar novamente com o mesmo JEV do reparo não constitui confirmação independente.

### Rubrica humana

Preencha o CSV sem consultar a condição. Para núcleo correto e resposta única, use sim/não. Para plausibilidade e diversidade, use 0 (inadequada), 1 (parcial, requer revisão) ou 2 (adequada nesta leitura). Registre o exemplo concreto que justifica a decisão. Não preenchemos notas humanas automaticamente. Uma leitura pelo assistente é análise exploratória e deve ser identificada como tal. Avaliação docente é uma evidência separada. Não mede dificuldade ou discriminação psicométrica sem respostas de estudantes.

## Auditoria disponível

AUDITORIA.md e auditoria_sobreposicao.json documentam a inspeção dos 136 registros RAG e dos 738/20 exemplos de treino/validação. Sem IDs ou textos integrais normalizados idênticos, com as limitações da triagem lexical explicitadas. Os dados congelados usados no teste ficam no próprio pacote.

## Limites de validação deste pacote

Os testes locais usam tokenizador, modelo e serviço JEV simulados. Verificam recuperação nos 10 casos, preservação do núcleo, limite de contexto, registros de fontes e política igual nos braços. Não executamos os pesos reais nem chamadas JEV reais neste ambiente. O piloto na sua máquina é necessário antes de afirmar melhora ou redução de tempo.
