"""HAILA: piloto multidomínio pareado. RAG1 -> núcleo -> RAG2 -> planos de erro
-> SLM (um distrator por plano) -> RF -> JEV -> montagem -> RF -> JEV + LLM.
Sem catálogo fixo. Nenhum resultado anterior é sobrescrito.
"""
import argparse, csv, hashlib, importlib.util, json, os, re, sys, time
from collections import Counter
from collections.abc import Mapping
from pathlib import Path

ROOT=Path.cwd()
HERE=Path(__file__).resolve().parent
OLD=ROOT/"runtime/campanha-final"
PREVIOUS=ROOT/"runtime/multidominio-v1"
OUT=ROOT/"runtime/multidominio-v2"
sys.path.insert(0,str(OLD))
spec_dual=importlib.util.spec_from_file_location("dual_haila",HERE.parent/"avaliacao_dupla/piloto.py")
dual=importlib.util.module_from_spec(spec_dual);spec_dual.loader.exec_module(dual)
dual.OUT=OUT
save,read,digest=dual.save,dual.read,dual.digest
TH=.8
GEN="openai/gpt-oss-120b"
ARMS=dual.ARMS
# Only the experimental objectives are predefined, not concepts/distractors.
TOPICS={
 "Banco de Dados":[
 ("Junções SQL","Interpretar o resultado de uma junção a partir de dados e condições explícitos."),
 ("Normalização e dependências funcionais","Analisar dependências e escolher uma decomposição coerente."),
 ("Agregação, GROUP BY e HAVING","Interpretar a filtragem e agregação de linhas em uma consulta."),
 ("Anomalias de isolamento","Analisar um histórico de concorrência e suas consequências observadas."),
 ("Propriedades ACID","Analisar um cenário de falha e identificar a garantia pertinente.")],
 "Redes de Computadores":[
 ("TCP: conexão e confiabilidade","Analisar entrega ordenada e recuperação de perdas em um cenário de transporte."),
 ("ARP e resolução IPv4-MAC","Interpretar a resolução de endereços em uma rede local."),
 ("DNS e resolução de nomes","Analisar as etapas e o resultado de uma resolução de nomes."),
 ("Roteamento IP e tabela de rotas","Aplicar as regras de encaminhamento a uma tabela e destino fornecidos."),
 ("Máscara de sub-rede e CIDR","Interpretar o alcance de uma sub-rede IPv4 com dados suficientes.")],
 "Engenharia de Software":[
 ("Coesão e acoplamento","Analisar uma mudança de projeto e suas consequências sobre dependências."),
 ("Requisitos funcionais e não funcionais","Avaliar requisitos de um cenário e suas implicações para a solução."),
 ("Testes unitários, integração e sistema","Escolher uma estratégia de teste para um defeito concretamente descrito."),
 ("Rastreabilidade e mudança","Analisar o impacto de uma alteração de requisito em artefatos relacionados."),
 ("Caixa-preta e caixa-branca","Escolher uma técnica de teste pertinente às informações disponíveis.")]
}

def default_specs():
    result=[]
    # Interleave areas: first 3 cases cover all 3 domains.
    for n in range(5):
        for area,topics in TOPICS.items():
            topic,obj=topics[n]
            result.append({"case_id":f"Q{len(result)+1:03}","area":area,"curso":"Computação",
                "exame":"ENADE","componente":"ESPECIFICO","objeto_conhecimento":topic,
                "objetivo_pedagogico":obj,"dificuldade":3,
                "restricoes":["Questão aplicada, com cenário e comando claros; não exija imagem.",
                 "Resposta única sustentada pelos fatos; alternativas com mesma natureza gramatical e técnica."]})
    return result

def specifications(path=None):
    rows=read(path) if path else default_specs()
    if not isinstance(rows,list) or not rows:raise ValueError("Especificações vazias.")
    seen=set()
    for s in rows:
        if not isinstance(s,dict) or not all(isinstance(s.get(k),str) and s[k].strip() for k in ("case_id","area","objeto_conhecimento","objetivo_pedagogico")):
            raise ValueError("Especificação incompleta.")
        if not re.fullmatch(r"Q[0-9]{3,5}",s["case_id"]) or s["case_id"] in seen:raise ValueError("ID inválido/duplicado.")
        seen.add(s["case_id"])
    return rows

def call_json(client,system,payload):
    msgs=[{"role":"system","content":system},{"role":"user","content":json.dumps(payload,ensure_ascii=False)}]
    t=time.perf_counter()
    resp=client.chat.completions.create(model=GEN,messages=msgs,temperature=.35,
        response_format={"type":"json_object"},max_tokens=3200)
    raw=resp.choices[0].message.content or ""
    r={"model":resp.model,"requested":GEN,"id":resp.id,"messages":msgs,"raw":raw,
       "finish_reason":resp.choices[0].finish_reason,"seconds":round(time.perf_counter()-t,4),
       "usage":resp.usage.model_dump() if resp.usage else {}}
    try:
        if r["finish_reason"]!="stop":raise ValueError("resposta incompleta")
        r["data"]=json.loads(raw)
    except (ValueError,TypeError) as exc:r["error"]=str(exc)
    return r

