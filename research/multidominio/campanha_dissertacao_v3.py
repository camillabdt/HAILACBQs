"""Pré-validação do núcleo e prompt de distratores contextual, antes da campanha.
Política final v2 inalterada. Novo diretório, histórico e custo separados."""
import json, os, sys, time
from pathlib import Path

ROOT=Path.cwd()
OUT=ROOT/"runtime/campanha-dissertacao-v3"
REPORT=ROOT/"runtime/metricas-dissertacao-v3"
ABLATION=ROOT/"runtime/ablacao-dissertacao-v3"
LIMIT=3
DEFECT_THRESHOLD=.60
INITIAL={
    "codigo":"nucleo_autossuficiente_e_alternativas",
    "etapa":"ORIENTACAO_GERACAO","campo":"enunciado",
    "evidencia":("Preserve o tema, objetivo e estilo da especificação. O enunciado deve informar explicitamente os fatos particulares necessários para determinar a resposta: resultados observados, valores de saída, ordem e condições de execução quando relevantes. "
    "Se uma operação pode produzir resultados diferentes sob configurações distintas, declare a configuração ou o resultado efetivamente observado. Não deixe a informação essencial apenas na explicação. "
    "Formule uma tarefa que admita quatro erros conceituais reais e distintos; se não houver cinco rótulos técnicos plausíveis na mesma família, peça a interpretação do resultado, a comparação de condições ou a escolha de uma conclusão técnica. "
    "Não inclua opções nem revele o gabarito. Use gabarito conciso, com formato que possa ser reproduzido por alternativas comparáveis."),
    "reparo":"NUCLEO"}
DEFECTS={
 "premissa_material_ausente":"Há um dado particular essencial do cenário que não aparece no enunciado, e sem ele a resposta proposta não é determinada? Considere conhecimento técnico geral permitido, mas não invente configurações, valores ou resultados particulares. Não marque apenas porque o enunciado é curto.",
 "gabarito_incorreto":"A resposta proposta contém erro técnico demonstrável ou não responde ao comando, considerando apenas os fatos informados e conhecimento geral? Não marque simples ausência de detalhes acessórios.",
 "tarefa_ambigua":"Há duas interpretações materialmente diferentes e razoáveis do comando que levam a respostas incompatíveis? Não confunda dificuldade conceitual com ambiguidade."
}
FIX={
 "premissa_material_ausente":"Informe no enunciado o dado, resultado observado ou condição que falta para determinar a resposta. Se necessário, altere o cenário e recalcule o gabarito.",
 "gabarito_incorreto":"Resolva novamente o item e confira se a resposta e a explicação correspondem aos fatos explícitos.",
 "tarefa_ambigua":"Reescreva o comando para solicitar uma única decisão; elimine interpretações alternativas decorrentes de informação ausente."
}
SLM_ADD=(
 "\nPriorize alternativas que representem erros de raciocínio específicos sobre os mesmos dados. "
 "Todas devem responder ao comando na mesma categoria e no mesmo formato do gabarito. "
 "Use apenas conceitos técnicos reconhecidos, preferencialmente sustentados pelas referências; não invente nomes de fenômenos nem combine palavras para criar novos rótulos. "
 "Não misture conceitos de categorias diferentes só para completar quatro opções. Se o gabarito é curto, não ofereça definições longas. "
 "Varie o erro conceitual, não apenas uma palavra ou pontuação. Evite termos absolutos desnecessários. "
 "Revise se são quatro textos distintos e se a saída JSON termina corretamente."
)

def read(p):return json.loads(p.read_text(encoding="utf-8"))
def save(p,d):
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix(".tmp");tmp.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8");tmp.replace(p)
def prestate(stem):
    return {"enunciado":stem["enunciado"],"resposta_proposta":stem["resposta_correta"]}
