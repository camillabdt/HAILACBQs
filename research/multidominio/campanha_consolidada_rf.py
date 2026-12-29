#!/usr/bin/env python3
"""Campanha Studio pós-regressão. Iniciar na raiz HAILA; não altera resultados antigos."""
import argparse, collections, csv, fcntl, hashlib, json, re, statistics, sys
from pathlib import Path
from urllib.error import HTTPError, URLError
import campanha_studio_final as old
from haila.novos_controles import VERSION, flags_item

BASE=Path("runtime/campanha-consolidada-rf-v1")
SOURCE=Path("runtime/campanha-studio-final-v2-multidominio")
N=50
COMPLETE="GENERATION_COMPLETED"
NEW_VERSION="haila-controles-regressao-20261227-v1"

def digest(x):
    return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def plan():
    specs={}
    for i in range(1,N+1):
        cid=f"Q{i:03}"
        r=old.read(SOURCE/"casos"/(cid+".json"))
        if r.get("case_id")!=cid:
            raise ValueError("ID original divergente: "+cid)
        spec=dict(r["specification"])
        spec["solicitante_id"]="campanha-consolidada-rf-v1-"+cid
        if spec.get("max_tentativas")!=0 or spec.get("max_tentativas_distratores")!=0:
            raise ValueError("Política de tentativa divergente: "+cid)
        specs[cid]=spec
    return specs

def code_hashes():
    root=Path("backend/haila")
    names=["structural.py","novos_controles.py","generator.py","orchestrator.py",
           "redflags.py","hybrid.py","rag.py","rag_semantic.py","jev_repair.py","slm_config.py","api.py",
           "jury_v15/llm_judge.py","jury_v15/aggregator.py","jury_integration.py"]
    paths=[root/k for k in names]
    paths += [Path(__file__),Path(old.__file__)]
    hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    if VERSION!=NEW_VERSION or "HAILA_CONTROLES_REGRESSAO_20261227" not in (root/"structural.py").read_text():
        raise ValueError("Controles reforçados não instalados.")
    if "HAILA_FEEDBACK_CORRETIVO_CONSOLIDADO" not in (root/"generator.py").read_text():
        raise ValueError("Feedback corretivo não instalado.")
    return hashes

def protocol(url,specs):
    h=old.call(url,"/health")
    required={"generation_pipeline":"sustainable-quality-v4-directed-repair",
              "slm_backend":"qwen","slm_base_model":"Qwen/Qwen2.5-1.5B-Instruct",
              "slm_adapter_loaded":True,"slm_mode":"lora","rag_mode":"hybrid",
              "rag2_enabled":True,"deterministic_release_policy":"blocking_before_release_v3",
              "distractor_quality_gate":True,"distractor_memory":True,"distractor_rules":True,
              "deterministic_retry_policy":"until_clear_if_request_limits_zero","jev_enabled":False,
              "jury_profile_id":"haila-jury-llm-100-v1","llm_configured":True}
    for k,v in required.items():
        if h.get(k)!=v:
            raise ValueError(f"Configuração divergente em {k}: esperado {v!r}, obtido {h.get(k)!r}.")
    g=old.call(url,"/settings/groq")
    if g.get("modelo")!="openai/gpt-oss-120b" or not g.get("configured"):
        raise ValueError("Configure o núcleo GPT-OSS 120B antes de gerar.")
    r=h.get("jev_repair",{})
    if not r.get("enabled") or r.get("model")!="jev-1.13-free":
        raise ValueError("Configure o Jev de reparo da campanha original.")
    paths={}
    for field,files in (("slm_adapter_path",["adapter_config.json","adapter_model.safetensors"]),("rag_corpus",None)):
        path=Path(h[field])
        for p in ([path/f for f in files] if files else [path]):
            if not p.is_absolute():p=Path.cwd()/p
            if not p.is_file():raise ValueError(f"Arquivo da configuração ausente: {p}")
            with p.open("rb") as stream: paths[str(p)]=hashlib.file_digest(stream,"sha256").hexdigest()
    return {"campanha":"consolidada-rf-v1","planejadas":N,"specs_sha256":digest(specs),
            "controle":VERSION,"hashes_codigo":code_hashes(),"hashes_artefatos":paths,
            "configuracao":{k:h[k] for k in required if k!="llm_configured"},
            "build":h.get("build"),"jev_repair":{k:r.get(k) for k in ("enabled","model","mode")},
            "llm_esperada":"openai/gpt-oss-120b"}

