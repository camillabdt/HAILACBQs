"""Reanalisa arquivos existentes. Uso: python complemento.py historico.zip itens.csv saida"""
import argparse, csv, json, re, zipfile, statistics as st
from collections import defaultdict
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from sklearn.feature_extraction.text import TfidfVectorizer

p=argparse.ArgumentParser(description=__doc__)
for name in ('historico','pareada','saida'): p.add_argument(name,type=Path)
a=p.parse_args()
a.saida.mkdir(parents=True,exist_ok=True)
usage=defaultdict(list)
ids=defaultdict(set)
seen_jev=set()

def add(stage,case,u,keys=('input_tokens','output_tokens')):
    if not isinstance(u,dict): return
    v=[u.get(k) for k in keys]
    if all(type(x) is int and x>=0 for x in v):
        usage[stage].append((case,*v))
        ids[stage].add(case)

items=[]
with zipfile.ZipFile(a.historico) as z:
    for n in sorted(z.namelist()):
        if '/dados/registros/' not in n or not n.endswith('.json'): continue
        r=json.loads(z.read(n)); h=r['history']; case=r['matrix']['experiment_id']
        q=h['latest_version']['question']
        stem=h['latest_version']
        refs=[x['payload']['texto'] for x in h['artifacts'] if x['kind']=='REFERENCE' and x.get('payload',{}).get('texto')]
        alternatives=q['alternativas']; correct=q['correta']
        if type(correct) is int and 0<=correct<len(alternatives):
            items.append((case, q['enunciado'], alternatives[correct],
                          [v for i,v in enumerate(alternatives) if i!=correct], refs))
        seen=set()
        for art in h['artifacts']:
            k=art['kind']; v=art.get('provenance') or {}; event=art['id']
            if event in seen: continue
            seen.add(event)
            if k=='STEM': add('LLM | núcleo',case,v.get('token_usage_remote'),('prompt_tokens','completion_tokens'))
            if k in ('DISTRACTOR_BATCH','DISTRACTOR_BATCH_ERROR'):
                # A contagem pode estar no lote ou no componente SLM aninhado.
                add('SLM | geração',case,v.get('token_usage_local') or (v.get('slm') or {}).get('token_usage_local'))
            if k=='DISTRACTOR_QUALITY_GATE':
                add('SLM | filtro de qualidade',case,v.get('token_usage_local'))
    for n in z.namelist():
        if not n.endswith('/dados/jev.jsonl'): continue
        for line in z.read(n).decode('utf8').splitlines():
            if not line.strip(): continue
            r=json.loads(line)
            if r['status']!='OK': continue
            key=(r['request_id'],r['evaluated_at_utc'])
            if key not in seen_jev:
                seen_jev.add(key)
                add('JEV | shadow',r['experiment_id'],r.get('provenance',{}).get('usage'))

with a.pareada.open(encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f))
by={m:[r for r in rows if r['modelo']==m] for m in ('qwen','smollm3')}
def hist_summary(rows):
    return dict(registros_com_tokens=len(rows), casos=len({r[0] for r in rows}),
                entrada=sum(r[1] for r in rows), saida=sum(r[2] for r in rows),
                total=sum(r[1]+r[2] for r in rows))
hist={k:hist_summary(v) for k,v in usage.items()}
pareada={}
for m,rr in by.items():
    def sumcol(col):
        v=[int(r[col]) for r in rr if r[col] not in ('',None)]
        return sum(v) if v else None
    pareada[m]={k:sumcol(k) for k in ('lotes_slm','lotes_com_contagem_tokens','tokens_slm_entrada_registrados',
                      'tokens_slm_saida_registrados','avaliacoes_jev')}
    d=pareada[m]
    d['tokens_jev']=None
    d['tokens_llm_nucleo_na_campanha']=0  # Núcleos congelados, sem nova chamada ao LLM desta etapa.
    d['casos']=len(rr)

