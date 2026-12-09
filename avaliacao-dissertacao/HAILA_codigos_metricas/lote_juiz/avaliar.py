import argparse,hashlib,json,os,time,zipfile
from pathlib import Path
from openai import OpenAI

PROMPT="""Avalie em português apenas o conteúdo recebido. Extraia separadamente as afirmações factuais do gabarito e da explicação, mesmo quando o contexto não permitir verificá-las. Divida afirmações compostas em afirmações atômicas. Para cada afirmação indique se é sustentada pelo contexto recuperado, sem usar conhecimento externo. A ausência de suporte não significa falsidade. Perguntas não são afirmações. Avalie também, de 0 a 1, a relevância do contexto para o objetivo pedagógico e a questão, com justificativa. Retorne somente JSON: {"afirmacoes":[{"texto":"...","sustentada":true,"justificativa":"..."}],"relevancia_contexto":{"nota":0.0,"justificativa":"..."}}. Lista vazia apenas se não existir nenhuma afirmação factual."""
def main():
 p=argparse.ArgumentParser()
 p.add_argument("--zip",required=True);p.add_argument("--saida",required=True);p.add_argument("--limite",type=int,default=3);p.add_argument("--modelo",default="openai/gpt-oss-120b")
 a=p.parse_args()
 if not 1<=a.limite<=100: p.error("limite deve estar entre 1 e 100")
 if not os.getenv("GROQ_API_KEY"): raise SystemExit("GROQ_API_KEY ausente")
 archive=Path(a.zip); digest=hashlib.sha256(archive.read_bytes()).hexdigest();config={"arquivo_sha256":digest,"modelo":a.modelo,"prompt_sha256":hashlib.sha256(PROMPT.encode()).hexdigest(),"versao":"piloto-atomico-1"}
 out=Path(a.saida);out.mkdir(parents=True,exist_ok=True);manifest=out/"manifesto.json"
 if manifest.exists():
  if json.loads(manifest.read_text())!=config: raise SystemExit("Manifesto diferente: escolha outra pasta para preservar resultados")
 else: manifest.write_text(json.dumps(config,indent=2,ensure_ascii=False))
 client=OpenAI(api_key=os.environ["GROQ_API_KEY"],base_url="https://api.groq.com/openai/v1",timeout=120,max_retries=0)
 with zipfile.ZipFile(archive) as z:
  names=sorted(n for n in z.namelist() if "/registros/HAILA-DISS-" in n and n.endswith(".json"))
  if not names: raise SystemExit("Nenhum registro encontrado")
  for name in names[:a.limite]:
   identifier=Path(name).stem;dest=out/(identifier+".json")
   if dest.exists(): print(identifier,"já avaliado",flush=True);continue
   try:
    r=json.loads(z.read(name));h=r["history"];q=h["latest_version"]["question"];refs=[x["payload"]["texto"] for x in h["artifacts"] if x.get("kind")=="REFERENCE" and isinstance(x.get("payload"),dict) and x["payload"].get("texto")]
    if len(refs)!=1:raise ValueError("Referência ausente ou múltipla")
    idx=q["correta"];opts=q["alternativas"]
    if not isinstance(idx,int) or not 0<=idx<len(opts):raise ValueError("Gabarito inválido")
    data={"objetivo_pedagogico":h["request"]["specification"]["objetivo_pedagogico"],"contexto_recuperado":refs[0],"enunciado":q["enunciado"],"gabarito":opts[idx],"explicacao":q["explicacao"]}
    start=time.monotonic()
    response=client.chat.completions.create(model=a.modelo,temperature=0,response_format={"type":"json_object"},messages=[{"role":"system","content":PROMPT},{"role":"user","content":json.dumps(data,ensure_ascii=False)}])
    result=json.loads(response.choices[0].message.content); claims=result["afirmacoes"];relevance=result["relevancia_contexto"]
    if not isinstance(claims,list) or any(not isinstance(c,dict) or not isinstance(c.get("sustentada"),bool) or not c.get("texto") or not c.get("justificativa") for c in claims):raise ValueError("Afirmações inválidas")
    score=relevance["nota"]
    if isinstance(score,bool) or not isinstance(score,(int,float)) or not 0<=score<=1 or not relevance.get("justificativa"): raise ValueError("Relevância inválida")
    record={"id":identifier,"avaliacao":result,"suporte_factual":sum(x["sustentada"] for x in claims)/len(claims) if claims else None,"uso_tokens":response.usage.model_dump() if response.usage else None,"segundos":round(time.monotonic()-start,3),"modelo":response.model}
    tmp=dest.with_suffix(".tmp");tmp.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding="utf8");tmp.replace(dest)
    print(identifier,"afirmações",len(claims),"suporte",record["suporte_factual"],"relevância",score,flush=True)
   except Exception as exc:
    print(identifier,"ERRO",type(exc).__name__,str(exc),flush=True)
    raise SystemExit("Pausado; resultados existentes preservados.")
if __name__=="__main__":main()
