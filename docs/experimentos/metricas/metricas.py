"""Uso: python metricas.py itens.csv HAILA_Fechamento_18nov2026.zip saida"""
import csv, json, math, re, statistics as st, subprocess, sys, unicodedata, zipfile
from collections import Counter
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

csv_path, archive, dest = map(Path, sys.argv[1:])
dest.mkdir(parents=True, exist_ok=True)
subprocess.run([sys.executable, str(Path(__file__).with_name('recalcular_historico.py')), str(archive), str(dest)], check=True, stdout=subprocess.DEVNULL)
hist = json.loads((dest/'resumo_recalculado.json').read_text())
rows = list(csv.DictReader(csv_path.open(encoding='utf-8-sig')))
models = ['qwen', 'smollm3']
labels = ['Qwen','SmolLM3']
colors = ['#4355A8','#087F76']
ix = {(x['id'],x['modelo']):x for x in rows}
ids = sorted({x['id'] for x in rows})
if len(ix)!=len(rows) or set(ix)!={(i,m) for i in ids for m in models}:
    raise ValueError('A tabela deve conter exatamente uma linha por caso e modelo.')
if any(not ix[i,'qwen']['sha256'] or ix[i,'qwen']['sha256'] != ix[i,'smollm3']['sha256'] for i in ids):
    raise ValueError('Os núcleos precisam corresponder por hash.')
def info(xs):
    ys = sorted(xs)
    i = .9*(len(ys)-1)
    return dict(n=len(xs), media=st.mean(xs), mediana=st.median(xs),
                dp_amostral=st.stdev(xs) if len(xs)>1 else None,
                p90=ys[math.floor(i)]+(i%1)*(ys[math.ceil(i)]-ys[math.floor(i)]))
metrics={}
for m in models:
    rs=[ix[i,m] for i in ids]
    if any(r['estado'] not in {'orcamento_encerrado','aprovada_jev','entrada_incompativel'} for r in rs):
        raise ValueError('A campanha deve estar encerrada.')
    ev=[r for r in rs if int(r['avaliacoes_jev'])]
    ap=sum(r['estado']=='aprovada_jev' for r in rs)
    metrics[m]=dict(n=len(rs), avaliados=len(ev), sem_avaliacao=len(rs)-len(ev), aprovados=ap,
        pass_rate=ap/len(rs), pass_rate_entre_avaliados=ap/len(ev) if ev else None,
        lotes=info([int(r['lotes_slm']) for r in rs]),
        tempo_slm_s=info([float(r['segundos_slm_registrados']) for r in rs]),
        com_alerta_nucleo=sum(int(r['red_flags_nucleo'])>0 for r in rs),
        com_alerta_ultimo=sum(int(r['red_flags_ultimo_item'])>0 for r in ev),
        avaliacoes_jev=sum(int(r['avaliacoes_jev']) for r in rs))
keys = ['plausibilidade_conjunto','gabarito_unico','sem_ambiguidade','enunciado_claro','alinhamento']
names = ['Plausibilidade','Gabarito único','Sem ambiguidade','Clareza','Alinhamento']
paired = [i for i in ids if ix[i,'qwen']['versao_jev_primeira'] and
          ix[i,'qwen']['versao_jev_primeira']==ix[i,'smollm3']['versao_jev_primeira'] and
          all(ix[i,m]['primeiro_'+k] for m in models for k in keys)]
scores={m:[st.mean(float(ix[i,m]['primeiro_'+k]) for i in paired) for k in keys] for m in models}

# Self-BLEU histórico: cada distrator versus todos os distratores de OUTROS itens.
# Tokenização por palavras; BLEU-4 com pesos uniformes e suavização add-one.
# Conta clipping por máximo de referência; usa comprimento de referência mais próximo.
def tokens(s):
    return re.findall(r'\w+', unicodedata.normalize('NFKC',s).casefold())
def ngrams(t,n):
    return Counter(tuple(t[i:i+n]) for i in range(len(t)-n+1))
items=[]
with zipfile.ZipFile(archive) as z:
    for f in sorted(z.namelist()):
        if '/dados/registros/' not in f or not f.endswith('.json'): continue
        q=json.loads(z.read(f))['history']['latest_version']['question']
        a=q['alternativas']; c=q['correta']
        if len(a)!=5 or type(c)!=int or not 0<=c<5: continue
        items.append([unicodedata.normalize('NFKC',x).strip().casefold() for j,x in enumerate(a) if j!=c])
all_ds=[x for ds in items for x in ds]
tokenized=[[tokens(x) for x in ds] for ds in items]
self_scores=[]
for i, ds in enumerate(tokenized):
    refs=[d for j,g in enumerate(tokenized) if j!=i for d in g if d]
    if not refs: continue
    caps=[]
    for n in range(1,5):
        cap=Counter()
        for ref in refs: cap |= ngrams(ref,n)
        caps.append(cap)
    for d in ds:
        if not d: continue
        length=len(d)
        closest=min((len(r) for r in refs),key=lambda x:(abs(x-length),x))
        precisions=[]
        for n,cap in enumerate(caps,1):
            cand=ngrams(d,n)
            precisions.append((sum((cand & cap).values())+1)/(sum(cand.values())+1))
        self_scores.append(math.exp(min(0,1-closest/length)+st.mean(map(math.log,precisions))))
