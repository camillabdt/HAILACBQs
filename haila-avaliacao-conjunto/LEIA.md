Verifica se o gabarito responde a todas as partes do comando e se somente ele é defensável entre as cinco alternativas. Se o juiz reprovar o conjunto sem apontar qual alternativa é responsável, o conjunto é sinalizado para revisão e nunca marcado verified=true.

Limitação: JEV é probabilístico e pode errar. A implementação não certifica resposta única e não garante geração final. Os testes são simulados, não substituem teste com os modelos reais. Questões com alertas não devem ser consideradas aprovadas.

A versão anterior já usa recuperação por LLM quando a geração de SLM não reúne candidatos. Para comparação de modelos, registre se o fallback foi tentado e verifique os artefatos JEV_FALLBACK_BATCH e DISTRACTOR_BATCH; candidatos podem ter origem diferente. Não atribua questão híbrida apenas ao SLM nem misture resultados de versões diferentes.