def csv_write(path,rows,fields):
    tmp=path.with_suffix(".tmp")
    with tmp.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
    tmp.replace(path)

def natureza(f):
    code=f.get("code") or ""
    if code in {"lote_sem_candidato_utilizavel","auditoria_qualidade_distratores_inconclusiva"}:
        return "operacional"
    if code in {"distrator_segunda_resposta","distrator_equivalente_gabarito","distrator_termo_nao_padronizado","distrator_fora_do_dominio","distrator_implausivel","distrator_nivel_conceitual_incompativel","distrator_qualidade_distrator"}:
        return "semantica_modelo"
    if code.startswith("jev_") or str(f.get("stage","")).upper()=="JEV":
        return "semantica_modelo"
    return "deterministica" if code in RF_CODES else "nao_classificada"

RF_CODES=set("""enunciado_ausente_ou_curto resposta_correta_ausente explicacao_ausente competencia_ausente habilidade_ausente objeto_conhecimento_ausente questao_multiconceito gabarito_ipv4_inconsistente comando_da_questao_ausente mistura_funcional_nao_funcional_ambigua alternativas_embutidas_no_nucleo gabarito_repetido_no_enunciado formatacao_quebrada dependencia_visual_ausente implementacao_nao_delimitada possivel_copia_da_referencia enunciado_ambiguo espaco_de_respostas_binario multiplos_candidatos_ao_gabarito selecao_de_protocolo_potencialmente_ambigua resultado_leitura_ou_isolamento_ausente quantidade_distratores_invalida distrator_com_rotulo_embutido distrator_lexicalmente_corrompido distrator_vazio distratores_duplicados distrator_equivalente_gabarito_catalogo distratores_equivalentes_catalogo copia_normalizada_gabarito distrator_parafraseia_gabarito mascara_ipv4_invalida mascara_ipv4_equivalente_ao_gabarito distrator_tipo_incompativel_ipv4 combinacao_de_itens_invalida distrator_segunda_resposta_regressao distratores_equivalentes_regressao quantidade_alternativas_invalida gabarito_estruturalmente_invalido alternativas_duplicadas questao_malformada iwf_termo_absoluto iwf_termo_vago iwf_comando_negativo placeholder_residual vazamento_de_artefato iwf_gabarito_mais_longo iwf_repeticao_entrega_gabarito enunciado_repetido_na_regeneracao""".split())

def release_ok(h):
    arts=h.get("artifacts",[]);v=h.get("latest_version") or {};q=v.get("question") or {}
    deterministic=next((a["payload"] for a in reversed(arts) if a["kind"]=="DETERMINISTIC_RED_FLAGS"),None)
    summary=next((a["payload"] for a in reversed(arts) if a["kind"]=="QUALITY_SUMMARY"),None)
    gate=(summary or {}).get("distractor_quality_gate") or {}
    return bool(q) and deterministic==[] and (summary or {}).get("warning_count")==0 and h.get("quality_trace",{}).get("final_warning_count")==0 and not flags_item(q) and v.get("provenance",{}).get("llm")=="openai/gpt-oss-120b" and gate.get("verified") is True and gate.get("parse_ok") is True

