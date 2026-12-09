# Parser de candidatos SmolLM3 v2

1. Aguarde a campanha anterior terminar. Não execute duas campanhas ao mesmo tempo.
2. Extraia este ZIP em ~/HAILA.
3. python3 HAILA_smoll_parser_v2/testar.py
4. bash HAILA_smoll_parser_v2/executar.sh

Usa SmolLM3 já ativo. Não reinicia contêineres. Originais e continuação anterior intactos. Nova saída: runtime/haila-smollm3-parser-v2-extra16. Recomeça dos pools originais dos 36 casos sem JEV, não dos pools da campanha extra anterior. Até 16 lotes novos por caso, além dos oito originais. Custos desta execução são independentes e devem ser reportados com esse protocolo.

metodo.py altera somente generate_candidates na instância do experimento: aceita listas não vazias de strings, normaliza usando normalizar_distratores_parciais existente, elimina repetições e cópia exata do gabarito/itens evitados. Não corta arbitrariamente a lista em quatro: todos os candidatos passam pelos filtros originais do motor. A montagem usa quatro; o primeiro conjunto avaliado pelo JEV encerra o caso (avaliada_extra não é aprovação). Nenhum filtro semântico foi relaxado. Mudanças no original, adaptador ou ambiente ainda interrompem a execução.

Proveniência: parser_version lista-candidatos-v2, hash do patch e dos executores em protocol; protocolo original em continuation.original_protocol. Custos extras: batches[continuation.original_batches:]. Guarda resposta bruta e tokens como antes. O patch não modifica backend/haila nem Qwen. O novo parser não garante qualidade ou completar os 36 casos: repetição e baixa qualidade podem persistir.

Teste local executado sem modelos: seis strings incluindo duplicata e gabarito; lista parcial; itens evitados; tipos inválidos; registro de tokens. Integração com modelos e JEV será executada no computador da usuária. Não foi alegada aprovação pedagógica.

Ao final ou erro o launcher copia o estado do contêiner para o host. Não recrie o contêiner durante a campanha. Para retomar execute o mesmo launcher após resolver o erro, sem mudar os arquivos. Se usar Ctrl+C aguarde a chamada ativa terminar antes de retomar. Faça backup local antes de reiniciar Docker.
