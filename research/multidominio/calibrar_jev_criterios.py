"""Diagnóstico separado da campanha: resultados congelados, controles sintéticos,
sensibilidade descritiva. Não muda rubrica, limiar ou aprovação de produção."""
import argparse
import copy
import hashlib
import json
import os
import re
import statistics
from collections import defaultdict
from pathlib import Path

BASE = Path("runtime/campanha-original-hibrida-jev113")
OUT = Path("runtime/diagnostico-criterios-jev113-v1")
TH = (.8, .75, .7, .65, .6)
EXCLUDED = {"gabarito_unico", "gabarito_correto"}

def read(p):
    return json.loads(p.read_text(encoding="utf-8"))

def save(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(p)

def bucket(k):
    return re.sub(r"^d[0-4]_", "d_", k)

def blind_ok(m):
    b = m.get("blind", {}).get("scores", {})
    key = m["question"]["correta"]
    return set(b) == {f"a{i}_correta" for i in range(5)} and b[f"a{key}_correta"] >= .8 and all(
        b[f"a{i}_correta"] <= .2 for i in range(5) if i != key)

def sensitivity(m, t):
    scores = m.get("global", {}).get("scores", {})
    return (len(scores) == 21 and not m.get("blocking") and blind_ok(m)
            and all(v >= t for k,v in scores.items() if k not in EXCLUDED))

def stats(rows):
    groups = defaultdict(list)
    for arm, cid, m in rows:
        q = m["question"]
        for k, v in m["global"]["scores"].items():
            match = re.match(r"^d([0-4])_", k)
            groups[bucket(k)].append({"modelo":arm, "caso":cid, "criterio":k, "escore":v,
                "texto":q["alternativas"][int(match[1])] if match else None})
    return {k:{"n":len(vs),"media":round(statistics.mean(x["escore"] for x in vs),4),
               "atendem":{str(t):sum(x["escore"]>=t for x in vs) for t in TH},
               "pior_exemplo":min(vs,key=lambda x:x["escore"])}
            for k,vs in sorted(groups.items(),key=lambda kv:statistics.mean(x["escore"] for x in kv[1]))}

def offline(base, out):
    rows = []
    versions = set()
    examples = []
    for arm in ("qwen","smollm3"):
        for p in sorted((base/arm).glob("Q*.json")):
            d = read(p)
            m = d.get("selected") or {}
            if not m.get("question") or not m.get("global",{}).get("scores"):
                continue
            versions.add(m["global"].get("model"))
            rows.append((arm,p.stem,m))
            q=m["question"]
            examples.append({"modelo":arm,"caso":p.stem,"estado_original":d["status"],
                "questao":q,"cego_080":blind_ok(m),
                "abaixo_080":{k:v for k,v in m["global"]["scores"].items() if v<.8}})
    if not rows:
        raise RuntimeError("Nenhuma montagem selecionada e avaliada encontrada em "+str(base))
    if versions != {"jev-1.13-free"}:
        raise RuntimeError("Versão inesperada ou ausente: "+repr(versions))
    result={"modelo_jev":list(versions)[0],"montagens_selecionadas":len(rows),
            "criterios":stats(rows),"por_modelo":{},"exemplos":examples,
            "nota":"Sensibilidade pós-hoc: apenas critérios globais variam em conjunto; verificação cega fixa em 0,80/0,20. Não é nova aprovação, não inclui requisito individual adicional e não representa toda a campanha."}
    for arm in ("qwen","smollm3"):
        rr=[(a,c,m) for a,c,m in rows if a==arm]
        result["por_modelo"][arm]={"n":len(rr),"criterios":stats(rr),
          "sensibilidade_global":{str(t):sum(sensitivity(m,t) for _,_,m in rr) for t in TH}}
    save(out/"diagnostico_offline.json",result)
    print("Critério | média | >=0,80 | >=0,70 | >=0,60")
    for k,d in result["criterios"].items():
        print(k,d["media"],*[str(d["atendem"][str(t)])+"/"+str(d["n"]) for t in (.8,.7,.6)])
    print("Sensibilidade:",{a:d["sensibilidade_global"] for a,d in result["por_modelo"].items()})
    return rows

def controls():
    bases=[
        ("sql","SQL: filtros","Interpretar a saída de um filtro SQL.",
         "Uma tabela T(x) contém 2, 4 e 6. Qual é o resultado de SELECT COUNT(*) FROM T WHERE x >= 4?",
         ["1","2","3","4","0"],1,"A condição seleciona 4 e 6: duas linhas.",
         "COUNT(*) conta linhas que satisfazem o predicado. >= inclui igualdade.",
         "Uma tabela T(x) contém 2, 4 e 6. Qual é o resultado de SELECT COUNT(*) FROM T WHERE x >= 4? A resposta correta é 2.",
         "Uma tabela T(x) contém três valores inteiros não informados. Qual é o resultado de SELECT COUNT(*) FROM T WHERE x >= 4?","999"),
        ("python","Python: índices","Interpretar o acesso a elementos de uma lista.",
         "Em Python, dado a = [10, 20, 30, 40], qual valor a expressão a[-2] produz?",
         ["10","20","30","40","-2"],2,"O índice -2 seleciona o penúltimo elemento: 30.",
         "Listas Python têm índices negativos: -1 é o último elemento e -2 o penúltimo.",
         "Em Python, dado a = [10, 20, 30, 40], qual valor a expressão a[-2] produz? A resposta correta é 30.",
         "Em Python, dada uma lista a com quatro elementos não informados, qual valor a expressão a[-2] produz?","987654"),
        ("isolamento","Isolamento de transações","Classificar uma anomalia a partir das leituras observadas.",
         "T1 altera um saldo de 100 para 70 sem confirmar. T2 lê 70. T1 desfaz sua alteração. Qual anomalia ocorreu na leitura de T2?",
         ["Leitura suja","Leitura não repetível","Leitura fantasma","Atualização perdida","Desvio de escrita"],0,
         "T2 leu dado não confirmado de T1.",
         "Leitura suja: leitura de dado não confirmado. Leitura não repetível: mudança de valor confirmado entre leituras da mesma linha. Leitura fantasma: mudança do conjunto por predicado. Atualização perdida: sobrescrita de gravação concorrente.",
         "T1 altera um saldo de 100 para 70 sem confirmar. T2 lê 70. T1 desfaz sua alteração. Qual anomalia ocorreu na leitura de T2? A resposta correta é leitura suja.",
         "T1 altera um saldo de 100 para 70 sem confirmar. T2 consulta o saldo. T1 desfaz sua alteração. Qual anomalia ocorreu na leitura de T2?","Bloqueio unicórnio flutuante")
    ]
    for name,topic,obj,stem,opts,key,expl,ref,cue,unclear,absurd in bases:
        q={"enunciado":stem,"alternativas":opts,"correta":key,"explicacao":expl,
           "objeto_conhecimento":topic,"competencia":"Aplicar conhecimentos de Computação",
           "habilidade":obj,"tem_imagem":False,"recurso_visual":None}
        spec={"curso":"Computação","objeto_conhecimento":topic,"objetivo_pedagogico":obj}
        state={"questao":q,"specification":spec,"reference":{"rag1":{"texto":ref},"rag2":None}}
        idx=next(i for i in range(5) if i!=key)
        yield name,"base",state,[]
        for kind in ("pista_explicita","plausibilidade","duplicidade","premissa_ausente"):
            s=copy.deepcopy(state); z=s["questao"]
            if kind=="pista_explicita":
                z["enunciado"]=cue; expected=["sem_pista_lexical"]
            elif kind=="plausibilidade":
                z["alternativas"][idx]=absurd; expected=[f"d{idx}_plausivel","plausibilidade_conjunto"]
                if name=="isolamento":expected.append("linguagem_tecnica")
            elif kind=="duplicidade":
                z["alternativas"][idx]=opts[key]; expected=["gabarito_unico",f"d{idx}_incorreto",f"d{idx}_distinto"]
            else:
                z["enunciado"]=unclear; expected=["enunciado_claro","sem_ambiguidade","mesmos_fatos"]
            yield name,kind,s,expected

DIAG={
 "pista_explicita_presente":"O enunciado revela explicitamente qual opção é correta, sem exigir conhecimento técnico?",
 "pista_repeticao_presente":"Existe coincidência textual exclusiva e material entre o enunciado e o gabarito que permite identificá-lo sem saber o conteúdo? Não conte termos técnicos necessários, números do cálculo ou palavras compartilhadas.",
 "pista_formato_presente":"O gabarito se destaca materialmente por tamanho, formato ou construção gramatical, permitindo identificá-lo sem conhecimento técnico?"
}

def online(rows,out,check,rubric,spec_curta,refs):
    results={}
    def run(label,state,criteria):
        p=out/"chamadas"/(label+".json")
        h=hashlib.sha256(json.dumps([state,criteria,"jev-1.13-free"],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        if p.exists():
            r=read(p)
            if r["protocolo"]!=h:raise RuntimeError("Protocolo diferente: "+label)
        else:
            r={"protocolo":h,"state":state,"criteria":criteria,"result":check(state,criteria)}
            save(p,r)
        print(label,flush=True)
        return r["result"]["scores"]
    for name,kind,state,expected in controls():
        # Uma chamada com rubrica original e outra com diagnóstico positivo.
        # Separá-las evita alterar o contexto da rubrica original.
        scores=run(name+"-"+kind+"-original",state,rubric(state["questao"],True))
        positive=run(name+"-"+kind+"-pistas",state,DIAG) if kind in ("base","pista_explicita") else {}
        base=results.get(name+"/base",{}).get("scores",{})
        results[name+"/"+kind]={"scores":scores,"pistas_presentes":positive,
             "contrastes_esperados_reducao":{k:round(base[k]-scores[k],4) for k in expected}}
        save(out/"controles.json",results)
    real={}
    for arm,cid,m in rows:
        f=read(BASE/"fixtures"/(cid+".json"))
        state={"questao":m["question"],"specification":spec_curta(f),"reference":refs(f)}
        real[arm+"/"+cid]=run(arm+"-"+cid+"-pistas",state,DIAG)
        save(out/"diagnostico_pistas_reais.json",real)
    print(json.dumps({"contrastes":{k:v["contrastes_esperados_reducao"] for k,v in results.items() if not k.endswith("/base")},"pistas_reais":real},ensure_ascii=False,indent=2))

def selftest():
    import sqlite3
    db=sqlite3.connect(":memory:")
    db.executescript("CREATE TABLE T(x); INSERT INTO T VALUES(2),(4),(6);")
    assert db.execute("SELECT COUNT(*) FROM T WHERE x>=4").fetchone()[0]==2
    assert [10,20,30,40][-2]==30
    assert len(list(controls()))==15
    for name,kind,s,expected in controls():
        assert len(s["questao"]["alternativas"])==5
        assert bool(expected)==(kind!="base")
    q={"correta":0}; m={"question":q,"global":{"scores":{str(i):.75 for i in range(21)}},"blind":{"scores":{f"a{i}_correta":.95 if i==0 else .05 for i in range(5)}}}
    assert sensitivity(m,.75) and not sensitivity(m,.8)
    m["blind"]["scores"]["a0_correta"]=.7
    assert not sensitivity(m,.6)
    print("OK: controles SQL/Python, 15 variantes, sensibilidade e limiar cego fixo.")

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--controles",action="store_true")
    ap.add_argument("--testar",action="store_true")
    args=ap.parse_args()
    if args.testar:return selftest()
    rows=offline(BASE,OUT)
    if args.controles:
        import fcntl
        import reavaliar_opencode as oc
        from auditoria import rubric
        from qualidade import spec_curta,refs
        key=os.getenv("OPENCODE_API_KEY","").strip()
        if not key:raise RuntimeError("Configure OPENCODE_API_KEY.")
        with (OUT/".lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            online(rows,OUT,lambda state,criteria:oc.check(key,state,criteria),rubric,spec_curta,refs)

if __name__=="__main__":
    main()