def reports(out):
    cases=[]; found=[]; repairs=[]; valid=[]; inconsistencias=[]
    for i in range(1,N+1):
        p=out/"casos"/f"Q{i:03}.json"
        if not p.exists():continue
        r=old.read(p);h=r.get("history",{});req=h.get("request",{});arts=h.get("artifacts",[])
        trace=h.get("quality_trace",{});m=trace.get("metrics",{})
        cid=r["case_id"]; state=r.get("status","REGISTRADA")
        v=h.get("latest_version") or {}; q=v.get("question") or {}
        hist=h.get("red_flags",[])
        plans=[a for a in arts if a["kind"]=="DETERMINISTIC_REPAIR"]
        for f in hist:
            found.append({"id":cid,"registro":f.get("id"),"codigo":f.get("code"),"etapa":f.get("stage"),
                          "campo":f.get("field"),"evidencia":f.get("evidence"),"alvo":f.get("repair_target"),"natureza":natureza(f)})
        for a in plans:
            pl=a["payload"]
            repairs.append({"id":cid,"artefato":a.get("id"),"alvo":pl.get("target"),
                            "motivos":json.dumps(pl.get("flags",[]),ensure_ascii=False)})
        complete=state==COMPLETE
        deterministic=next((a["payload"] for a in reversed(arts) if a["kind"]=="DETERMINISTIC_RED_FLAGS"),None)
        summary=next((a["payload"] for a in reversed(arts) if a["kind"]=="QUALITY_SUMMARY"),None)
        new=flags_item(q) if complete and q else []
        gate=(summary or {}).get("distractor_quality_gate") or {}
        ok=complete and release_ok(h)
        if complete and not ok:
            inconsistencias.append(cid)
        if ok:valid.append(cid)
        stems=req.get("stem_attempts",m.get("stem_attempts"))
        lots=m.get("slm_calls")
        batches=[a for a in arts if a["kind"]=="DISTRACTOR_BATCH"]
        inference=[a["provenance"]["slm"] for a in batches if a.get("provenance",{}).get("slm")]
        samples=[x["amostras"] for x in inference if type(x.get("amostras")) is int]
        quality_calls=[a for a in arts if a["kind"]=="DISTRACTOR_QUALITY_GATE" and isinstance(a.get("provenance",{}).get("token_usage_local"),dict)]
        errors=[a for a in arts if a["kind"]=="DISTRACTOR_BATCH_ERROR"]
        failed_samples=[int(m.group(1)) for a in errors if (m:=re.search(r"Qwen não produziu candidato novo utilizável nesta rodada; amostras=(\d+);",str(a.get("payload",{}).get("message",""))))]
        cases.append({"id":cid,"estado":state,"versao":v.get("id"),"liberada":int(complete),"liberacao_auditada":int(ok),
                      "rf_finais":trace.get("final_warning_count") if complete else None,"rf_novas_rechecagem":len(new) if complete else None,
                      "rf_historicas":len(hist),"rf_deterministicas_historicas":sum(natureza(f)=="deterministica" for f in hist),"tentativas_distratores":req.get("distractor_attempts"),"tentativas_nucleo":stems,"regeneracoes_nucleo":max(0,stems-1) if type(stems) is int else None,
                      "lotes_distratores":lots,"lotes_com_inferencia_slm":len(inference),"amostras_slm_observadas":sum(samples),"amostras_slm_sem_saida_observadas":sum(failed_samples),"lotes_erro_sem_contagem_amostras":len(errors)-len(failed_samples),"lotes_erro":len(errors),"chamadas_controle_semantico_observadas":len(quality_calls),"lotes_com_feedback_corretivo":sum(bool(x.get("feedback_corretivo")) for x in inference),"lotes_adicionais":max(0,lots-1) if type(lots) is int else None,
                      "reparos_registrados":len(plans),"reparos_nucleo":sum(a["payload"].get("target")=="NUCLEO" for a in plans),
                      "reparos_distratores":sum(a["payload"].get("target")=="DISTRATORES" for a in plans),
                      "candidatos":m.get("candidates_generated"),"rejeicoes_estruturais":m.get("structural_rejections"),
                      "rejeicoes_qualidade":m.get("quality_rejections"),"reservas_promovidas":trace.get("reserve_promotion_count"),
                      "tempo_cliente_s":r.get("generation_seconds")})
    if cases:csv_write(out/"rastreio_por_questao.csv",cases,list(cases[0]))
    csv_write(out/"ocorrencias_red_flags.csv",found,["id","registro","codigo","etapa","campo","evidencia","alvo","natureza"])
    csv_write(out/"reparos.csv",repairs,["id","artefato","alvo","motivos"])
    codes=collections.Counter(x["codigo"] for x in found)
    byflag=[{"codigo":k,"natureza":next(x["natureza"] for x in found if x["codigo"]==k),"ocorrencias":v,"questoes_afetadas":len({x["id"] for x in found if x["codigo"]==k})} for k,v in codes.most_common()]
    csv_write(out/"frequencia_red_flags.csv",byflag,["codigo","natureza","ocorrencias","questoes_afetadas"])
    s={"planejadas":N,"registradas":len(cases),"liberadas":sum(x["liberada"] for x in cases),
       "liberacoes_auditadas":len(valid),"liberacoes_com_inconsistencia":inconsistencias,
       "rf_historicas":len(found),"ocorrencias_por_natureza":dict(collections.Counter(x["natureza"] for x in found)),"questoes_com_rf_historicas":sum(x["rf_historicas"]>0 for x in cases),
       "reparos_registrados":len(repairs),"reparos_por_alvo":dict(collections.Counter(x["alvo"] for x in repairs)),
       "regeneracoes_nucleo_observadas":sum(x["regeneracoes_nucleo"] or 0 for x in cases),
       "lotes_adicionais_observados":sum(x["lotes_adicionais"] or 0 for x in cases),
       "lotes_com_inferencia_slm":sum(x["lotes_com_inferencia_slm"] for x in cases),"amostras_slm_observadas":sum(x["amostras_slm_observadas"] for x in cases),"amostras_slm_sem_saida_observadas":sum(x["amostras_slm_sem_saida_observadas"] for x in cases),"lotes_erro_sem_contagem_amostras":sum(x["lotes_erro_sem_contagem_amostras"] for x in cases),"lotes_erro":sum(x["lotes_erro"] for x in cases),"chamadas_controle_semantico_observadas":sum(x["chamadas_controle_semantico_observadas"] for x in cases),"lotes_com_feedback_corretivo":sum(x["lotes_com_feedback_corretivo"] for x in cases),
       "frequencia_red_flags":dict(codes),
       "nota":"Auditoria de liberação pelos controles registrados e reforço offline; não certifica qualidade semântica. Reparos, novas tentativas de núcleo e lotes adicionais são medidas diferentes."}
    old.write(out/"resumo_rastreabilidade.json",s);print(json.dumps(s,ensure_ascii=False,indent=2),flush=True)
    return s

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--casos",type=int,choices=range(1,N+1),default=N)
    p.add_argument("--fase",choices=["gerar","juri","metricas"],default="gerar")
    p.add_argument("--url",default="http://127.0.0.1:8000")
    args=p.parse_args();out=BASE
    out.mkdir(parents=True,exist_ok=True)
    specs=plan()
    with (out/".lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        manifest=out/"protocolo.json"
        if args.fase=="metricas":
            if not manifest.exists():raise SystemExit("Campanha ainda não iniciada.")
            old.metrics(out,N);reports(out);return
        pr=protocol(args.url,specs)
        if manifest.exists() and old.read(manifest)!=pr:
            raise SystemExit("Protocolo/código/artefato divergiu. Não misture resultados; restaure o ambiente congelado.")
        if not manifest.exists():old.write(manifest,pr);old.write(out/"especificacoes.json",specs)
        status=0
        try:
            for cid,spec in list(specs.items())[:args.casos]:
                if args.fase=="gerar":
                    old.generate(args.url,out,cid,spec,False)
                    r=old.read(out/"casos"/(cid+".json"))
                    if r.get("status")==COMPLETE:
                        h=r["history"];v=h["latest_version"]
                        if not release_ok(h):
                            raise ValueError(cid+": liberação inconsistente. Campanha pausada.")
                    elif r.get("status") in old.TERMINAL:
                        raise ValueError(cid+": estado terminal sem liberação. Campanha pausada para investigação.")
                else:old.judge(args.url,out,cid,spec)
        except (HTTPError,URLError,TimeoutError) as e:
            print("Execução interrompida:",getattr(e,"code",type(e).__name__),"; retome o mesmo comando. Checkpoints preservados.",flush=True)
            status=1
            pcase=out/"casos"/(cid+".json")
            if pcase.exists():
                row=old.read(pcase)
                if row.get("request_ids"):
                    try:
                        h=old.call(args.url,"/requests/"+row["request_ids"][-1])
                        row["history"]=h;row["status"]=h["request"]["state"];old.write(pcase,row)
                    except (HTTPError,URLError,TimeoutError):
                        pass
        finally:
            old.metrics(out,N)
            s=reports(out)
            if s["liberacoes_com_inconsistencia"]:status=1
        if status:raise SystemExit(status)
if __name__=="__main__":main()
