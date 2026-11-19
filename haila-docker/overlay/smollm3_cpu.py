"""Cliente CPU llama.cpp. Modelo e LoRA locais verificados pelo manifesto."""
import hashlib,json,os,time,urllib.request,urllib.parse
from pathlib import Path

def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

class SmolCPU:
    def __init__(self,adapter,config):
        from transformers import AutoTokenizer
        root=Path(os.getenv('HAILA_PROJECT_ROOT',str(Path(__file__).resolve().parents[2])))
        self.folder=root/'models/smollm3-cpu';self.manifest=json.loads((self.folder/'manifesto.json').read_text())
        self.base=os.getenv('HAILA_SMOLLM3_CPU_URL','http://127.0.0.1:8089').rstrip('/')
        parsed=urllib.parse.urlsplit(self.base)
        if parsed.scheme!='http' or parsed.hostname not in ({'127.0.0.1','smollm3'} if os.getenv('HAILA_DOCKER')=='1' else {'127.0.0.1'}) or parsed.path or parsed.query:raise ValueError('O servidor CPU deve ser local em http://127.0.0.1:PORTA')
        if self.manifest['base_revision']!=config['revisao']:raise ValueError('GGUF de outra revisão do modelo')
        if digest(Path(adapter)/'adapter_model.safetensors')!=self.manifest['adapter_original_sha256']:raise ValueError('Adapter GGUF não corresponde ao LoRA instalado')
        for name,key in [('base-Q4_K_M.gguf','base_gguf_sha256'),('adapter-F16.gguf','adapter_gguf_sha256')]:
            if digest(self.folder/name)!=self.manifest[key]:raise ValueError('GGUF diverge do manifesto: '+name)
        status=self.request('/health')
        if status.get('status')!='ok':raise RuntimeError('Servidor ainda não está pronto')
        props=self.request('/v1/models')
        if (props.get('data') or [{}])[0].get('id')!='haila-smollm3-'+self.manifest['base_gguf_sha256'][:12]:raise RuntimeError('Servidor não é a conversão esperada. Use iniciar_cpu.sh deste pacote.')
        loras=self.request('/lora-adapters')
        if len(loras)!=1 or loras[0].get('id')!=0 or Path(loras[0].get('path','')).resolve()!=(self.folder/'adapter-F16.gguf').resolve():raise RuntimeError('Servidor não carregou o LoRA esperado')
        self.tok=AutoTokenizer.from_pretrained(str(adapter),use_fast=True);self.config=config

    def request(self,path,data=None):
        body=json.dumps(data).encode() if data is not None else None
        req=urllib.request.Request(self.base+path,data=body,headers={'Content-Type':'application/json'})
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req,timeout=float(os.getenv('HAILA_SMOLLM3_CPU_TIMEOUT','600'))) as r:return json.load(r)

    def complete(self,messages,max_tokens=768,sample=1,use_lora=True):
        text=self.tok.apply_chat_template(messages,tokenize=False,add_generation_prompt=True,enable_thinking=False)
        ids=self.tok.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,enable_thinking=False)
        if hasattr(ids,'get'):ids=ids.get('input_ids')
        if hasattr(ids,'ids'):ids=ids.ids
        if hasattr(ids,'tolist'):ids=ids.tolist()
        if isinstance(ids,(list,tuple)) and len(ids)==1:
            if hasattr(ids[0],'ids'):ids=ids[0].ids
            elif isinstance(ids[0],(list,tuple)):ids=ids[0]
        if not isinstance(ids,(list,tuple)) or not all(type(x) is int for x in ids):
            raise TypeError('Esperava uma única sequência de IDs inteiros.')
        ids=list(ids)
        server_ids=self.request('/tokenize',{'content':text,'add_special':False,'parse_special':True})['tokens']
        if ids!=server_ids:raise RuntimeError('Tokenização HF e GGUF divergente. Geração interrompida para preservar o prompt.')
        if len(ids)>2048:raise ValueError('Entrada excede 2048 tokens. Nenhum texto foi truncado.')
        start=time.perf_counter()
        result=self.request('/completion',{'prompt':ids,'n_predict':max_tokens,'temperature':0.0 if sample==1 else .4,'top_p':.9 if sample>1 else 1.0,'min_p':0.0,'top_k':0,'repeat_penalty':1.0,'seed':42+sample-1,'cache_prompt':False,'stream':False,'return_tokens':True,'lora':[{'id':0,'scale':1.0 if use_lora else 0.0}]})
        if result.get('truncated'):raise RuntimeError('O servidor truncou o contexto. Resultado rejeitado.')
        raw=result.get('content')
        if not isinstance(raw,str):raise RuntimeError('Servidor devolveu resposta sem conteúdo')
        return raw.strip(),{'input_tokens':len(ids),'output_tokens':result.get('tokens_predicted',len(result.get('tokens',[]))),'atingiu_limite':bool(result.get('stopped_limit',False)),'segundos':round(time.perf_counter()-start,3),'amostra':sample,'do_sample':sample>1,'engine':'llama.cpp-cpu','max_new_tokens':max_tokens,'max_input_tokens':2048,'quantizacao':'Q4_K_M+LoRA-F16','llama_commit':self.manifest['llama_commit'],'base_revision':self.manifest['base_revision'],'base_gguf_sha256':self.manifest['base_gguf_sha256'],'adapter_gguf_sha256':self.manifest['adapter_gguf_sha256'],'lora_scale':1.0 if use_lora else 0.0,'timings':result.get('timings')}

    def audit(self,nucleo,candidates):
        system='/system_override /no_think\nVocê avalia distratores. Responda somente JSON com a chave rejeicoes, uma lista de objetos com indice (base zero), codigo e motivo. Rejeite alternativas que respondem corretamente à questão, equivalem ao gabarito, usam termos inventados ou são implausíveis. Códigos: segunda_resposta, equivalente_gabarito, termo_nao_padronizado, fora_do_dominio, implausivel, nivel_conceitual_incompativel. Se não identificar problemas, responda {"rejeicoes":[]}.'
        user=json.dumps({'enunciado':nucleo.enunciado,'gabarito':nucleo.resposta_correta,'explicacao':getattr(nucleo,'explicacao',''),'distratores':[{'indice':i,'texto':c.texto} for i,c in enumerate(candidates)]},ensure_ascii=False)
        prov={'enabled':True,'modelo':self.config['modelo']+':base-Q4_K_M','modo':'smollm3-cpu-auditor-experimental','parse_ok':False,'candidatos_avaliados':len(candidates),'rejeitados':0,'semantica':'auditor_nao_calibrado','prompt_version':'smollm3-quality-v1'}
        try:raw,trace=self.complete([{'role':'system','content':system},{'role':'user','content':user}],512,1,False)
        except ValueError:return [],{**prov,'erro':'entrada_auditor_excede_limite'}
        prov.update(resposta_bruta=raw,rastro_cpu=trace,token_usage_local={'input_tokens':trace['input_tokens'],'output_tokens':trace['output_tokens'],'total_tokens':trace['input_tokens']+trace['output_tokens']})
        try:
            obj=json.loads(raw)
            if not isinstance(obj,dict) or not isinstance(obj.get('rejeicoes'),list):raise ValueError('schema')
            allowed={'segunda_resposta','equivalente_gabarito','termo_nao_padronizado','fora_do_dominio','implausivel','nivel_conceitual_incompativel'};out=[];seen=set()
            for x in obj['rejeicoes']:
                i=x.get('indice');c=x.get('codigo');m=x.get('motivo')
                if type(i) is not int or not 0<=i<len(candidates) or i in seen or c not in allowed or not isinstance(m,str) or not m.strip():raise ValueError('item')
                seen.add(i);out.append({'indice':i,'codigo':c,'motivo':m[:500],'texto':candidates[i].texto})
        except (ValueError,TypeError,AttributeError):return [],{**prov,'erro':'json_ou_schema_invalido'}
        return out,{**prov,'parse_ok':True,'rejeitados':len(out)}