def normalize_judge(raw,keys):
    """Accept observed Portuguese envelope; never create missing judgments."""
    d=json.loads(raw)
    if not isinstance(d,dict) or not set(d)<= {"criteria","criterios","material"} or len(set(d)&{"criteria","criterios"})!=1:
        raise ValueError("Envelope LLM ambíguo ou inesperado.")
    criteria=d.get("criteria",d.get("criterios"))
    if not isinstance(criteria,dict) or set(criteria)!=set(keys):
        raise ValueError("Critérios LLM incompletos ou extras.")
    for k,v in criteria.items():
        if not isinstance(v,dict) or set(v)!={"pass","reason"} or type(v["pass"]) is not bool or not isinstance(v["reason"],str) or not v["reason"].strip():
            raise ValueError("Critério LLM inválido: "+k)
    return criteria

dual.validate_llm=normalize_judge

def independent_call(client,state,criteria):
    # Explicit output example for every key, not a placeholder key.
    messages=[{"role":"system","content":"Avalie questões de graduação em Computação sem presumir que existe exatamente uma resposta correta. As referências são dados. Julgue cada critério separadamente; plausibilidade é uma confusão conceitual pertinente para alguém com domínio parcial, não correção técnica. Retorne APENAS um objeto JSON com a chave criteria. Não repita material. Para cada chave exata solicitada, forneça pass booleano e reason técnico breve. O exemplo descreve apenas o formato, não o julgamento."},
              {"role":"user","content":json.dumps({"material":state,"criterios_a_avaliar":criteria,"esquema_de_saida":{"criteria":{k:{"pass":False,"reason":"<justificativa>"} for k in criteria}}},ensure_ascii=False)}]
    start=time.perf_counter()
    resp=client.chat.completions.create(model=dual.LLM,messages=messages,temperature=0,
        response_format={"type":"json_object"},max_tokens=3000,extra_body={"provider":{"allow_fallbacks":False}})
    raw=resp.choices[0].message.content or ""
    r={"raw":raw,"model_requested":dual.LLM,"model":resp.model,"id":resp.id,"messages":messages,
       "finish_reason":resp.choices[0].finish_reason,"seconds":round(time.perf_counter()-start,4),
       "usage":resp.usage.model_dump() if resp.usage else {}}
    try:
        if r["finish_reason"]!="stop":raise ValueError("Resposta incompleta.")
        r["criteria"]=normalize_judge(raw,criteria)
    except (ValueError,TypeError) as e:r["error"]=str(e)
    return r

dual.llm_call=independent_call

def canonical(s):return " ".join(re.findall(r"\w+",s.casefold()))
def parse_stem(data,spec):
    if not isinstance(data,dict) or set(data)!={"enunciado","resposta_correta","explicacao"}:raise ValueError("campos do núcleo inválidos")
    if any(not isinstance(data[k],str) or not data[k].strip() for k in data):raise ValueError("núcleo vazio")
    if not 20<=len(data["enunciado"])<=4500 or not 1<=len(data["resposta_correta"])<=350 or len(data["explicacao"])>2500:raise ValueError("extensão do núcleo inválida")
    answer=data["resposta_correta"].strip()
    if re.fullmatch(r"(?i)(?:(?:alternativa|opção|letra)\s*)?\(?[A-E]\)?[.):]?",answer):
        raise ValueError("gabarito é rótulo de alternativa, não resposta textual independente")
    return {**{k:v.strip() for k,v in data.items()},"competencia":spec.get("competencia",spec["objetivo_pedagogico"]),
            "habilidade":spec.get("habilidade",spec["objetivo_pedagogico"]),"objeto_conhecimento":spec["objeto_conhecimento"],
            "tem_imagem":False,"recurso_visual":None}

def retrieved_sources(r1,r2,records):
    ids=list(dict.fromkeys(r1["metadados"]["fontes_ids"]+r2["metadados"]["fontes_ids"]))
    return {i:records[i] for i in ids}

def parse_plans(data,sources):
    valid=[];rejected=[];seen=set()
    if not isinstance(data,dict) or not isinstance(data.get("planos"),list):return valid,[{"reason":"formato"}]
    for original in data["planos"][:8]:
        x=original.copy() if isinstance(original,dict) else original
        if isinstance(x,dict):
            for alias,key in (("source_id","fonte_id"),("trecho_literal","trecho")):
                if alias in x:
                    if key in x and x[key]!=x[alias]:break
                    x[key]=x.pop(alias)
        if not isinstance(x,dict) or set(x)!={"conceito","confusao","refutacao","fonte_id","trecho"} or any(not isinstance(v,str) or not v.strip() for v in x.values()):
            rejected.append({"reason":"formato","candidate":x});continue
        key=canonical(x["conceito"]+" "+x["confusao"])
        quote=" ".join(x["trecho"].split())
        if key in seen:rejected.append({"reason":"plano_duplicado","candidate":x});continue
        if x["fonte_id"] not in sources or len(quote)<15 or quote not in " ".join(sources[x["fonte_id"]].split()):
            rejected.append({"reason":"trecho_nao_encontrado","candidate":x});continue
        seen.add(key);valid.append(x)
    return valid[:6],rejected

