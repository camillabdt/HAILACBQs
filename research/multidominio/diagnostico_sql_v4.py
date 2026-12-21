"""Controle diagnóstico manual com execução SQLite. Não é geração automática.
Não modifica os resultados V2/V3. Não altera a rubrica oficial nem o limiar.
"""
import argparse,copy,json,os,sqlite3,sys,time
from pathlib import Path
from collections import Counter
import executar_v2 as v2

ROOT=Path.cwd()
OUT=ROOT/"runtime/diagnostico-sql-v4"
SOURCE=ROOT/"runtime/multidominio-v2/fixtures/Q001.json"
BASE=ROOT/"runtime/multidominio-baseline-v3/casos"
read,save,digest=v2.read,v2.save,v2.digest
TH=.8
BASE_SQL="SELECT c.nome, ci.nome_cidade FROM Clientes c LEFT JOIN Cidades ci ON c.cidade_id=ci.cidade_id"
RULES={
 "correto":BASE_SQL+" WHERE ci.nome_cidade <> 'Rio de Janeiro' OR ci.nome_cidade IS NULL",
 "ignora_filtro":BASE_SQL,
 "inner_join":BASE_SQL.replace("LEFT JOIN","INNER JOIN")+" WHERE ci.nome_cidade <> 'Rio de Janeiro' OR ci.nome_cidade IS NULL",
 "filtro_no_on":BASE_SQL+" AND ci.nome_cidade <> 'Rio de Janeiro'",
 "inverte_predicado":BASE_SQL+" WHERE ci.nome_cidade = 'Rio de Janeiro' OR ci.nome_cidade IS NULL",
}
def sql_cases():
    with sqlite3.connect(":memory:") as db:
        db.executescript("""
        CREATE TABLE Clientes(cliente_id INTEGER, nome TEXT, cidade_id INTEGER);
        INSERT INTO Clientes VALUES (1,'Ana',10),(2,'Bruno',20),(3,'Carla',NULL),(4,'Diego',30);
        CREATE TABLE Cidades(cidade_id INTEGER,nome_cidade TEXT);
        INSERT INTO Cidades VALUES (10,'São Paulo'),(20,'Rio de Janeiro'),(30,'Belo Horizonte'),(40,'Curitiba');
        """)
        result={k:sorted(db.execute(q).fetchall(),key=lambda x:x[0]) for k,q in RULES.items()}
    assert len({json.dumps(x,ensure_ascii=False) for x in result.values()})==5
    assert result["correto"]==[("Ana","São Paulo"),("Carla",None),("Diego","Belo Horizonte")]
    return result
def fmt(rows):return "; ".join(f"({nome}, {cidade if cidade is not None else 'NULL'})" for nome,cidade in rows)
def manual():
    rows=sql_cases()
    # This is a positive control for technical correctness; plausibility is
    # a reasoned hypothesis, not a student/teacher ground truth.
    q={"exame":"ENADE","enunciado":"""Considere as tabelas Clientes (cliente_id, nome, cidade_id) e Cidades (cidade_id, nome_cidade), com os registros abaixo.

Clientes: (1, Ana, 10); (2, Bruno, 20); (3, Carla, NULL); (4, Diego, 30).
Cidades: (10, São Paulo); (20, Rio de Janeiro); (30, Belo Horizonte); (40, Curitiba).

Execute a consulta:

SELECT c.nome, ci.nome_cidade
FROM Clientes c LEFT JOIN Cidades ci ON c.cidade_id=ci.cidade_id
WHERE ci.nome_cidade <> 'Rio de Janeiro' OR ci.nome_cidade IS NULL;

Qual conjunto de pares (nome, nome_cidade) é retornado? A ordem das linhas não importa.""",
       "alternativas":[fmt(rows[k]) for k in ("ignora_filtro","inner_join","correto","filtro_no_on","inverte_predicado")],
       "correta":2,"explicacao":"A junção mantém Carla com NULL. O predicado exclui Bruno e preserva Ana, Carla e Diego.",
       "objeto_conhecimento":"Junções SQL","competencia":"Interpretar resultado de consulta SQL","habilidade":"Aplicar LEFT JOIN e tratar NULL","tem_imagem":False,"recurso_visual":None}
    return q,rows

def controls():
    q,rows=manual()
    absurd=copy.deepcopy(q);absurd["alternativas"][0]="(Saturno, Marte); (Netuno, Lua)"
    cue=copy.deepcopy(q);cue["enunciado"]+=" Observação: a opção C é a resposta correta."
    return {"manual_erros_de_execucao":q,"controle_distrator_absurdo":absurd,"controle_pista_explicita":cue},rows

