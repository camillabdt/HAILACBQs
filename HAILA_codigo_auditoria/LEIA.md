# Reprodução do gráfico e da planilha
Os scripts leem upload/resultados-pareados-200.zip, contendo os 200 JSONs da campanha. Não geram questões nem chamam modelos.

    cd HAILA_codigo_auditoria
    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt
    mkdir -p resultados
    python grafico.py
    python gerar.py

Saídas em resultados: gráfico, planilha, resumo JSON e nota. O ZIP contém questões e avaliações: mantenha privado ou verifique autorização antes de publicar.

O gráfico conta os valores booleanos registrados em judgments[0].criteria[criterio].pass: o primeiro julgamento salvo. Seleciona os IDs com julgamento em ambos os braços (64 pares) e soma quantos atingiram cada critério. As 36 entradas sem julgamento no SmolLM3 não entram no gráfico; elas constam na aba Cobertura 200. Primeiro julgamento não é necessariamente a versão final. O JEV já havia sido executado pelo projeto: este código analisa os resultados, não executa o juiz. As cores indicam resultados automáticos por critério, não qualidade validada ou aprovação integral.

A planilha seleciona cinco pares com menor número combinado de critérios reprovados e outros sete em posições predefinidas entre os 64 IDs, removendo repetições. Essa seleção não estima a proporção de questões boas. O SHA-256 do ZIP é registrado no resumo e na planilha. Revisão humana não foi realizada nesta entrega.