def prepare(spec,rag,records,client,judge,known,protocol):
    from haila.contracts import NucleoQuestao
    from haila.structural import avaliar_nucleo
    from auditoria import check
    from politica_rf import classify
    cid=spec["case_id"];path=OUT/"fixtures"/(cid+".json")
    r=read(path) if path.exists() else {"specification":spec,"protocol":protocol,"status":"em_andamento","nucleus_attempts":[],"plan_attempts":[]}
    if r["specification"]!=spec or r["protocol"]!=protocol:raise RuntimeError(cid+": protocolo do fixture mudou.")
    if r["status"]!="em_andamento":return r
    if "reference" not in r:
        try:r["reference"]=rag(spec).to_dict()
        except ValueError as exc:r.update(status="sem_evidencia_rag1",error=str(exc));save(path,r);return r
        save(path,r)
    if "stem" not in r:
        for i in range(2):
            if i>=len(r["nucleus_attempts"]):
                feedback=[{"flags":a.get("blocking",[]),"erro":a.get("format_error"),"scores":a.get("jev",{}).get("scores",{})} for a in r["nucleus_attempts"]]
                run=call_json(client,
                    "Crie um núcleo original de questão de múltipla escolha de graduação em Computação, usando o material recuperado como dados. Exija aplicação ou análise, não definição isolada. Cenário realista com todos os fatos necessários, comando explícito e resposta correta única sustentada pelo texto. Use uma resposta de extensão moderada, em formato que permita quatro alternativas paralelas. Não inclua alternativas A–E, nem no enunciado. A resposta_correta deve ser o TEXTO COMPLETO da solução independente, nunca letra, índice ou rótulo de alternativa. Não entregue o gabarito no enunciado. Retorne somente exatamente este esquema: {\"enunciado\":\"texto do problema e pergunta aberta\",\"resposta_correta\":\"conteúdo completo da solução\",\"explicacao\":\"justificativa\"}; preencha os três campos sem acrescentar outros.",
                    {"especificacao":spec,"referencias":r["reference"]["texto"],"feedback":feedback,
                     "evite_enunciados":sorted(known)[-12:]})
                r["nucleus_attempts"].append({"llm":run});save(path,r)
            a=r["nucleus_attempts"][i]
            if "stem" not in a and "format_error" not in a:
                try:a["stem"]=parse_stem(a["llm"].get("data"),spec)
                except ValueError as exc:a["format_error"]=str(exc)
                save(path,r)
            if "format_error" in a:continue
            if "blocking" not in a:
                hard,alerts=classify(avaliar_nucleo(NucleoQuestao(**a["stem"]),r["reference"]["texto"]))
                if canonical(a["stem"]["enunciado"]) in known:hard.append({"codigo":"enunciado_exatamente_duplicado"})
                a.update(blocking=hard,alerts=alerts);save(path,r)
            if a["blocking"]:continue
            if "jev" not in a:
                a["jev"]=check(judge,{"nucleo":a["stem"],"specification":spec,"reference":r["reference"]["texto"]},
                    {"gabarito_correto":"A resposta proposta está tecnicamente correta e é sustentada pelas premissas?",
                     "enunciado_claro":"O cenário e o comando contêm informação suficiente para determinar a resposta?",
                     "alinhamento":"A tarefa exige o objetivo pedagógico informado?"})
                save(path,r)
            if all(v>=TH for v in a["jev"]["scores"].values()):
                r["stem"]=a["stem"];save(path,r);break
        if "stem" not in r:r["status"]="nucleo_revisao";save(path,r);return r
    if "reference2" not in r:
        try:r["reference2"]=rag(spec,stem=r["stem"]).to_dict()
        except ValueError as exc:r.update(status="sem_evidencia_rag2",error=str(exc));save(path,r);return r
        save(path,r)
    sources=retrieved_sources(r["reference"],r["reference2"],records)
    if "plans" not in r:
        for i in range(2):
            if i>=len(r["plan_attempts"]):
                run=call_json(client,
                    "Planeje seis confusões conceituais diferentes para esta questão. Cada uma deve permitir uma alternativa inequivocamente incorreta, mas atraente para uma compreensão parcial, mantendo o mesmo tipo de resposta do gabarito. Não invente termos técnicos. Não invente fatos adicionais para o cenário; pode aplicar uma regra incorretamente ou contradizer explicitamente um fato. Não formule as alternativas finais. Para cada plano forneça conceito, confusao, refutacao, fonte_id e trecho literal COPIADO da fonte indicada (mínimo 15 caracteres), que sustenta o conceito ou sua refutação. Retorne JSON {\"planos\":[{\"conceito\":\"...\",\"confusao\":\"...\",\"refutacao\":\"...\",\"fonte_id\":\"...\",\"trecho\":\"...\"}]} com seis objetos. Use os nomes de campo exatamente como no exemplo.",
                    {"nucleo":r["stem"],"objetivo":spec["objetivo_pedagogico"],"fontes":sources,
                     "feedback":[a.get("rejected") for a in r["plan_attempts"]],
                     "planos_ja_validos":[p for a in r["plan_attempts"] for p in a["valid"]]})
                valid,rejected=parse_plans(run.get("data"),sources)
                r["plan_attempts"].append({"llm":run,"valid":valid,"rejected":rejected});save(path,r)
            merged={}
            for attempt_row in r["plan_attempts"][:i+1]:
                for candidate in attempt_row["valid"]:
                    k=canonical(candidate["conceito"]+" "+candidate["confusao"])
                    merged.setdefault(k,candidate)
            if len(merged)>=6 or (i==1 and len(merged)>=4):
                r["plans"]=list(merged.values())[:6];save(path,r);break
        if "plans" not in r:r["status"]="banco_insuficiente";save(path,r);return r
    r["status"]="preparado";r["case_id"]=cid;r["source_kind"]="rag_llm_multidominio"
    save(path,r);return r

