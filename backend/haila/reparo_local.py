"""Política de planejamento de reparo; nenhum detector é modificado."""
from itertools import combinations
import re
from .redflags import DeterministicRedFlagAnalyzer, _normalizar

VERSION = "haila-reparo-local-v2"
GROUP = {"iwf_gabarito_mais_longo", "iwf_repeticao_entrega_gabarito"}
STALL = "lote_sem_candidato_utilizavel"
LOCAL_BUDGET = 6

def code(f):
    return f.get("codigo", "") if isinstance(f, dict) else f.codigo

def evidence(f):
    return f.get("evidencia", "") if isinstance(f, dict) else f.evidencia

def terms(flags):
    return {p.strip() for f in flags if code(f) == "iwf_repeticao_entrega_gabarito"
            for p in evidence(f).partition(":")[2].split(",") if p.strip()}

def wordcount(text):
    return len(re.findall(r"\w+", text))

def group_flags(nucleo, pool):
    q={"enunciado":nucleo.enunciado,
       "alternativas":[nucleo.resposta_correta]+[d.texto for d in pool],"correta":0}
    flags,_=DeterministicRedFlagAnalyzer()(q,{}, {})
    return [f for f in flags if f.codigo in GROUP]

def score(nucleo, pool):
    fs=group_flags(nucleo,pool)
    gap=max(0,wordcount(nucleo.resposta_correta)-max((wordcount(d.texto) for d in pool),default=0))
    return (len(fs),len(terms(fs)),gap if any(f.codigo=="iwf_gabarito_mais_longo" for f in fs) else 0)

def choose_replacement(nucleo, pool, flags):
    """Prioriza preservar cobertura já existente, não simplesmente o mais curto."""
    current=pool[:4]
    # Todos os termos repetidos detectáveis no enunciado/gabarito,
    # inclusive aqueles já cobertos pelas alternativas atuais.
    repeated=terms(group_flags(nucleo,[]))
    def loss(j):
        others=" ".join(_normalizar(d.texto) for i,d in enumerate(current) if i!=j)
        uncovered=sum(t not in others for t in repeated)
        return (uncovered,wordcount(current[j].texto),j)
    return min(range(len(current)),key=loss)

def prioritize_candidates(nucleo, pool, candidates, feedback):
    if not any(code(f) in GROUP for f in feedback):
        return list(enumerate(candidates))
    return sorted(enumerate(candidates),key=lambda item:score(nucleo,[*pool[:3],item[1]]))

def promote_reserves(nucleo,pool):
    """Avalia combinações com o detector existente; não libera nem audita."""
    if len(pool)<=4 or not group_flags(nucleo,pool[:4]):
        return list(pool)
    # Banco padrão de 6. Limite local de busca para configurações grandes.
    best=min(combinations(range(min(len(pool),12)),4),
             key=lambda ix:(score(nucleo,[pool[i] for i in ix]),ix))
    return [pool[i] for i in best]+[d for i,d in enumerate(pool) if i not in best]

def merge_feedback(old,new):
    """Conserva o objetivo de reparo mesmo quando um lote também falha."""
    priority=[f for f in old if code(f) in GROUP]
    out=[]
    for f in [*priority,*(new or old)]:
        if f not in out:out.append(f)
    return out[:24]

def needs_slm(nucleo,candidates,feedback):
    group=[f for f in feedback if code(f) in GROUP]
    if not group:return False
    words=terms(group)
    text=_normalizar(" ".join(d.texto for d in candidates))
    lexical=any(word not in text for word in words)
    length=any(code(f)=="iwf_gabarito_mais_longo" for f in group) and not any(
        wordcount(d.texto)>=wordcount(nucleo.resposta_correta) for d in candidates)
    return lexical or length
