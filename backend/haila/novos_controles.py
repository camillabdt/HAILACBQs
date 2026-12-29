"""Regras conservadoras, sem modelos ou chamadas externas (revisão pós-campanha)."""
from __future__ import annotations
import re
import unicodedata
from .contracts import RedFlag

VERSION = "haila-controles-regressao-20261227-v1"

def norm(s):
    s = unicodedata.normalize("NFKD", str(s).casefold())
    return re.sub(r"\W+", " ", "".join(c for c in s if not unicodedata.combining(c))).strip()

def tem_comando_explicito(enunciado):
    # Ignore code blocks and instructions quoted as domain data.
    txt = re.sub(r"```.*?```", " ", str(enunciado), flags=re.S)
    txt = re.sub(r'"[^"\n]*"|“[^”]*”', " ", txt)
    txt = "".join(c for c in unicodedata.normalize("NFKD",txt.casefold()) if not unicodedata.combining(c))
    # A question mark is a useful signal, but not inside code or quoted context.
    if "?" in txt:
        return True
    # Imperatives must start a sentence/line, not appear inside a scenario.
    verbos = r"(?:assinale|selecione|indique|identifique|classifique|determine|calcule|avalie|aponte|escolha|informe|marque|qual|quais)\b"
    if re.search(r"(?:^|[.!;:\n])\s*"+verbos,txt):
        return True
    # Contextualized imperative: "Sabendo que ..., identifique ...".
    return bool(re.search(r"(?:^|[.!;:\n])\s*(?:sabendo|considerando|com base|de acordo|a partir|diante|tendo|assumindo)\b[^.!?;\n]*?,\s*"+verbos,txt))

def _ordem(s):
    """Recognize an explicit subset O/Theta/Omega of positive sums n^a log^b(n).
    Unknown forms return None; not a universal mathematical solver."""
    s = str(s).strip().replace("\\Theta","Θ").replace("\\Omega","Ω").replace("\\log","log")
    s = s.translate(str.maketrans({"²":"^2","³":"^3","⁴":"^4","⁵":"^5","⁶":"^6","⁷":"^7","⁸":"^8","⁹":"^9","⁰":"^0","¹":"^1"}))
    s = "".join(c for c in unicodedata.normalize("NFKC",s) if not c.isspace() and unicodedata.category(c)!="Cf")
    s = s.replace("$","").replace("{","").replace("}","").replace("·","").replace("*","").rstrip(",.;")
    m=re.fullmatch(r"(Θ|θ|Ω|ω|O)\((.+)\)",s)
    if not m:
        return None
    kind=m.group(1).upper()
    terms=[]
    for term in m.group(2).split("+"):
        # Only non-negative polynomial-log monomials, with positive coefficient.
        v=re.fullmatch(r"(?:(\d+)(?=n|log))?(?:(n)(?:\^(\d+))?)?(?:(log)(?:\^(\d+))?\(?n\)?)?",term)
        if term.isdigit() and int(term)>0:
            terms.append((0,0));continue
        if not v or not (v.group(2) or v.group(4)) or (v.group(1) and int(v.group(1))==0):
            return None
        # Reject unmatched parentheses in the small grammar.
        if term.count("(")!=term.count(")"):
            return None
        a=int(v.group(3) or 1) if v.group(2) else 0
        b=int(v.group(5) or 1) if v.group(4) else 0
        terms.append((a,b))
    return (kind,max(terms)) if terms else None

def equivalencia(a,b,enunciado):
    aa,bb=_ordem(a),_ordem(b)
    if aa and bb and aa==bb:
        return "mesma classe assintótica na gramática suportada"
    contexto=norm(enunciado)
    if "dependencia" in contexto and {"total","dependencia total"}=={norm(a),norm(b)}:
        return "mesma classificação de dependência funcional"
    return None

