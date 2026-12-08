import zipfile,json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
z=zipfile.ZipFile('upload/resultados-pareados-200.zip')
d={m:{} for m in ('qwen','smollm3')}
for n in z.namelist():
 for m in d:
  if n.startswith(m+'/Q') and n.endswith('.json'):
   x=json.loads(z.read(n));d[m][x['case_id']]=x
ids=sorted(k for k in d['qwen'] if d['qwen'][k]['judgments'] and d['smollm3'][k]['judgments'])
assert len(ids)==64
keys=['alinhamento','enunciado_claro','sem_ambiguidade','gabarito_unico','plausibilidade_conjunto']
labels=['Alinhamento','Enunciado claro','Sem ambiguidade','Gabarito único','Distratores plausíveis']
fig,axs=plt.subplots(1,2,figsize=(12,5.6),sharey=True)
fig.patch.set_facecolor('#faf9fd')
for ax,m,title in zip(axs,['qwen','smollm3'],['Qwen','SmolLM3']):
 vals=[]
 for key in keys:
  outcomes=[d[m][i]['judgments'][0]['criteria'][key].get('pass') for i in ids]
  assert all(isinstance(x,bool) for x in outcomes)
  vals.append(sum(outcomes))
 y=np.arange(len(keys))
 ax.barh(y,vals,color='#159d94',height=.58,label='Atingiu limiar')
 ax.barh(y,64-np.array(vals),left=vals,color='#d15b79',height=.58,label='Abaixo do limiar')
 for pos,v in enumerate(vals):
  if v:ax.text(v/2,pos,str(v),ha='center',va='center',color='white',fontweight='bold')
  if v<64:ax.text(v+(64-v)/2,pos,str(64-v),ha='center',va='center',color='white',fontweight='bold')
 ax.set_title(title,fontsize=14,weight='bold',color='#342567')
 ax.set_xlim(0,64);ax.set_xticks([0,16,32,48,64]);ax.set_xlabel('Questões (de 64)')
 ax.spines[['top','right','left']].set_visible(False)
 ax.tick_params(axis='y',length=0)
 axs[0].set_yticks(y,labels);axs[0].invert_yaxis()
fig.suptitle('Avaliação automática: onde as questões passam ou falham',fontsize=16,weight='bold',color='#342567',y=.98)
fig.text(.5,.90,'Primeiro julgamento JEV · mesmos 64 pares · limiar 0,80',ha='center',fontsize=10,color='#5c5670')
fig.legend(*axs[0].get_legend_handles_labels(),loc='lower center',ncol=2,frameon=False,bbox_to_anchor=(.5,.09))
fig.text(.5,.025,'O gráfico mostra critérios do JEV, não aprovação humana. As 36 entradas sem julgamento em SmolLM3 estão fora desta comparação.',ha='center',fontsize=8,color='#625b70')
fig.subplots_adjust(left=.19,right=.97,top=.82,bottom=.23,wspace=.16)
fig.savefig('resultados/grafico_jev_64_pares.png',dpi=200,facecolor=fig.get_facecolor())
fig.savefig('resultados/grafico_jev_64_pares.pdf',facecolor=fig.get_facecolor())