def defects(j):
    sc=j["scores"]
    if set(sc)!=set(DEFECTS):raise ValueError("Critérios de pré-validação ausentes.")
    return [{"codigo":"jev_pre_"+k,"etapa":"PREVALIDACAO_SEMANTICA","campo":"enunciado",
             "evidencia":FIX[k],"escore":sc[k],"reparo":"NUCLEO"} for k in DEFECTS if sc[k]>=DEFECT_THRESHOLD]

def prepare(orig,oc,key,cid,original,rag,gen,known,protocol):
    from haila.contracts import ReferenciaRAG
    from haila.structural import avaliar_nucleo
    p=orig.OUT/"fixtures"/(cid+".json");spec=original["specification"]
    r=read(p) if p.exists() else {"case_id":cid,"specification":spec,"source_kind":"rag_llm_prevalidacao_v3","protocol":protocol,"source_spec_sha":orig.digest(spec),"status":"em_andamento","nucleus_attempts":[],"technical_errors":[]}
    if r["protocol"]!=protocol or r["specification"]!=spec:raise RuntimeError("Protocolo divergente: "+cid)
    if r["status"]!="em_andamento":return r
    if "reference" not in r:
        t=time.perf_counter()
        try:r["reference"]=rag(spec).to_dict()
        except ValueError as exc:r.update(status="sem_evidencia_rag1",error=str(exc))
        r["rag1_seconds"]=round(time.perf_counter()-t,5);save(p,r)
        if r["status"]!="em_andamento":return r
    while "stem" not in r:
        attempts=r["nucleus_attempts"]
        if attempts and "decision" not in attempts[-1]:
            a=attempts[-1]
        elif len(attempts)<LIMIT:
            feedback=[INITIAL]
            if attempts:
                old=attempts[-1]
                feedback += old.get("flags",[])+old.get("pre_flags",[])
                # Enunciado original permite que o LLM corrija o caso sem perder objetivo.
                feedback.append({"codigo":"tentativa_anterior","campo":"enunciado","etapa":"REPARO",
                                 "evidencia":old["stem"]["enunciado"],"reparo":"NUCLEO"})
            orig.delay();t=time.perf_counter()
            try:nuc,prov=gen(spec,ReferenciaRAG(**r["reference"]),feedback)
            except Exception as exc:
                r["technical_errors"].append({"type":type(exc).__name__,"stage":"LLM","seconds":round(time.perf_counter()-t,4)});save(p,r)
                raise RuntimeError(cid+": falha técnica "+type(exc).__name__+"; retome o mesmo comando.") from None
            stem=nuc.to_dict()
            flags=[x.to_dict() for x in avaliar_nucleo(nuc,r["reference"]["texto"])]
            if orig.norm(stem["enunciado"]) in known:flags.append({"codigo":"enunciado_exatamente_duplicado","campo":"enunciado","etapa":"DETERMINISTICA","evidencia":"Não repita um enunciado já preparado.","reparo":"NUCLEO"})
            a={"stem":stem,"flags":flags,"provenance":prov,"seconds":round(time.perf_counter()-t,4),"feedback":feedback}
            attempts.append(a);save(p,r)
        else:break
        if not a["flags"] and "pre_jev" not in a:
            # Checkpoint da geração já salvo; falha de API não força regeneração.
            a["pre_jev"]=oc.check(key,prestate(a["stem"]),DEFECTS);save(p,r)
        a["pre_flags"]=defects(a["pre_jev"]) if "pre_jev" in a else []
        a["decision"]="bloqueado_rf" if a["flags"] else "reparo_semantico" if a["pre_flags"] else "prevalidado"
        if a["decision"]=="prevalidado":
            r["stem"]=a["stem"];r["proveniencia_nucleo"]=a["provenance"];known.add(orig.norm(a["stem"]["enunciado"]))
        save(p,r)
        print(cid,"núcleo",len(attempts),a["decision"],a.get("pre_jev",{}).get("scores",{}),flush=True)
    if "stem" not in r:
        r["status"]="nucleo_revisao_semantica" if any(x.get("pre_flags") for x in r["nucleus_attempts"]) else "nucleo_bloqueado_rf"
        save(p,r);return r
    if "reference2" not in r:
        t=time.perf_counter()
        try:r["reference2"]=rag(spec,stem=r["stem"]).to_dict();r["rag2_status"]="recuperado"
        except ValueError as exc:r.update(status="sem_evidencia_rag2",rag2_status="sem_evidencia",error=str(exc))
        r["rag2_seconds"]=round(time.perf_counter()-t,5);save(p,r)
        if r["status"]!="em_andamento":return r
    r["status"]="preparado";save(p,r);return r

