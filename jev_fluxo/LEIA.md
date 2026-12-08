# Integração experimental JEV

O endpoint de geração escolhe o ExperimentOrchestrator já existente quando HAILA_JEV_REPAIR_ENABLED=1. O JEV avalia núcleo e candidatos; candidatos reprovados são retirados, e novos são gerados preservando os demais. Configuração proposta: limiar experimental 0,8 e até dois ciclos de reparo. O limiar não é validado como probabilidade de qualidade pedagógica.

Quando o JEV não aprova o núcleo, o experimento interrompe a geração para revisão: ainda não regenera o núcleo. Ao esgotar os reparos, registra falha e preserva os eventos; não garante que sempre entregará questão. JEV indisponível também pode impedir a execução. A avaliação automática final continua no modo configurado, normalmente shadow. Essa política altera a arquitetura experimental; separar das campanhas anteriores.

Instale com python3 jev_fluxo/instalar.py a partir de ~/HAILA. O instalador confere hashes de api.py e jev_repair_experiment.py, requer JEV já habilitado no compose e cria backup em runtime/jev-reparo-backups. Reinicie o Docker. O código foi compilado e a seleção de fluxo foi testada com substitutos; não foi testado com serviço JEV real nem com aplicação completa. Verifique JEV_STEM_CHECK e JEV_CANDIDATE_CHECK no histórico de nova solicitação. A existência desses registros, e não somente o status de configuração, confirma execução.

Para reverter, restaure api.py e compose.yml do backup indicado pelo instalador e reinicie o Docker. Não restaure arquivos de outro backup sem conferência.