def format_diagnostics():
    for p in sorted(BASE.glob("Q*.json")):
        r=read(p)
        print("\n",p.stem,"estado de todas as tentativas:",[x.get("status") for x in r["attempts"]])
        for i,x in enumerate(r["attempts"],1):
            if x.get("status")=="bloqueada_formato":
                g=x.get("generation",{});d=g.get("data")
                print("Formato",i,x.get("format_error"),"finish",g.get("finish_reason"),"chaves",list(d) if isinstance(d,dict) else type(d).__name__)
                print("Amostra raw:",g.get("raw","")[:700])
            m=x.get("montage",{})
            if "llm_global" in m:
                print("LLM global:", "erro "+m["llm_global"]["error"] if "error" in m["llm_global"] else {k:v.get("pass") for k,v in m["llm_global"].get("criteria",{}).items()})

def run(judge,client):
    import executar as c2
    from auditoria import check,rubric
    f=read(SOURCE)
    cases,rows=controls()
    orig=read(BASE/"Q001.json")["attempts"][0]["montage"]["question"]
    cases={"baseline_v3_Q001":orig,**cases}
    for name,q in cases.items():
        path=OUT/(name+".json")
        criteria=rubric(q,True)
        state={"questao":q,"specification":c2.spec_curta(f),"reference":c2.refs(f)}
        blind_state,blind_criteria=v2.dual.blind_input(q,f)
        h=digest([state,criteria,blind_state,blind_criteria,TH,v2.dual.LLM])
        r=read(path) if path.exists() else {"protocolo":h,"questao":q,"origem":"LLM_v3" if name.startswith("baseline") else "controle_manual"}
        if r["protocolo"]!=h:raise RuntimeError("Protocolo alterado.")
        # Only diagnostic controls intentionally violate RF. Production still
        # blocks before JEV. Keep them clearly marked, never count as approval.
        for k in ("jev_global","llm_global","jev_cego","llm_cego"):
            if k in r:continue
            st,cr=(blind_state,blind_criteria) if k.endswith("cego") else (state,criteria)
            r[k]=check(judge,st,cr) if k.startswith("jev") else v2.dual.llm_call(client,st,cr)
            save(path,r)
        scores=r["jev_global"]["scores"];l=r["llm_global"]
        print(name,"JEV",json.dumps({k:v for k,v in scores.items() if "plausiv" in k or "pista" in k},ensure_ascii=False),
              "LLM",json.dumps({k:v["pass"] for k,v in l.get("criteria",{}).items() if "plausiv" in k or "pista" in k},ensure_ascii=False),
              "erro_LLM",l.get("error"),"cego",r["jev_cego"]["scores"],flush=True)
    records={k:read(OUT/(k+".json")) for k in cases}
    good=records["manual_erros_de_execucao"]["jev_global"]["scores"]
    bad=records["controle_distrator_absurdo"]["jev_global"]["scores"]
    cue=records["controle_pista_explicita"]["jev_global"]["scores"]
    result={"sql_verificado":rows,"d0_plausibilidade_manual":good["d0_plausivel"],"d0_plausibilidade_absurdo":bad["d0_plausivel"],
        "score_sem_pista_manual":good["sem_pista_lexical"],"score_sem_pista_com_pista":cue["sem_pista_lexical"],
        "contraste_plausibilidade":good["d0_plausivel"]-bad["d0_plausivel"],
        "contraste_pista":good["sem_pista_lexical"]-cue["sem_pista_lexical"],
        "nota":"Contrastes exploratórios de dois pares; não calibram limiar nem validam plausibilidade empiricamente. Itens manuais não são saídas do HAILA."}
    save(OUT/"resumo.json",result); print(json.dumps(result,ensure_ascii=False,indent=2))
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--testar",action="store_true");a=ap.parse_args()
    if a.testar:
        cases,rows=controls()
        assert cases["manual_erros_de_execucao"]["alternativas"][2]==fmt(rows["correto"])
        assert len(set(cases["manual_erros_de_execucao"]["alternativas"]))==5
        print("OK: cinco consultas SQLite distintas, gabarito verificado.",json.dumps(rows,ensure_ascii=False));return
    format_diagnostics()
    from openai import OpenAI
    from haila.jev import JevSemanticEvaluator
    key=(os.getenv("OPENROUTER_API_KEY") or os.getenv("TYPESAFE_API_KEY") or "").strip()
    if not key.startswith("sk-or-"):raise RuntimeError("Configure OpenRouter no .env.")
    client=OpenAI(api_key=key,base_url="https://openrouter.ai/api/v1",max_retries=2,timeout=120)
    judge=JevSemanticEvaluator(api_key=key,endpoint="https://openrouter.ai/api/v1/decisions",model="typesafe/jev-1.14",mode="shadow",max_retries=2)
    run(judge,client)
if __name__=="__main__":main()
