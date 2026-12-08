"""Geração suplementar limitada, aplicada somente após estagnação do SLM."""
import json
import os

def gerar(nucleo, existentes, rejeitados, quantidade):
    if not os.getenv('GROQ_API_KEY'):
        raise RuntimeError('Recuperação indisponível: GROQ_API_KEY não configurada.')
    from openai import OpenAI
    client = OpenAI(api_key=os.environ['GROQ_API_KEY'], base_url='https://api.groq.com/openai/v1', timeout=60, max_retries=0)
    modelo = os.getenv('HAILA_FALLBACK_MODEL', os.getenv('HAILA_STEM_MODEL','openai/gpt-oss-120b'))
    dados = {'enunciado':nucleo.enunciado,'gabarito':nucleo.resposta_correta,'explicacao':nucleo.explicacao,'ja_aceitos':existentes,'evitar':rejeitados[-30:],'quantidade_necessaria':quantidade}
    resposta=client.chat.completions.create(model=modelo, messages=[{'role':'system','content':'Crie distratores de múltipla escolha em português. Cada um deve ser incorreto no cenário, plausível, distinto da resposta correta e dos demais. Preserve símbolos, números e dependências funcionais com precisão. Não altere o enunciado nem o gabarito. Retorne somente JSON no formato {"distratores":[{"texto":"...","erro":"...","por_que_e_falso":"..."}]}. Gere no máximo oito candidatos.'},{'role':'user','content':json.dumps(dados,ensure_ascii=False)}],temperature=0.7,response_format={'type':'json_object'})
    conteudo=resposta.choices[0].message.content or '{}'
    parsed=json.loads(conteudo); itens=parsed.get('distratores') if isinstance(parsed,dict) else None
    if not isinstance(itens,list): raise ValueError('Resposta de recuperação sem lista de distratores.')
    from .contracts import DistratorGerado
    candidatos=[]
    for item in itens[:8]:
        if isinstance(item,dict) and isinstance(item.get('texto'),str) and item['texto'].strip():
            candidatos.append(DistratorGerado(item['texto'].strip(),str(item.get('erro') or ''),str(item.get('por_que_e_falso') or '')))
    uso=getattr(resposta,'usage',None)
    return candidatos, {'modelo':modelo,'origem':'fallback_llm','token_usage_remote':{'prompt_tokens':getattr(uso,'prompt_tokens',None),'completion_tokens':getattr(uso,'completion_tokens',None),'total_tokens':getattr(uso,'total_tokens',None)}}
