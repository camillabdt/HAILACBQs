# Recuperação e avaliação das questões

Executar em ~/HAILA: python3 CAMINHO_DA_PASTA/instalar.py. Reiniciar o Docker com bash haila-docker/iniciar.sh smollm3 e atualizar o navegador.

O front consulta a mesma solicitação após perda da resposta HTTP, sem reenviar a geração. Após 15 minutos, o estado fica pendente para consulta posterior. A ID não é apagada se o backend estiver temporariamente indisponível.

Após uma rejeição pelo JEV, tenta-se uma vez complementar candidatos usando a LLM remota já configurada; a origem e o consumo são registrados em JEV_FALLBACK_BATCH. A geração ainda usa SLM, mas resultados com recuperação remota não são uma avaliação isolada do SLM. Os novos candidatos passam por regras e JEV. O critério de correção foi esclarecido para alternativas parcialmente verdadeiras. Julgamento automático é falível. Se os reparos acabarem, a questão continua disponível com alertas e verified=false para revisão. Nenhuma garantia de resposta correta ou de geração completa.

Testes locais: python3 testar.py (requer Node e Python). Simula recuperação de conexão e avaliação JEV; não inclui Docker nem chamadas reais a modelos.