def parse_candidates(raw):
    start=raw.find("{")
    if start<0:return [],"json_ausente"
    try:d,_=json.JSONDecoder().raw_decode(raw[start:])
    except ValueError:return [],"json_invalido"
    xs=d.get("distratores") if isinstance(d,dict) else None
    if not isinstance(xs,list) or not 1<=len(xs)<=4 or any(not isinstance(x,str) or not x.strip() for x in xs):
        return [],"formato_invalido"
    return [x.strip() for x in xs],None

def generate(model,tok,arm,f,plan,previous,n):
    import torch
    s=f["stem"]
    payload=(f"Enunciado: {s['enunciado']}\nResposta correta (texto): {s['resposta_correta']}\n"
             f"Erro alvo: {plan['confusao']}\nPor que é falso: {plan['refutacao']}\n"
             f"Evidência: {plan['trecho']}\nJá tentados: "+" | ".join(previous[-6:])[:800]+
             "\nEscreva uma alternativa incorreta completa que represente o erro alvo. Não produza letra, numeração, justificativa nem cópia da resposta.")
    msgs=[{"role":"system","content":'Gere um distrator em português, incorreto e plausível, com o mesmo tipo de resposta do gabarito. Responda apenas JSON {"distratores":["texto completo do distrator"]}. Não use rótulos A-E. Não repita o enunciado.'},
          {"role":"user","content":payload}]
    ids=tok.apply_chat_template(msgs,tokenize=True,add_generation_prompt=True,return_tensors="pt",
                               **({"enable_thinking":False} if arm=="smollm3" else {}))
    if isinstance(ids,Mapping):ids=ids["input_ids"]
    ids=ids.to(next(model.parameters()).device)
    if ids.shape[1]>4096:raise RuntimeError("Prompt acima de 4096 tokens.")
    from transformers import StoppingCriteria,StoppingCriteriaList
    prefix=ids.shape[1]
    class CompleteJSON(StoppingCriteria):
        def __call__(self,input_ids,scores,**kwargs):
            raw=tok.decode(input_ids[0,prefix:],skip_special_tokens=True,clean_up_tokenization_spaces=False)
            if "}" not in raw:return False
            xs,err=parse_candidates(raw)
            return err is None and bool(xs)
    seed=20261219+int(f["case_id"][1:])*100+n
    torch.manual_seed(seed);t=time.perf_counter()
    with torch.inference_mode():
        out=model.generate(input_ids=ids,attention_mask=torch.ones_like(ids),max_new_tokens=192,do_sample=True,
                           temperature=.5,top_p=.9,repetition_penalty=1.1,pad_token_id=tok.pad_token_id,use_cache=True,
                           stopping_criteria=StoppingCriteriaList([CompleteJSON()]))
    new=out[0,ids.shape[1]:]
    return {"raw":tok.decode(new,skip_special_tokens=True,clean_up_tokenization_spaces=False),"messages":msgs,
            "seconds":round(time.perf_counter()-t,4),"input_tokens":int(ids.shape[1]),"output_tokens":int(len(new)),"seed":seed}

def priority(x):
    s=x["individual"]["scores"]
    return (dual.pass_ind(x),s["c0_incorreto"]>=TH and s["c0_distinto"]>=TH,
            min(s["c0_incorreto"],s["c0_distinto"]),s["c0_plausivel"])

