import json
import os
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

raiz_haila = Path.home() / "HAILA"
arquivo_env = raiz_haila / ".env"

# Carrega somente a chave necessária, sem imprimi-la.
if not os.environ.get("GROQ_API_KEY") and arquivo_env.exists():
    for linha in arquivo_env.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if linha.startswith("GROQ_API_KEY="):
            os.environ["GROQ_API_KEY"] = (
                linha.split("=", 1)[1].strip().strip('"').strip("'")
            )
            break

chave = os.environ.get("GROQ_API_KEY")
if not chave:
    raise SystemExit("Chave GROQ_API_KEY não encontrada no ambiente ou no .env.")

arquivo = Path("dados/HAILA_Fechamento_18nov2026.zip")

with zipfile.ZipFile(arquivo) as z:
    nomes = sorted(
        n for n in z.namelist()
        if "/registros/HAILA-DISS-" in n and n.endswith(".json")
    )

    if not nomes:
        raise SystemExit("Nenhum registro histórico encontrado no ZIP.")

    nome = nomes[0]
    registro = json.loads(z.read(nome))

historico = registro["history"]
questao = historico["latest_version"]["question"]
especificacao = historico["request"]["specification"]

referencias = [
    a["payload"]["texto"]
    for a in historico["artifacts"]
    if a.get("kind") == "REFERENCE"
    and isinstance(a.get("payload"), dict)
    and a["payload"].get("texto")
]

if len(referencias) != 1:
    raise SystemExit(
        f"Esperava uma referência registrada; encontrei {len(referencias)}."
    )

alternativas = questao["alternativas"]
indice = questao["correta"]

if not isinstance(indice, int) or not 0 <= indice < len(alternativas):
    raise SystemExit("Índice do gabarito inválido.")

dados = {
    "objetivo_pedagogico": especificacao["objetivo_pedagogico"],
    "contexto_recuperado": referencias[0],
    "enunciado": questao["enunciado"],
    "gabarito": alternativas[indice],
    "explicacao": questao["explicacao"],
}

instrucao = """
Você é um avaliador de questões de Computação. Avalie apenas o material recebido.

1. Suporte factual: identifique afirmações verificáveis presentes no enunciado,
no gabarito e na explicação. Para cada afirmação, indique se ela é sustentada
pelo contexto recuperado. Não considere uma afirmação sustentada apenas por
ser verdadeira segundo seu conhecimento externo.
2. Relevância do contexto: avalie se o contexto recuperado é útil para atender
ao objetivo pedagógico e compreender a questão.

Responda exclusivamente em JSON com esta estrutura:
{
  "afirmacoes": [
    {"texto": "...", "sustentada": true, "justificativa": "..."}
  ],
  "relevancia_contexto": {
    "nota": 0.0,
    "justificativa": "..."
  }
}

A nota de relevância deve estar entre 0 e 1. Se não houver afirmações
verificáveis, devolva uma lista vazia.
"""

modelo = "openai/gpt-oss-120b"
corpo = {
    "model": modelo,
    "temperature": 0,
    "response_format": {"type": "json_object"},
    "messages": [
        {"role": "system", "content": instrucao},
        {
            "role": "user",
            "content": json.dumps(dados, ensure_ascii=False),
        },
    ],
}

req = urllib.request.Request(
    "https://api.groq.com/openai/v1/chat/completions",
    data=json.dumps(corpo, ensure_ascii=False).encode("utf-8"),
    headers={
        "Authorization": f"Bearer {chave}",
        "Content-Type": "application/json",
    },
    method="POST",
)

inicio = time.time()

try:
    with urllib.request.urlopen(req, timeout=120) as resposta:
        retorno = json.load(resposta)
except urllib.error.HTTPError as erro:
    detalhe = erro.read().decode("utf-8", errors="replace")
    raise SystemExit(f"Erro HTTP {erro.code}: {detalhe}")
except urllib.error.URLError as erro:
    raise SystemExit(f"Não foi possível acessar a Groq: {erro.reason}")

texto = retorno["choices"][0]["message"]["content"]
avaliacao = json.loads(texto)

afirmacoes = avaliacao.get("afirmacoes")
relevancia = avaliacao.get("relevancia_contexto")

if not isinstance(afirmacoes, list) or not isinstance(relevancia, dict):
    raise SystemExit("Resposta do avaliador veio em formato inesperado.")

if any(not isinstance(a.get("sustentada"), bool) for a in afirmacoes):
    raise SystemExit("Resposta contém afirmações sem valor booleano válido.")

nota = relevancia.get("nota")
if not isinstance(nota, (int, float)) or not 0 <= nota <= 1:
    raise SystemExit("Nota de relevância fora do intervalo de 0 a 1.")

suporte = (
    sum(a["sustentada"] for a in afirmacoes) / len(afirmacoes)
    if afirmacoes else None
)

resultado = {
    "registro": nome,
    "avaliador": modelo,
    "tipo": "piloto_experimental_llm_como_avaliador",
    "suporte_factual": suporte,
    "avaliacao": avaliacao,
    "uso_tokens": retorno.get("usage"),
    "tempo_segundos": round(time.time() - inicio, 2),
}

pasta = Path("resultados-avaliador-piloto")
pasta.mkdir(exist_ok=True)
saida = pasta / "piloto.json"
saida.write_text(
    json.dumps(resultado, ensure_ascii=False, indent=2),
    encoding="utf-8",
)

print("Piloto concluído:", saida)
print("Afirmações avaliadas:", len(afirmacoes))
print("Suporte factual:", suporte)
print("Relevância do contexto:", nota)
print("Uso de tokens:", retorno.get("usage"))
