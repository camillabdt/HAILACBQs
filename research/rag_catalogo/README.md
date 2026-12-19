# Piloto: RAG2 contrastivo com catálogo tipado

Condição nova e exploratória: não modifica C2 nem o piloto híbrido. Reusa seus
dois núcleos e referências RAG2 híbridas congeladas. Acrescenta sete conceitos
de anomalias com definições parafraseadas de PostgreSQL 18 (13.2) e Berenson et
al. (SIGMOD 1995). O SLM continua gerando quatro rótulos; o catálogo restringe
o vocabulário, não preenche automaticamente opções. Rótulos desconhecidos,
sinônimos do gabarito e conceitos duplicados bloqueiam antes da validação
global; a correção e plausibilidade continuam verificadas por Jev. 
Não é um banco geral de distratores nem prova de qualidade pedagógica.
Rótulos traduzidos/aliases foram escolhidos para o piloto e devem ser revisados
antes de reutilização. Não serve para enunciados de cálculo ou outros domínios.
O catálogo não garante quatro distratores plausíveis; orçamento fixo de 3 lotes,
sem fallback. O limiar continua 0,80. Esta condição combina evidência adicional,
prompt e restrição; não isola o efeito de cada componente.
Saída: runtime/rag-catalogo/isolamento-v1.

Na raiz HAILA-1.0, após concluir o piloto híbrido:

```bash
export PYTHONPATH="$PWD/backend"
.venv/bin/python research/rag_catalogo/testar.py
.venv/bin/python research/rag_catalogo/piloto.py
(
  set -a; . ./.env; set +a
  export PYTHONPATH="$PWD/backend"
  .venv/bin/python research/rag_catalogo/piloto.py --gerar
)
```

Sem --gerar, a preparação não chama APIs. O primeiro teste é offline; a inferência
real precisa ser executada na máquina do usuário. Retome com mesmo comando após
falha técnica. A avaliação usa o executor original C2 e preserva resultados.