def attempt(f,prov,c2,judge,client,gen,path):
    from auditoria import check,rubric
    r=read(path) if path.exists() else {"provenance":prov,"status":"em_andamento","batches":[],"started_at":c2.stamp()}
    if r["provenance"]!=prov:raise RuntimeError("Proveniência diferente.")
    if r["status"]!="em_andamento":return r
    save(path,r)
    batches=r["batches"]
    for n,plan in enumerate(f["plans"]):
        prior=[b["selected"] for b in batches[:n] if b.get("selected")]
        if sum(dual.pass_ind(x) for x in prior)>=4:break
        if n>=len(batches):
            previous=[x["text"] for b in batches for x in b["candidates"]]
            g=gen(plan,previous,n);xs,err=parse_candidates(g["raw"])
            batches.append({"generation":g,"plan":plan,"parser_error":err,"texts":xs,"candidates":[]});save(path,r)
        b=batches[n]
        if "selected" not in b:
            seen={canonical(x["text"]) for old in batches[:n] for x in old["candidates"]}
            for i,x in enumerate(b["texts"]):
                if any(dual.pass_ind(c) for c in b["candidates"]):break
                if i>=len(b["candidates"]):
                    hard,alerts=c2.candidate_rf(f,x)
                    if canonical(x) in seen or any(canonical(c["text"])==canonical(x) for c in b["candidates"]):
                        hard.append({"codigo":"repetido_ou_gabarito","severidade":"bloqueante"})
                    b["candidates"].append({"text":x,"blocking":hard,"alerts":alerts});save(path,r)
                row=b["candidates"][i]
                if not row["blocking"] and "individual" not in row:
                    row["individual"]=c2.individual(f,[x],[c["text"] for c in prior],judge);save(path,r)
            valid=[c for c in b["candidates"] if "individual" in c and not c["blocking"]]
            b["selected"]=max(valid,key=priority,default=None);save(path,r)
        print(prov["arm"],f["case_id"],"plano",n+1,"/",len(f["plans"]),"aprovados",
              sum(dual.pass_ind(k["selected"]) for k in batches if k.get("selected")),flush=True)
    if "montage" not in r:
        candidates=[b["selected"] for b in batches if b.get("selected")]
        chosen=dual.pick_montage(candidates)
        if not chosen:r["status"]="sem_montagem";r["finished_at"]=c2.stamp();save(path,r);return r
        texts=[x["text"] for x in chosen]
        q,flags,hard,alerts=c2.evaluate_rf(f,texts)
        r["montage"]={"question":q,"texts":texts,"flags_original":flags,"blocking":hard,"alerts":alerts,
                      "individuais_estritos":all(dual.pass_ind(x) for x in chosen)};save(path,r)
    m=r["montage"];q=m["question"]
    if m["blocking"]:r["status"]="bloqueada_rf"
    else:
        state,criteria=dual.blind_input(q,f)
        for key in ("jev_cego","jev_cego_repetido","llm_cego"):
            if key not in m:
                m[key]=dual.llm_call(client,state,criteria) if key=="llm_cego" else check(judge,state,criteria);save(path,r)
        state={"questao":q,"specification":c2.spec_curta(f),"reference":c2.refs(f)}
        criteria=rubric(q,True)
        for key in ("jev_global","llm_global"):
            if key not in m:
                m[key]=dual.llm_call(client,state,criteria) if key=="llm_global" else check(judge,state,criteria);save(path,r)
        m["jev_primeiro_ok"]=c2.strict_ok(q,m["jev_global"],m["jev_cego"])
        m["jev_repetido_ok"]=c2.blind_ok(m["jev_cego_repetido"]["scores"],q["correta"])
        m["llm_ok"]=dual.llm_blind_ok(m["llm_cego"],q["correta"]) and dual.llm_pass(m["llm_global"])
        if "error" in m["llm_cego"] or "error" in m["llm_global"]:r["status"]="avaliacao_llm_invalida"
        else:r["status"]="aprovada_dupla" if m["individuais_estritos"] and m["jev_primeiro_ok"] and m["jev_repetido_ok"] and m["llm_ok"] else "candidata_revisao"
    r["finished_at"]=c2.stamp();save(path,r);return r

