import json, zipfile, csv, statistics, collections, sys
from pathlib import Path
source=Path(sys.argv[1]); output=Path(sys.argv[2]); output.mkdir(parents=True,exist_ok=True)
rows=[]; flags=collections.Counter()
with zipfile.ZipFile(source) as z:
 names=sorted(n for n in z.namelist() if '/dados/registros/' in n and n.endswith('.json'))
 for n in names:
  r=json.loads(z.read(n)); h=r.get('history') or {}; req=h.get('request') or {}; g=r.get('generation_result') or {}; q=((h.get('latest_version') or {}).get('question') or {}); fs=g.get('red_flags')
  codes=[f.get('codigo','') for f in fs] if isinstance(fs,list) else None
  if codes is not None: flags.update(codes)
  alts=q.get('alternativas') or []; correct=q.get('correta'); ds=[x for i,x in enumerate(alts) if i!=correct]
  rows.append({'id':(r.get('matrix') or {}).get('experiment_id'),'estado':req.get('state'),'alternativas':len(alts),'gabarito_valido':isinstance(correct,int) and not isinstance(correct,bool) and 0<=correct<len(alts),'distratores_distintos_texto':len(ds)==4 and len(set(str(x).strip().casefold() for x in ds))==4,'alertas_finais':len(codes) if codes is not None else None,'codigos':' | '.join(codes or []),'tentativas_total':req.get('attempts'),'tentativas_nucleo':req.get('stem_attempts'),'tentativas_distratores':req.get('distractor_attempts'),'reparos_gate':(g.get('distractor_quality_gate') or {}).get('repairs'),'tempo_registrado_s':r.get('wall_seconds')})
with (output/'metricas_por_questao.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
def summary(k):
 a=[r[k] for r in rows if isinstance(r[k],(int,float)) and not isinstance(r[k],bool)]
 return {'n':len(a),'media':statistics.mean(a) if a else None,'mediana':statistics.median(a) if a else None,'distribuicao':dict(sorted(collections.Counter(a).items()))}
result={'fonte':source.name,'n_registros':len(rows),'estados':dict(collections.Counter(str(r['estado']) for r in rows)),'cinco_alternativas':sum(r['alternativas']==5 for r in rows),'gabarito_valido':sum(r['gabarito_valido'] for r in rows),'quatro_distratores_distintos_texto':sum(r['distratores_distintos_texto'] for r in rows),'alertas_com_dados':sum(r['alertas_finais'] is not None for r in rows),'questoes_com_alertas':sum((r['alertas_finais'] or 0)>0 for r in rows),'ocorrencias':dict(flags),'tentativas_nucleo':summary('tentativas_nucleo'),'tentativas_distratores':summary('tentativas_distratores'),'reparos_gate':summary('reparos_gate'),'observacao':'Contadores registrados não necessariamente representam chamadas de modelo ou regenerações; tempo bruto não filtrado por validade.'}
(output/'resumo_recalculado.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
print(json.dumps(result,indent=2,ensure_ascii=False))
