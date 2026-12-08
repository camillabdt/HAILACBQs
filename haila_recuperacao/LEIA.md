# Recuperação de distratores

Quando o SLM não obtiver progresso, o fluxo solicita até dois lotes adicionais ao modelo Groq configurado. Cada candidato passa pelos mesmos filtros e pela mesma auditoria configurada. As chamadas e a origem fallback_llm são guardadas em DISTRACTOR_BATCH. A proveniência agregada ainda pode mostrar o SLM principal: consulte os lotes para atribuir os candidatos corretamente. Não misture resultados anteriores e posteriores sem registrar a mudança experimental.

É necessário GROQ_API_KEY e acesso ao serviço. O modelo é HAILA_FALLBACK_MODEL ou HAILA_STEM_MODEL. Pode haver custo e latência adicionais. Se a API falhar ou todos os candidatos forem rejeitados, o processo ainda pode terminar sem questão; não há como garantir quatro alternativas corretas.

Instalação: extraia a pasta em ~/HAILA e execute a partir de ~/HAILA: python3 haila_recuperacao/instalar.py. O instalador confere o hash do código recebido, cria backup e não altera arquivos diferentes. Depois reinicie o Docker ou backend e gere uma nova solicitação. A solicitação anterior em estado terminal não é reaberta.

Verificação realizada: compilação Python dos arquivos. Integração com o projeto completo, Docker, API real e avaliação semântica não foram testadas neste ambiente. A regra de similaridade não foi alterada: mudanças de símbolo precisam de validação específica antes de alterar o filtro.