def extra_report():
    from collections import Counter
    fs=[read(p) for p in sorted((OUT/"fixtures").glob("Q*.json"))]
    ats=[a for f in fs for a in f.get("nucleus_attempts",[])]
    calls=[a["pre_jev"] for a in ats if "pre_jev" in a]
    usage=[c.get("usage") or {} for c in calls]
    costs=[u["cost"] for u in usage if isinstance(u.get("cost"),(int,float))]
    result={"nucleos_registrados":len(fs),"estados":dict(Counter(f.get("status") for f in fs)),
            "tentativas_llm":len(ats),"reparos_semanticos":sum(a.get("decision")=="reparo_semantico" for a in ats),
            "decisoes":dict(Counter(a.get("decision","pendente") for a in ats)),
            "flags_semanticas":dict(Counter(x["codigo"] for a in ats for x in a.get("pre_flags",[]))),
            "jev_pre_chamadas":len(calls),"jev_pre_segundos":sum(c.get("seconds",0) for c in calls),
            "jev_pre_tokens_entrada":sum(u.get("input_tokens",0) or 0 for u in usage),
            "jev_pre_tokens_saida":sum(u.get("output_tokens",0) or 0 for u in usage),
            "jev_pre_custo_reportado":sum(costs) if costs else None,"jev_pre_chamadas_com_custo":len(costs),
            "nota":"Pré-validação usa escores de defeito >=0,60 como gatilho exploratório de reparo, sem equivalência à aprovação final. Estas chamadas são adicionais às métricas JEV de SLM/montagem."}
    save(REPORT/"prevalidacao_nucleo.json",result);print(json.dumps(result,ensure_ascii=False,indent=2))

def selftest():
    import campanha_dissertacao_v2 as v2
    v2.selftest()
    assert set(prestate({"enunciado":"x","resposta_correta":"y","explicacao":"z"}))=={"enunciado","resposta_proposta"}
    assert not defects({"scores":{k:.2 for k in DEFECTS}})
    assert len(defects({"scores":{k:.6 for k in DEFECTS}}))==3
    assert len(defects({"scores":{k:.59 for k in DEFECTS}}))==0
    print("OK: pré-validação, defeitos positivos, limiar de reparo e ausência de explicação (simulados).")

def main():
    if "--testar" in sys.argv:return selftest()
    import campanha_dissertacao_v2 as v2
    v2.OUT=OUT;v2.REPORT=REPORT;v2.ABLATION=ABLATION
    if "--resumo" not in sys.argv:
        import campanha_original_hibrida as orig
        import executar as c2
        import reavaliar_opencode as oc
        key=os.getenv("OPENCODE_API_KEY","").strip()
        if not key:raise RuntimeError("Configure OPENCODE_API_KEY.")
        c2.SYSTEM+=SLM_ADD
        orig.prepare=lambda cid,original,rag,gen,known,protocol:prepare(orig,oc,key,cid,original,rag,gen,known,protocol)
    started=time.time()
    elapsed_start=time.perf_counter()
    status="interrompida"
    try:
        v2.main();status="concluida"
    finally:
        if OUT.exists():
            with (OUT/"sessoes-v3.jsonl").open("a",encoding="utf-8") as log:
                log.write(json.dumps({"args":sys.argv[1:],"inicio_epoch":started,"fim_epoch":time.time(),
                    "segundos_parede":round(time.perf_counter()-elapsed_start,4),"estado":status},ensure_ascii=False)+"\n")
            extra_report()
if __name__=="__main__":
    main()