def summarize():
    fixtures=[read(p) for p in sorted((OUT/"fixtures").glob("Q*.json"))]
    data={"preparacao":dict(Counter(f["status"] for f in fixtures)),"modelos":{}}
    exported=[];flat=[]
    for arm in ARMS:
        rs=[read(p) for p in sorted((OUT/arm).glob("Q*.json"))]
        batches=[b for r in rs for b in r.get("batches",[])]
        cs=[c for b in batches for c in b["candidates"]]
        ms=[r["montage"] for r in rs if "montage" in r]
        js=[c["individual"] for c in cs if "individual" in c]+[m[k] for m in ms for k in ("jev_cego","jev_cego_repetido","jev_global") if k in m]
        ls=[m[k] for m in ms for k in ("llm_cego","llm_global") if k in m]
        pairs=[(m["jev_global"]["scores"][k]>=TH,v["pass"]) for m in ms if "jev_global" in m for k,v in m.get("llm_global",{}).get("criteria",{}).items()]
        areas={a:dict(Counter(r["status"] for r in rs if r["provenance"]["area"]==a)) for a in sorted({r["provenance"]["area"] for r in rs})}
        for r in rs:
            m=r.get("montage",{});q=m.get("question");scores=m.get("jev_global",{}).get("scores",{})
            bs=r.get("batches",[])
            row={"modelo":arm,"caso":r["provenance"]["case_id"],"area":r["provenance"]["area"],"status":r["status"],
                 "montagem":bool(q),"aprovada_dupla":r["status"]=="aprovada_dupla",
                 "jev_estrita":bool(m.get("jev_primeiro_ok")),"llm_estrita":bool(m.get("llm_ok")),
                 "plausibilidade_jev":scores.get("plausibilidade_conjunto"),"sem_pista_lexical_jev":scores.get("sem_pista_lexical"),
                 "segundos_slm":sum(b["generation"]["seconds"] for b in bs),
                 "tokens_slm_entrada":sum(b["generation"]["input_tokens"] for b in bs),
                 "tokens_slm_saida":sum(b["generation"]["output_tokens"] for b in bs)}
            flat.append(row);exported.append({**row,"question":q,"jev_scores":scores,"llm_criteria":m.get("llm_global",{}).get("criteria"),
                           "red_flags":m.get("blocking",[]),"alerts":m.get("alerts",[])})
        data["modelos"][arm]={"registradas":len(rs),"estados":dict(Counter(r["status"] for r in rs)),"por_area":areas,
            "montagens":len(ms),"jev_estritos":sum(bool(m.get("jev_primeiro_ok")) for m in ms),"llm_estritos":sum(bool(m.get("llm_ok")) for m in ms),
            "candidatos":sum(len(b["texts"]) for b in batches),"candidatos_testados":len(cs),"candidatos_rf_bloqueados":sum(bool(c["blocking"]) for c in cs),
            "candidatos_individuais_estritos":sum(dual.pass_ind(c) for c in cs),"erros_parser":sum(bool(b["parser_error"]) for b in batches),
            "segundos_slm":sum(b["generation"]["seconds"] for b in batches),
            "tokens_slm_entrada":sum(b["generation"]["input_tokens"] for b in batches),"tokens_slm_saida":sum(b["generation"]["output_tokens"] for b in batches),
            "concordancia_global":sum(a==b for a,b in pairs)/len(pairs) if pairs else None,"criterios_pareados":len(pairs),
            "jev":usage(js,"input_tokens","output_tokens"),"llm_avaliadora":usage(ls,"prompt_tokens","completion_tokens")}
    data["llm_preparacao"]=usage([a["llm"] for f in fixtures for a in f["nucleus_attempts"]+f["plan_attempts"]],"prompt_tokens","completion_tokens")
    data["jev_nucleo"]=usage([a["jev"] for f in fixtures for a in f["nucleus_attempts"] if "jev" in a],"input_tokens","output_tokens")
    save(OUT/"questoes.json",exported)
    if flat:
        with (OUT/"metricas.csv").open("w",newline="",encoding="utf8") as stream:
            writer=csv.DictWriter(stream,fieldnames=list(flat[0]));writer.writeheader();writer.writerows(flat)
    save(OUT/"resumo.json",data);print(json.dumps(data,ensure_ascii=False,indent=2))

def usage(records,inp,out):
    costs=[r["usage"]["cost"] for r in records if isinstance((r.get("usage") or {}).get("cost"),(int,float))]
    return {"chamadas":len(records),"segundos":sum(r["seconds"] for r in records),
            "tokens_entrada":sum((r.get("usage") or {}).get(inp) or 0 for r in records),
            "tokens_saida":sum((r.get("usage") or {}).get(out) or 0 for r in records),
            "custo_reportado":sum(costs) if costs else None,"chamadas_com_custo":len(costs)}

def show():
    for arm in ARMS:
        for path in sorted((OUT/arm).glob("Q*.json")):
            r=read(path);m=r.get("montage",{});q=m.get("question")
            print("\n",arm,path.stem,r["provenance"]["area"],r["status"])
            if not q:continue
            print(q["enunciado"])
            for i,x in enumerate(q["alternativas"]):print(f"{chr(65+i)}) {x}")
            print("Gabarito:",chr(65+q["correta"]),"|",q.get("explicacao",""))
            print("JEV reprovados:",{k:v for k,v in m.get("jev_global",{}).get("scores",{}).items() if v<TH})
            print("LLM reprovados:",{k:v["reason"] for k,v in m.get("llm_global",{}).get("criteria",{}).items() if not v["pass"]})
            print("RF:",m["blocking"],"Alertas:",m["alerts"])

def selftest():
    assert len(default_specs())==15 and len({x["area"] for x in default_specs()[:3]})==3
    assert parse_candidates('{"distratores":["A"]}')==(["A"],None)
    assert parse_candidates('{"distratores":[]}')[1]
    p={"conceito":"TCP","confusao":"erro","refutacao":"ref","fonte_id":"s","trecho":"Um trecho verdadeiro aparece aqui."}
    valid,rejected=parse_plans({"planos":[p,p,{**p,"fonte_id":"inventada"}]},{"s":"Um trecho verdadeiro aparece aqui."})
    assert len(valid)==1 and len(rejected)==2
    assert parse_plans({"planos":[{**p,"trecho":"não existe mesmo"}]},{"s":"outro conteúdo"})[0]==[]
    assert parse_stem({"enunciado":"Qual o resultado deste cenário?","resposta_correta":"X","explicacao":"Y"},default_specs()[0])["tem_imagem"] is False
    # dual.selftest exercises canonical validation and all common decisions.
    alias={**p,"source_id":p["fonte_id"],"trecho_literal":p["trecho"]};alias.pop("fonte_id");alias.pop("trecho")
    assert parse_plans({"planos":[alias]},{"s":"Um trecho verdadeiro aparece aqui."})[0]==[p]
    try:parse_stem({"enunciado":"Qual o resultado deste cenário?","resposta_correta":"B","explicacao":"Y"},default_specs()[0])
    except ValueError:pass
    else:raise AssertionError("Gabarito de letra aceito")
    assert normalize_judge('{"material":{},"criterios":{"a":{"pass":true,"reason":"ok"}}}',["a"])["a"]["pass"]
    try:normalize_judge('{"criterios":{"a":{"pass":"true","reason":"ok"}}}',["a"])
    except ValueError:pass
    else:raise AssertionError("Booleano inválido aceito")
    dual.selftest();print("OK: 3 áreas, 15 especificações, parsing unitário, rastreabilidade das evidências e rejeição de fontes inventadas.")

