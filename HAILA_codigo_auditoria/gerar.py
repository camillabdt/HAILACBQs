import json, zipfile, statistics, collections, hashlib
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
from reportlab.lib.pagesizes import A4
from xml.sax.saxutils import escape

src=Path('upload/resultados-pareados-200.zip')
z=zipfile.ZipFile(src)
data={m:{} for m in ('qwen','smollm3')}
for name in z.namelist():
 for m in data:
  if name.startswith(m+'/Q') and name.endswith('.json'):
   d=json.loads(z.read(name)); data[m][d['case_id']]=d
a,b=data['qwen'],data['smollm3']
assert len(a)==len(b)==100 and set(a)==set(b)
assert all(a[x]['input_sha256']==b[x]['input_sha256'] for x in a)
pairs=sorted(k for k in a if a[k]['judgments'] and b[k]['judgments'])
assert len(pairs)==64
def failed(j):
 return [k for k,v in j['criteria'].items() if isinstance(v,dict) and v.get('pass') is False]
def overall(j):
 return {k: v.get('probability_yes') for k,v in j['criteria'].items() if k in ('gabarito_unico','plausibilidade_conjunto','sem_ambiguidade','enunciado_claro','alinhamento') and isinstance(v,dict)}
# Primeiro julgamento, 64 pares; escolhe menor número total de falhas para cada braço;
# restante amostra sistemática transparente da lista de IDs.
ranking=sorted(pairs,key=lambda k:(sum(len(failed(data[m][k]['judgments'][0])) for m in data),k))
selection=list(dict.fromkeys(ranking[:5]+[pairs[i] for i in (0,9,19,29,39,49,59)]))
first={m:[(k,data[m][k]['judgments'][0]) for k in sorted(data[m]) if data[m][k]['judgments']] for m in data}
counts={m:collections.Counter(k for _,j in first[m] for k in failed(j) if k in ('gabarito_unico','plausibilidade_conjunto','sem_ambiguidade','enunciado_claro','alinhamento')) for m in data}
wb=Workbook(); ws=wb.active;ws.title='Guia'
for row in [
 ['REVISÃO DA CAMPANHA PAREADA',''],
 ['Unidade','Primeiro julgamento de cada caso disponível; não é necessariamente a versão final.'],
 ['Seleção','5 pares com menor número combinado de critérios reprovados mais IDs nas posições 1, 10, 20, 30, 40, 50 e 60 dos 64 pares; remover repetições.'],
 ['Limitação','A seleção intencional não estima porcentagem de questões boas. Completar revisão antes de tirar conclusão de qualidade.'],
 ['Dados','100 pares com hashes de entrada iguais; 64 pares chegaram ao JEV em ambos.'],
 ['Fonte SHA-256',hashlib.sha256(src.read_bytes()).hexdigest()],
 ['Como revisar','Preencher as colunas Revisão; resultado automático não é avaliação pedagógica.'],
 ['JEV','Limiar 0,80; escores e reprovações são decisões automáticas.'],
 ['Validação','Sem revisão humana concluída.'],
]: ws.append(row)
ws.column_dimensions['A'].width=28;ws.column_dimensions['B'].width=115
for r in ws: 
 for c in r:c.alignment=Alignment(wrap_text=True,vertical='top')
ws2=wb.create_sheet('Revisão priorizada')
headers=['ID','Modelo','Seleção','Enunciado','Gabarito','Distrator A','Distrator B','Distrator C','Distrator D','Explicação','Falhas JEV','Escores gerais JEV','Revisão: núcleo','Revisão: gabarito único','Revisão: distratores','Revisão: decisão','Observações']
ws2.append(headers)
for k in selection:
 for m in ('qwen','smollm3'):
  j=data[m][k]['judgments'][0];q=j['question'];idx=q['correta'];alts=q['alternativas']
  dist=[x for i,x in enumerate(alts) if i!=idx]
  ws2.append([k,m,'próximo do limiar' if k in ranking[:5] else 'amostra sistemática',q['enunciado'],alts[idx],*dist,q.get('explicacao',''),', '.join(failed(j)),json.dumps(overall(j),ensure_ascii=False),'','','','',''])
ws3=wb.create_sheet('Cobertura 200')
ws3.append(['ID','Modelo','Status','Julgamentos JEV','Candidatos preservados','Red flags no núcleo','Falhas primeiro julgamento','Entrada SHA-256'])
for k in sorted(a):
 for m in data:
  d=data[m][k]
  ws3.append([k,m,d.get('status'),len(d['judgments']),len(d['pool']),len(d['stem_flags']),', '.join(failed(d['judgments'][0])) if d['judgments'] else 'SEM JULGAMENTO',d['input_sha256']])
for sheet in (ws2,ws3):
 sheet.freeze_panes='D2';sheet.auto_filter.ref=sheet.dimensions
 for cell in sheet[1]:
  cell.fill=PatternFill('solid',fgColor='403080');cell.font=Font(color='FFFFFF',bold=True);cell.alignment=Alignment(wrap_text=True,vertical='top')
 for row in sheet.iter_rows(min_row=2):
  for cell in row:cell.alignment=Alignment(wrap_text=True,vertical='top')
 for col in range(1,sheet.max_column+1):sheet.column_dimensions[get_column_letter(col)].width=16
 for col in (4,5,6,7,8,9,10,11,12,17):
  if sheet==ws2:sheet.column_dimensions[get_column_letter(col)].width=38 if col in (4,10,11,12,17) else 27
 if sheet==ws2:
  for i in range(2,sheet.max_row+1):sheet.row_dimensions[i].height=90