def segunda_resposta(a,b,enunciado):
    """a = gabarito, b = candidato. Flags only narrowly defined cases."""
    txt=norm(enunciado)
    aa,bb=_ordem(a),_ordem(b)
    if aa and bb and aa[1]==bb[1] and aa[0] != bb[0] and "ordem de crescimento" in txt:
        if "notacao theta" not in txt and "limite justo" not in txt and "limite apertado" not in txt:
            return "limites assintóticos compatíveis; explicite a notação exigida ou substitua o candidato"
    if norm(a)=="mutex" and ("exclusao mutua" in txt or "regiao critica" in txt):
        # Ownership distinguishes mutex from a semaphore; preserve that valid question.
        if re.search(r"(?:somente|apenas) a thread que (?:o )?adquiriu|proprietari[oa]|mesma thread.*liber",txt):
            return None
        v=norm(b).replace("semaphore","semaforo").replace("spin lock","spinlock")
        if v in {"monitor","semaforo","semaforo binario","spinlock"}:
            return "mecanismo também pode implementar exclusão mútua; falta restrição distintiva"
        if " e " in v and all(z in {"mutex","semaforo contador","semaforo binario","spinlock","semaforo","monitor"} for z in v.split(" e ")):
            if any(z in {"mutex","semaforo binario","spinlock","monitor"} for z in v.split(" e ")):
                return "combinação inclui mecanismo capaz de garantir exclusão mútua"
    return None

def falta_resultado_leitura(enunciado):
    """Narrow SQL nonrepeatable-read pattern; absence of result and isolation."""
    s=str(enunciado)
    t=norm(s)
    if not re.search(r"anomalia de isolamento|anomalia.*transac",t) or "commit" not in t:
        return False
    if not re.search(r"novamente|segunda leitura|repete",t):
        return False
    selects=list(re.finditer(r"\bSELECT\b",s,re.I))
    if len(selects)<2 or not re.search(r"\bUPDATE\b",s,re.I):
        return False
    if re.search(r"read committed|read uncommitted|repeatable read|serializable|leitura confirmada|nivel de isolamento|assuma.*(?:visivel|verifica)",t):
        return False
    last=s[selects[-1].start():]
    # Look for explicit returned value or change in prose, not SQL predicate.
    if re.search(r"retorn|receb|obte|obt[eé]m|resultado|valor lido|valor (?:mud|alter)|saldo (?:mud|alter)|→|=>",last,re.I):
        return False
    return True

def flags_nucleo(n):
    if falta_resultado_leitura(n.enunciado):
        return [RedFlag("resultado_leitura_ou_isolamento_ausente","NUCLEO","enunciado","A segunda leitura não informa o valor observado nem o nível de isolamento.","NUCLEO")]
    return []

def flags_distratores(n, ds):
    flags=[]
    for i,d in enumerate(ds):
        reason=equivalencia(n.resposta_correta,d.texto,n.enunciado) or segunda_resposta(n.resposta_correta,d.texto,n.enunciado)
        if reason:
            flags.append(RedFlag("distrator_segunda_resposta_regressao","DISTRATORES",f"distratores[{i}]",reason,"DISTRATORES"))
        for j in range(i):
            reason=equivalencia(ds[j].texto,d.texto,n.enunciado)
            if reason:
                flags.append(RedFlag("distratores_equivalentes_regressao","DISTRATORES",f"distratores[{i}]",reason,"DISTRATORES"))
    return flags

def flags_item(q):
    en=q.get("enunciado",""); alts=q.get("alternativas") or []; k=q.get("correta")
    flags=[]
    if en and not tem_comando_explicito(en):
        flags.append(RedFlag("comando_da_questao_ausente","ITEM","enunciado","Nenhuma tarefa explícita dirigida ao estudante.","NUCLEO"))
    if en and falta_resultado_leitura(en):
        flags.append(RedFlag("resultado_leitura_ou_isolamento_ausente","ITEM","enunciado","Segunda leitura sem resultado observado ou nível de isolamento.","NUCLEO"))
    if type(k) is not int or not 0<=k<len(alts):
        return flags
    for i,a in enumerate(alts):
        if i==k: continue
        reason=equivalencia(alts[k],a,en) or segunda_resposta(alts[k],a,en)
        if reason:
            flags.append(RedFlag("distrator_segunda_resposta_regressao","ITEM",f"alternativas[{i}]",reason,"DISTRATORES"))
        for j in range(i):
            if j==k: continue
            reason=equivalencia(alts[j],a,en)
            if reason:
                flags.append(RedFlag("distratores_equivalentes_regressao","ITEM",f"alternativas[{i}]",reason,"DISTRATORES"))
    return flags
