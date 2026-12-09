# Completar questões ausentes — geração antes da avaliação

Extraia em ~/HAILA, mantenha SmolLM3 CPU/LoRA ativo e encerre outras campanhas.

python3 HAILA_completar_11/testar.py
bash HAILA_completar_11/executar.sh

Entrada: runtime/haila-questoes-100-v1 com os 200 registros (100 Qwen montados, 89 Smol montados, 11 pendentes no diagnóstico enviado). Nova saída: runtime/haila-questoes-100-complemento-v2. Copia todos os JSONs existentes; não altera questões montadas. Usa os núcleos congelados com conferência SHA256. Recomeça exatamente do pool atual, não reexecuta as primeiras quatro tentativas.

Pede uma alternativa nova por chamada, exibindo núcleo, gabarito, explicação e alternativas usadas. Mesmo SmolLM3+LoRA; nenhuma alternativa preenchida manualmente ou por outro modelo. Limite 320 tokens/chamada, até seis chamadas novas por caso. Semente/ordinal >=1001. Prompt novo e orçamento novo constituem mudança de protocolo registrada. Isso pode melhorar variedade, mas não garante completar todos os casos ou produzir alternativas boas. Não aumenta automaticamente o orçamento. Na hipótese de não completar, resumo informa os IDs pendentes.

Não chama JEV nem aplica filtros semânticos bloqueantes. Preserva julgamento original como histórico de questões já existentes; não é nova avaliação homogênea do banco. A qualidade das 200 deve ser avaliada separadamente depois do fechamento. Exclui apenas candidato vazio, repetição textual normalizada e cópia literal normalizada do gabarito. Questões podem conter alternativas absurdas/equivalentes, que são problemas a medir, não esconder. Isso é banco de saídas para avaliação, não banco certificado para uso pedagógico.

Arquivos: supplement_batches contém mensagens exatas, hash de prompt, saída bruta, trace/tokens, segundos e candidatos aceitos/excluídos. configuracao_complemento contém hashes de código/adaptador/executor, limite e modelo. origem_complemento contém hashes dos 200 registros copiados. resumo_complemento contém contagens. Quando ambos chegam a 100, banco_200.json é exportado. Não somar custos de rastros preservados duas vezes. Campo completion_protocol identifica os itens completados pelo novo protocolo.

Teste de lógica sem modelos incluído e executado: parsing; exclusão de repetidos/gabarito; montagem; cópia byte a byte de 200 registros simulados e retomada. Inferência real não foi executada neste ambiente; será no notebook. Nenhuma aprovação ou resultado novo é alegado.

Trava comum com campanha anterior do fluxo; confere processos antigos no contêiner. Ctrl+C solicita encerramento do processo específico antes de copiar checkpoints; não reinicie contêiner antes de conferir backup. Em falha repita o mesmo comando após resolver causa, sem alterar configuração. A chamada ativa do llama.cpp pode terminar após o cliente interromper: aguarde o servidor ficar livre antes de retomar.
