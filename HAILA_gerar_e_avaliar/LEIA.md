# Gerar questões e depois avaliar

Objetivo: 100 questões Qwen e 100 Smol, separando montagem de aprovação. Não promete completar casos que o modelo não conseguir gerar.

Execute com campanhas anteriores encerradas:

bash HAILA_gerar_e_avaliar/executar.sh montar
bash HAILA_gerar_e_avaliar/executar.sh gerar

Somente depois de conferir 100 montadas por modelo:

bash HAILA_gerar_e_avaliar/executar.sh avaliar

Saída runtime/haila-questoes-100-v1. Originais preservados. Usa a primeira questão montada de cada registro original com JEV. Para os outros casos recupera candidatos das respostas brutas, pools e rejeições: remove apenas vazio, repetição textual normalizada e cópia literal normalizada do gabarito. Flags de qualidade não impedem montagem; devem entrar nas métricas. Não cria alternativas manualmente nem usa outro modelo para completar Smol. Reaproveitar candidatos rejeitados é mudança explícita de protocolo, portanto não comparar a taxa de aprovação deste banco com a da campanha original como se fossem a mesma execução.

Nos dados enviados, recuperação das respostas brutas contém quatro candidatos distintos em 20/36 casos. Não houve atestado semântico desses candidatos. Gerar chama o Smol somente nos casos ainda sem quatro opções, até quatro lotes novos por caso. Ao atingir orçamento sem completar, registra a pendência no resumo; não conta falhas como questões. Isso controla a demora: não inicia automaticamente nova sequência de 16 lotes. A avaliação é comando separado. O resumo não deve ser usado como certificação de qualidade.

Avaliar mantém julgamentos originais nos 164 itens existentes e chama JEV para os recém montados. Há datas/versões potencialmente distintas: conferir model_resolved antes de comparar métricas. Os 20 recuperados são remontados com ordem determinística pelo ID. Registro contém input_sha256, source_sha256, original_protocol, pool com origem, new_batches com resposta bruta, tokens/trace e tempo. configuracao_nova.json registra código/adaptador/executor; retomar com configuração diferente bloqueia. Não solicita nova LLM nem RAG: usa os mesmos núcleos congelados para comparar o componente SLM. Este banco não é nova execução de ponta a ponta da arquitetura.

O código foi validado offline com os 200 JSONs reais, preservação de hashes e montagem de 5 alternativas. Chamadas locais de Smol/JEV só serão executadas na máquina da usuária. As novas rejeições determinísticas e escores JEV ainda não foram produzidos pelo ChatGPT.

Se ocorrer erro técnico, launcher copia saída de volta. Não recrie Docker antes de verificar backup local. Em interrupção aguarde chamada ativa terminar antes de retomar. Não execute outras campanhas junto. Código é fornecido para revisão e commit pela usuária; nenhum push automático.
