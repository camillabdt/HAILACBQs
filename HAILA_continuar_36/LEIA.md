# Continuação dos casos SmolLM3 sem JEV

Extraia em ~/HAILA. Com SmolLM3 ativo e nenhuma outra campanha executando:

bash HAILA_continuar_36/executar.sh

Não altera os 200 arquivos originais. Seleciona todos os casos SmolLM3 sem judgments e com status orcamento_encerrado; nos dados recebidos são 36. Confere núcleos, código, adaptador, modelo, limiar e ambiente antes de gerar. Se detectar diferença, interrompe: envie a mensagem para analisar a mudança.

Mantém pool e rejeições, continua a numeração dos lotes para evitar repetir as primeiras sementes e permite até 16 lotes adicionais por caso. Ao montar quatro candidatos, avalia com o mesmo JEV e para nesse primeiro conjunto avaliado. Não relaxa filtros e não garante aprovação. Status avaliada_extra significa avaliada, não aprovada.

Saída: ~/HAILA/runtime/haila-smollm3-extra16. Cada JSON contém original_protocol, contagens iniciais e hash do original em continuation. Batches são cumulativos: para calcular custos extras, use apenas batches[continuation.original_batches:]. Judgments são novos; a campanha original desses casos não tinha judgments. Não misture custos/Pass Rate extras com o orçamento original de oito lotes.

Se houver erro técnico, resultados são copiados de volta pelo script; execute novamente após resolver a causa. Um Ctrl+C pode deixar uma chamada no servidor terminando: não retome enquanto a chamada estiver ativa. Não recrie o contêiner antes de conferir o backup local. Nenhum resultado desta continuação foi gerado pelo ChatGPT: o modelo e o JEV serão executados na sua máquina.

motor.py é uma cópia do executor disponível nesta conversa, com parada adicionada após a primeira avaliação JEV. continuar.py seleciona, copia, verifica a configuração e executa essa continuação. Requer o Python/backend e modelos já instalados no contêiner HAILA.
