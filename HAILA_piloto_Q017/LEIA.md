# Piloto somente Q017 — mesmo SmolLM3+LoRA

Execute com Smol ativo e sem outras campanhas:
bash HAILA_piloto_Q017/executar.sh

Lê runtime/haila-questoes-recuperadas-v3/smollm3/Q017.json e seu núcleo congelado. Não altera essa fonte ou as192 questões montadas. Salva runtime/haila-piloto-Q017-v1.

Duas chamadas no máximo, 192tokens cada. Solicita nomes de algoritmos da categoria sem fornecer nomes prontos ou copiar o enunciado no prompt. A categoria foi escolhida especificamente para Q017; este piloto não é implementação genérica para os oito casos. Usa o mesmo modelo+LoRA escala1, temperatura0.85/top_p0.95/penalidade repetição1.15. Mudanças explícitas de prompt e amostragem constituem protocolo novo; não misturar resultados como se fossem mesma configuração do experimento original.

Aplica chat template, valida tokenização e manifesto através de SmolCPU já instalado. Intercepta somente parâmetros de amostragem do request /completion na instância do piloto. Preserva os3 candidatos do pool original e exclui somente vazio/repetição textual/cópia literal do gabarito. Não certifica que todos sejam incorretos ou pertinentes. Não chama JEV. Se completar, salva questão para inspeção; não aplica automaticamente a outros casos. Saída bruta, prompts, tokens e duração são registrados em pilot_batches; hashes/modelo/LoRA/manifesto nos arquivos do piloto.

Testes sem inferência executados para leitura textual/JSON e chave normalizada; compilação Python e sintaxe Bash verificadas. Inferência real depende da execução no notebook. O sucesso não é garantido. Se falhar duas vezes, não amplia orçamento automaticamente. Não requer nova LLM, credenciais ou instalação. Requer backend original intacto e CPU llama.cpp ativa. Ctrl+C solicita SIGINT somente ao script desse piloto e copia checkpoint; chamada ativa do servidor pode levar algum tempo para terminar.