# Diagnósticos lexicais, sem embeddings semânticos nem juiz.
docs=[s for _,q,g,ds,refs in items for s in [q,g,*ds,*refs]]
vec=TfidfVectorizer(ngram_range=(1,2),lowercase=True,strip_accents='unicode',
                    token_pattern=r'(?u)\b\w+\b',norm='l2').fit(docs)
def cos(x,y):
    return float(vec.transform([x]).multiply(vec.transform([y])).sum())
def words(text): return set(re.findall(r'\w+',text.casefold()))
diag=[]
for case,q,g,ds,refs in items:
    context=' '.join(refs)
    gw=words(g)
    for idx,d in enumerate(ds,1):
        diag.append(dict(caso=case,distrator=idx,cos_tfidf_gabarito_distrator=cos(g,d),
             cos_tfidf_enunciado_referencia=cos(q,context) if context else None,
             cobertura_lexical_gabarito_referencia=len(gw&words(context))/len(gw) if gw and context else None))

def csvout(file,records):
    with (a.saida/file).open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(records[0]))
        w.writeheader();w.writerows(records)

csvout('diagnosticos_lexicais.csv',diag)
csvout('tokens_historico_por_registro.csv',[dict(etapa=k,caso=c,entrada=i,saida=o) for k,v in usage.items() for c,i,o in v])
diag_summary={}
for k in list(diag[0])[2:]:
    source=diag if k=='cos_tfidf_gabarito_distrator' else list({r['caso']:r for r in diag}.values())
    v=[r[k] for r in source if r[k] is not None]
    diag_summary[k]=dict(n=len(v),media=st.mean(v),mediana=st.median(v))
(a.saida/'resumo_complementar.json').write_text(json.dumps(dict(historico=hist,pareada=pareada,diagnosticos=diag_summary),
    ensure_ascii=False,indent=2),encoding='utf8')
plt.rcParams.update({'font.family':'DejaVu Sans','figure.facecolor':'#F4F7FC','axes.facecolor':'#F4F7FC',
                     'axes.spines.top':False,'axes.spines.right':False,'font.size':11})
with PdfPages(a.saida/'tokens_e_diagnosticos.pdf') as pdf:
    def plot(title,sub):
        fig,ax=plt.subplots(figsize=(10,5.3),layout='constrained')
        fig.suptitle(title,fontsize=20,fontweight='bold',x=.03,ha='left')
        ax.set_title(sub,loc='left',fontsize=10);ax.grid(axis='x',alpha=.17);ax.set_axisbelow(True)
        return fig,ax
    def emit(f,name):
        pdf.savefig(f);f.savefig(a.saida/(name+'.png'),dpi=180);plt.close(f)
    for title,sub,data,name in [
        ('Tokens no banco histórico','Totais registrados por componente; o JEV foi executado em shadow.',
         {k:(d['entrada'],d['saida']) for k,d in hist.items()},'01_tokens_historico'),
        ('Tokens da SLM na campanha pareada','Totais registrados: 704/800 lotes Qwen; 800/800 lotes SmolLM3.',
         {m:(v['tokens_slm_entrada_registrados'],v['tokens_slm_saida_registrados']) for m,v in pareada.items()},'02_tokens_pareada')]:
        f,b=plot(title,sub)
        ii,oo=zip(*data.values())
        b.barh(list(data),ii,color='#4355A8',label='Entrada')
        bs=b.barh(list(data),oo,left=ii,color='#087F76',label='Saída')
        b.bar_label(bs,labels=[f'{i+o:,}'.replace(',','.') for i,o in zip(ii,oo)],padding=4)
        b.set_xlim(0,max(i+o for i,o in zip(ii,oo))*1.24);b.invert_yaxis()
        b.legend(frameon=False);b.set_xlabel('Tokens registrados');emit(f,name)
    f,b=plot('Similaridade lexical gabarito × distrator','Banco histórico: cosseno sobre TF-IDF, sem embeddings semânticos.')
    b.hist([r['cos_tfidf_gabarito_distrator'] for r in diag],bins=20,range=(0,1),color='#4355A8')
    b.set(xlabel='Cosseno TF-IDF',ylabel='Distratores');emit(f,'03_cosseno_lexical')