div=dict(n_distratores=len(all_ds), n_itens=len(items),
    repeticoes_excedentes_intra=sum(len(d)-len(set(d)) for d in items),
    repeticoes_excedentes_banco=len(all_ds)-len(set(all_ds)),
    self_bleu4=info(self_scores))
result=dict(campanha=metrics,n_pares_jev=len(paired),criterios=keys,medias_pareadas=scores,diversidade_historica=div)
(dest/'indicadores.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
with (dest/'indicadores.csv').open('w',newline='',encoding='utf-8-sig') as f:
    w=csv.writer(f);w.writerow(['conjunto','indicador','configuracao','numerador_ou_valor','denominador'])
    for m,d in metrics.items():
        for k in ['avaliados','aprovados','sem_avaliacao','com_alerta_nucleo']:
            w.writerow(['pareada',k,m,d[k],d['n']])
        w.writerow(['pareada','com_alerta_ultimo',m,d['com_alerta_ultimo'],d['avaliados']])
        for k,val in zip(keys,scores[m]): w.writerow(['pareada','media_'+k,m,val,len(paired)])
    w.writerow(['historico','questoes_com_alertas','HAILA',hist['questoes_com_alertas'],hist['alertas_com_dados']])
    for k in ['repeticoes_excedentes_intra','repeticoes_excedentes_banco']:
        w.writerow(['historico',k,'HAILA',div[k],div['n_distratores']])
    w.writerow(['historico','self_bleu4_media','HAILA',div['self_bleu4']['media'],div['self_bleu4']['n']])

plt.rcParams.update({'font.family':'DejaVu Sans','font.size':11,'axes.spines.top':False,
    'axes.spines.right':False,'axes.spines.left':False,'axes.spines.bottom':False,
    'axes.labelcolor':'#344762','text.color':'#182740','figure.facecolor':'#F4F7FC',
    'axes.facecolor':'#F4F7FC','savefig.facecolor':'#F4F7FC'})
def chart(title,note):
    fig, ax=plt.subplots(figsize=(10,5.4),layout='constrained')
    fig.suptitle(title,x=.04,ha='left',fontweight='bold',fontsize=19)
    ax.set_title(note,loc='left',fontsize=10,color='#50607A',pad=13)
    ax.grid(axis='x',alpha=.16);ax.set_axisbelow(True);return fig,ax
def bars(title,note,labels,values,cols,maximum=None):
    fig,ax=chart(title,note)
    b=ax.barh(labels,values,color=cols,height=.6)
    ax.invert_yaxis();ax.bar_label(b,fmt='%.4g',padding=6)
    ax.set_xlim(0,maximum or max(values)*1.22 or 1);return fig
with PdfPages(dest/'graficos_HAILA.pdf') as pdf:
    def emit(name,fig):
        pdf.savefig(fig);fig.savefig(dest/(name+'.png'),dpi=200);plt.close(fig)
    emit('01_chegada_jev',bars('Questões que chegaram ao JEV','Campanha pareada: 100 núcleos por modelo',labels,[metrics[m]['avaliados'] for m in models],colors,115))
    emit('02_tempo',bars('Tempo mediano da SLM por caso','Campanha pareada: segundos acumulados; sem RAG, LLM do núcleo e JEV',labels,[metrics[m]['tempo_slm_s']['mediana'] for m in models],colors))
    f,a=chart('Escores da primeira avaliação JEV',f'Campanha pareada: {len(paired)} pares avaliados nos dois modelos')
    for j,m in enumerate(models):
        b=a.barh([i+(j-.5)*.34 for i in range(5)],scores[m],height=.30,color=colors[j],label=labels[j])
        a.bar_label(b,fmt='%.3f',padding=4,fontsize=9)
    a.set_yticks(range(5),names);a.invert_yaxis();a.set_xlim(0,1.10);a.axvline(.8,color='#A65137',ls='--',label='Limiar 0,80');a.legend(loc='upper center',bbox_to_anchor=(.5,-.09),ncol=3,frameon=False)
    emit('03_escores_jev',f)
    pretty={'iwf_termo_absoluto':'Termo absoluto','gabarito_repetido_no_enunciado':'Gabarito no enunciado','iwf_repeticao_entrega_gabarito':'Repetição que entrega gabarito','iwf_gabarito_mais_longo':'Gabarito mais longo','auditoria_qualidade_distratores_inconclusiva':'Auditoria inconclusiva'}
    flags=sorted(hist['ocorrencias'].items(),key=lambda x:-x[1])
    emit('04_red_flags',bars('Tipos de alerta registrados','Banco histórico: 99 questões com campo disponível; pode haver vários alertas por questão',[pretty.get(k,k) for k,v in flags],[v for k,v in flags],'#4355A8'))
    dist=hist['tentativas_distratores']['distribuicao']
    emit('05_tentativas',bars('Tentativas registradas de distratores','Banco histórico: 100 registros concluídos; contadores da aplicação',list(dist),list(dist.values()),'#087F76'))
    f,a=chart('Diversidade lexical dos distratores','Banco histórico: Self-BLEU-4 por distrator, usando apenas referências de outros itens')
    a.hist(self_scores,bins=20,color='#4355A8');a.axvline(div['self_bleu4']['media'],color='#A65137',ls='--',label=f"Média {div['self_bleu4']['media']:.3f}");a.legend(frameon=False);a.set(xlabel='Self-BLEU-4 (0 a 1)',ylabel='Distratores')
    emit('06_self_bleu',f)