wb.save('resultados/revisao_questoes.xlsx')
summary={'pares':len(pairs),'selecao_ids':selection,'contagens_primeiro_julgamento':{m:dict(c) for m,c in counts.items()},'qwen_avaliados':len(first['qwen']),'smollm3_avaliados':len(first['smollm3']),'sha256':hashlib.sha256(src.read_bytes()).hexdigest()}
Path('resultados/auditoria_resumo.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
styles=getSampleStyleSheet()
styles.add(ParagraphStyle(name='TitleH',parent=styles['Title'],fontSize=21,leading=25,textColor=colors.HexColor('#3e2a83'),spaceAfter=12))
styles.add(ParagraphStyle(name='BodyH',parent=styles['BodyText'],fontSize=10,leading=14,spaceAfter=8))
styles.add(ParagraphStyle(name='HeadH',parent=styles['Heading2'],textColor=colors.HexColor('#563ca7'),spaceBefore=10,spaceAfter=6))
def P(t,style='BodyH'):return Paragraph(escape(t),styles[style])
story=[P('HAILA-CBQ | Avaliação em andamento','TitleH'),P('Atualização para orientação · 8 de dezembro de 2026'),P('A arquitetura está implementada e os dois modelos foram comparados nos mesmos 100 núcleos. No protocolo atual, nenhum caso foi aprovado pelo JEV; a revisão das questões e do próprio avaliador está em andamento.'),P('1. Resultado do experimento pareado','HeadH')]
t=Table([[P('Indicador'),P('Qwen'),P('SmolLM3')],[P('Entradas / casos avaliados pelo JEV'),P('100 / 100'),P('100 / 64')],[P('Sem avaliação do JEV'),P('0'),P('36')],[P('Aprovados pelo JEV'),P('0'),P('0')],[P('Mediana do tempo de SLM'),P('286,5 s'),P('124,4 s')],[P('Tokens registrados no JEV'),P('1.172.440'),P('162.804')]],colWidths=[250,110,110],repeatRows=1)
t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#ece8fa')),('GRID',(0,0),(-1,-1),.4,colors.HexColor('#c9c2dd')),('VALIGN',(0,0),(-1,-1),'TOP')]))
story.extend([t,Spacer(1,9),P('Qwen teve 471 julgamentos e SmolLM3, 65. Os totais de tokens não representam o custo de uma única questão nem têm o mesmo número de chamadas. Todos os casos encerraram pelo orçamento definido.'),P('2. Por que o JEV reprovou?','HeadH'),P('No primeiro julgamento, o critério de plausibilidade do conjunto ficou abaixo do limiar em 100/100 casos do Qwen e 64/64 do SmolLM3. Gabarito único ficou abaixo em 100/100 e 62/64, respectivamente. Clareza do enunciado ficou abaixo em 1 caso por modelo. Essas contagens são do primeiro julgamento; não representam todos os julgamentos.'),P('Essas reprovações podem refletir problemas reais, limiar rigoroso, comportamento do avaliador ou uma combinação. Ainda não foi estabelecido quanto cabe a cada fator.'),P('3. Exemplos concretos','HeadH'),P('Qwen, Q017: pergunta o menor caminho em um grafo não ponderado e apresenta busca em largura como gabarito. O JEV apontou baixa plausibilidade em alternativas como “método dos mínimos quadrados” e “solução ótima”. Isso merece revisão de qualidade dos distratores.'),P('SmolLM3, Q007: descreve aprendizagem com recompensas e apresenta aprendizado por reforço como gabarito. Os distratores são variações de “aprendizado por descida” com nomes de busca; parecem repetitivos e exigem revisão.'),P('Os exemplos são ilustrativos: não provam a porcentagem de itens bons. A planilha reúne os primeiros julgamentos dos 64 pares em uma seleção priorizada e mantém em branco as decisões de revisão.'),P('4. Avaliação do RAG e resultados históricos','HeadH'),P('Em um conjunto histórico separado de 100 questões, o cosseno médio entre objetivo pedagógico e referência foi 0,719, ante 0,321 com referência trocada. A referência original superou esse controle simples em 100/100 casos. O resultado indica proximidade temática, não suporte factual.'),P('A avaliação experimental das 100 questões históricas está em andamento; não equivale ao Faithfulness oficial do Ragas. No último registro informado havia 94 avaliações; a execução posterior não foi confirmada aqui.'),P('5. Próximos passos','HeadH'),P('Revisar a planilha com exemplos reais e confrontar as decisões do JEV; documentar os casos sem avaliação; concluir a avaliação histórica; calcular métricas adicionais somente com entradas adequadas; consolidar código, dados e limitações no Git.'),P('Fonte: 200 JSONs da campanha pareada e resultados históricos já calculados. Avaliações automáticas não estabelecem validade pedagógica ou psicométrica. Não há revisão humana concluída nesta entrega.')])
SimpleDocTemplate('resultados/nota_professor.pdf',pagesize=A4,rightMargin=42,leftMargin=42,topMargin=38,bottomMargin=38).build(story)
print('Pares selecionados:',selection)
print('Contagens:',summary['contagens_primeiro_julgamento'])
