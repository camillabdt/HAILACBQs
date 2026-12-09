# Somente oito questões pendentes — SmolLM3+LoRA

bash HAILA_gerar_8/executar.sh

Entrada runtime/haila-questoes-recuperadas-v3; saída nova runtime/haila-banco-200-v4. Preserva192 questões montadas e só tenta completarQ008,Q017,Q020,Q040,Q068,Q070,Q086,Q100. Não incorpora automaticamente o pilotoQ017 anterior: ele apresentou equivalência textual/semântica.

Usa mesmoSmol+LoRA escala1, dois pedidos no máximo por caso,320tokens/call. Prompt por categoria escolhido a partir dos núcleos, sem nomes de alternativas fornecidos pelo assistente. Maior diversidade de amostragem(.85/.95/1.15). Chattemplate/tokenização/GGUF/LoRA verificados pelo cliente instalado. Não chamaJEV, não pede novaLLM ouRAG e não muda núcleo congelado. Copia somente arquivos de origem ausentes na saída; retomada não regenera questões completas. Configuração e hashes bloqueiam mistura de versões.

A seleção aceita texto distinto normalizado, impede cópia literal do gabarito e trata aliases conhecidosBFS/DFS. Não confundir com equivalência semântica geral. Nomes inventados, opções equivalentes e múltiplas corretas podem persistir: serão problemas das saídas a avaliar. Não há aprovação implícita. Reaproveita pools atuais; não garante qualidade, sucesso ou atingir100. Não preenche artificialmente com respostas manuais, repetições ou alternativas de outro modelo. Dois pedidos esgotados sem quatro candidatos ficam pendentes.

A estratégia por categoria é uma intervenção adicional para8casos, não o mesmo protocolo do experimento original com8lotes. Registrar isso na dissertação e separar os resultados originais de cobertura e custo. Alguns núcleos restringem muito o espaço de respostas(ex.:classificação binária funcional/nãofuncional), o que também limita a plausibilidade de4distratores; não mudar esses enunciados em silêncio.

Saídas: category_batches(prompt,raw,trace,tokens,tempo,parâmetros); protocolo_8(modelo/manifesto/LoRA/hashes); origem_8(hashes200fontes); resumo_8(contagem real); banco_questoes(todas montadas comIDs). A criação de banco_questoes não significa100+100: conferir resumo.

Testes offline de parsing, aliases eIDs; sintaxePython/Bash verificada. Nenhuma inferência executada no ambienteChatGPT. A inferência será no computador da usuária. Não executar duas campanhas ao mesmo tempo. Ctrl+C sinaliza somente este processo e copia checkpoints; servidor pode terminar chamada em curso.