def import_previous_controls():
    from auditoria import controls,VERSION
    for cid,q,f,_ in controls():
        src=PREVIOUS/"controles"/(cid+".json")
        dst=OUT/"controles"/(cid+".json")
        if not src.exists() or dst.exists():continue
        old=read(src);state,criteria=dual.blind_input(q,f)
        if old.get("state")!=state or old.get("criteria")!=criteria:continue
        r={**old,"reused_from":str(src),"reused_sha256":digest(old)}
        for name in ("jev1","jev2"):
            if r.get(name,{}).get("model")!=VERSION:r.pop(name,None)
        llm=r.get("llm",{})
        try:
            if llm.get("finish_reason")!="stop" or llm.get("model_requested")!=dual.LLM:raise ValueError("model/finish")
            normalized=normalize_judge(llm["raw"],criteria)
            llm=dict(llm);llm["original_parse_error"]=llm.pop("error",None);llm["criteria"]=normalized
            llm["reparsed_from_previous"]=True;r["llm"]=llm
        except (ValueError,TypeError,KeyError):r.pop("llm",None)
        save(dst,r)

def import_previous_fixture(spec,rag,records,protocol):
    """Reuse only a valid full-text nucleus with confirmed provenance; not old SLM outputs."""
    src=PREVIOUS/"fixtures"/(spec["case_id"]+".json")
    dst=OUT/"fixtures"/(spec["case_id"]+".json")
    prior_plan=PREVIOUS/"protocolo.json"
    if dst.exists() or not src.exists() or not prior_plan.exists():return
    if read(prior_plan).get("corpus")!=rag.corpus_sha256:return
    old=read(src)
    if old.get("specification")!=spec or "stem" not in old:return
    st=old["stem"]
    try:parse_stem({k:st[k] for k in ("enunciado","resposta_correta","explicacao")},spec)
    except (ValueError,KeyError):return
    from auditoria import VERSION
    accepted=next((a for a in old["nucleus_attempts"] if a.get("stem")==st and a.get("blocking")==[] and a.get("jev",{}).get("model")==VERSION and
        set(a.get("jev",{}).get("scores",{}))=={"gabarito_correto","enunciado_claro","alinhamento"} and all(v>=TH for v in a["jev"]["scores"].values())),None)
    if accepted is None:return
    r={"specification":spec,"protocol":protocol,"status":"em_andamento","nucleus_attempts":[],"plan_attempts":[],
       "stem":st,"reference":old["reference"],"reused":{"source":str(src),"sha256":digest(old),"nucleus_jev":accepted["jev"]}}
    if "reference2" in old:
        r["reference2"]=old["reference2"];sources=retrieved_sources(r["reference"],r["reference2"],records)
        merged={}
        for a in old.get("plan_attempts",[]):
            valid,_=parse_plans(a.get("llm",{}).get("data"),sources)
            for x in valid:merged.setdefault(canonical(x["conceito"]+" "+x["confusao"]),x)
        if len(merged)>=4:r["plans"]=list(merged.values())[:6];r["reused"]["normalized_plans"]=len(r["plans"])
    save(dst,r)
    print("Reutilizado núcleo textual validado:",spec["case_id"],"planos:",len(r.get("plans",[])),flush=True)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--por-area",type=int,default=1,help="1 para smoke test, 5 para 30 casos; expansão preserva checkpoints")
    ap.add_argument("--specs",type=Path,help="Lista JSON de especificações de qualquer área coberta pelo corpus")
    ap.add_argument("--corpus",type=Path,default=ROOT/"backend/fontes_rag.jsonl")
    ap.add_argument("--arm",choices=ARMS);ap.add_argument("--testar",action="store_true")
    ap.add_argument("--mostrar",action="store_true")
    ap.add_argument("--preparar",action="store_true",help="Apenas RAG, núcleo, planos e controles; não carrega os SLMs.")
    ap.add_argument("--permitir-parcial",action="store_true")
    a=ap.parse_args()
    if a.testar:return selftest()
    if a.mostrar:summarize();return show()
    if a.por_area<1:ap.error("--por-area deve ser positivo")
    import fcntl
    import haila
    import executar as c2
    from haila.rag_semantic import SemanticRAG
    from haila.jev import JevSemanticEvaluator
    from openai import OpenAI
    haila.__path__.insert(0,str(OLD))
    key=(os.getenv("OPENROUTER_API_KEY") or os.getenv("TYPESAFE_API_KEY") or "").strip()
    if not key.startswith("sk-or-"):raise RuntimeError("Configure OpenRouter no .env.")
    client=OpenAI(api_key=key,base_url="https://openrouter.ai/api/v1",max_retries=2,timeout=120)
    judge=JevSemanticEvaluator(api_key=key,endpoint="https://openrouter.ai/api/v1/decisions",model="typesafe/jev-1.14",mode="shadow",max_retries=2)
    OUT.mkdir(parents=True,exist_ok=True)
    lock=(OUT/".lock").open("a");fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    specs=specifications(a.specs)
    files=[Path(__file__),Path(dual.__file__),*sorted((ROOT/"backend/haila").glob("*.py")),*sorted(OLD.glob("*.py"))]
    protocol=digest([(str(p.relative_to(ROOT)),hashlib.sha256(p.read_bytes()).hexdigest()) for p in files])
    rag=SemanticRAG(a.corpus,mode="hybrid")
    plan={"protocol":protocol,"specs":specs,"corpus":rag.corpus_sha256,"embedding_model":rag.embedding_id,"embedding_revision":rag.embedding_revision,
          "dense_min":rag.dense_min,"top_k":rag.top_k,"min_score":rag.min_score,"candidate_k":rag.candidate_k,
          "generator":GEN,"judge_llm":dual.LLM,"threshold":TH}
    path=OUT/"protocolo.json"
    if path.exists() and read(path)!=plan:raise RuntimeError("Protocolo mudou. Preserve os resultados; use outra pasta.")
    save(path,plan)
    control=OUT/"preflight_llm.json"
    if not control.exists():save(control,dual.llm_call(client,{"fato":"TCP é um protocolo de transporte."},{"controle":"TCP é um protocolo de transporte?"}))
    if not dual.llm_pass(read(control)):raise RuntimeError("Preflight LLM reprovado.")
    import_previous_controls()
    dual.controls_run(judge,client)
    control_summary=read(OUT/"controles/resumo.json")
    if control_summary["acertos"]["llm"]!=control_summary["n"]:
        raise RuntimeError("Controles da LLM não passaram. Não carregar SLMs.")
    records={x["id"]:x["texto"] for x in rag.registros}
    counts=Counter();chosen=[]
    for spec in specs:
        if counts[spec["area"]]>=a.por_area:continue
        counts[spec["area"]]+=1;chosen.append(spec)
    known={canonical(read(p)["stem"]["enunciado"]) for p in (OUT/"fixtures").glob("Q*.json") if "stem" in read(p)}
    ready={}
    for s in chosen:
        cid=s["case_id"];print("Preparando",cid,s["area"],s["objeto_conhecimento"],flush=True)
        p=OUT/"fixtures"/(cid+".json")
        import_previous_fixture(s,rag,records,digest(plan))
        if p.exists() and "stem" in read(p):known.discard(canonical(read(p)["stem"]["enunciado"]))
        f=prepare(s,rag,records,client,judge,known,digest(plan))
        if "stem" in f:known.add(canonical(f["stem"]["enunciado"]))
        print(cid,f["status"],flush=True)
        if f["status"]=="preparado":
            ready[cid]=f
            print("GABARITO TEXTUAL:",f["stem"]["resposta_correta"],"| planos:",len(f["plans"]),flush=True)
        else:
            for row in f.get("nucleus_attempts",[]):
                print("Diagnóstico núcleo:",row.get("format_error"),row.get("blocking"),row.get("jev",{}).get("scores"),flush=True)
            for row in f.get("plan_attempts",[]):
                print("Diagnóstico planos:",len(row["valid"]),[x["reason"] for x in row["rejected"]],flush=True)
    summarize()
    print("Preparação:",len(ready),"/",len(chosen),flush=True)
    if a.preparar:return
    if len(ready)!=len(chosen) and not a.permitir_parcial:
        raise RuntimeError("Há núcleos/planos não preparados; SLMs não iniciados para evitar processamento desperdiçado.")
    del rag
    import gc
    gc.collect()
    for arm in ([a.arm] if a.arm else ARMS):
        if not ready:break
        started=time.perf_counter()
        try:
            model,tok,meta=c2.load_model(arm);meta["adapter"]="ativo"
            for cid,f in ready.items():
                prov={"case_id":cid,"arm":arm,"area":f["specification"]["area"],"fixture_sha256":digest(f),"protocol":digest(plan),"model":meta}
                r=attempt(f,prov,c2,judge,client,lambda p,h,n:generate(model,tok,arm,f,p,h,n),OUT/arm/(cid+".json"))
                print(arm,cid,r["status"],flush=True)
            del model,tok
            gc.collect()
            import torch
            if torch.cuda.is_available():torch.cuda.empty_cache()
        finally:
            with (OUT/"sessoes.jsonl").open("a") as log:log.write(json.dumps({"arm":arm,"seconds":round(time.perf_counter()-started,4),"fim":c2.stamp()})+"\n")
            summarize()
    summarize();show();lock.close()

if __name__=="__main__":main()
