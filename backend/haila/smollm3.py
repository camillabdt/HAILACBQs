"""Backend experimental SmolLM3 v3. Sem alteração do backend Qwen."""
from __future__ import annotations
import hashlib, json, os, threading, time
from pathlib import Path

class SmolCandidateBatchError(ValueError):
    """Preserva a resposta bruta mesmo quando o lote não fornece candidatos."""
    def __init__(self, provenance):
        super().__init__('SmolLM3 não produziu candidatos novos; consulte provenance/rastros_smollm3.')
        self.provenance = provenance

class SmolLM3DistractorGenerator:
    def __init__(self, base_model, adapter_path):
        self.base_model=base_model
        self.adapter_path=Path(adapter_path)
        self.model=f'{base_model}+LoRA:{self.adapter_path.name}'
        self._model=None; self._tokenizer=None
        self._lock=threading.RLock()
        self._sample_counts={}
        self.config=json.loads((self.adapter_path/'haila_inferencia.json').read_text(encoding='utf-8'))
        if self.base_model!=self.config['modelo']:
            raise RuntimeError('Modelo base não corresponde ao adapter SmolLM3 v3.')

    @staticmethod
    def recursos(torch):
        if os.getenv('HAILA_SMOLLM3_ENGINE','transformers')=='llamacpp':return 'cpu-llamacpp'
        device=os.getenv('HAILA_SMOLLM3_DEVICE','auto').strip()
        if device=='auto':device='cuda:0' if torch.cuda.is_available() else 'cpu'
        if device not in ('cpu','cuda','cuda:0'):raise ValueError('Device esperado: auto, cpu ou cuda:0.')
        if device.startswith('cuda'):
            if not torch.cuda.is_available():raise RuntimeError('CUDA não está disponível neste computador.')
            livre,_=torch.cuda.mem_get_info(0)
            modo=os.getenv('HAILA_SMOLLM3_QUANTIZATION','none').lower()
            if modo not in ('none','nf4'):raise ValueError('Quantização esperada: none ou nf4')
            margem=(4 if modo=='nf4' else 8)*1024**3
            if livre < margem:raise RuntimeError('SmolLM3 FP16 precisa de margem de memória: menos de 8 GiB livres na GPU. Não foi carregado.')
        else:
            if os.getenv('HAILA_SMOLLM3_QUANTIZATION','none').lower()!='none':
                raise RuntimeError('NF4 deste carregador exige CUDA. Não reduzimos a proteção de RAM em CPU.')
            info=Path('/proc/meminfo')
            if info.exists():
                linhas=dict((l.split(':',1)[0],l.split(':',1)[1].strip()) for l in info.read_text().splitlines())
                livre=int(linhas['MemAvailable'].split()[0])*1024
                if livre < 14*1024**3:
                    raise RuntimeError(f'SmolLM3 FP32 em CPU: apenas {livre/1024**3:.1f} GiB de RAM disponíveis. O teste exige 14 GiB livres por precaução e não carregou os pesos. Pare o backend Qwen e outros programas antes de repetir; se a RAM total for insuficiente, teste em uma máquina com mais memória/GPU.')
        return device

    def _load(self):
        if os.getenv('HAILA_SMOLLM3_ENGINE','transformers')=='llamacpp':
            from .smollm3_cpu import SmolCPU
            self._cpu=SmolCPU(self.adapter_path,self.config)
            self._model=self._cpu;self._tokenizer=self._cpu.tok
            self.device='cpu-llamacpp';self.quantizacao='Q4_K_M+LoRA-F16';return
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        from peft import PeftModel
        device=self.recursos(torch)
        torch.set_num_threads(max(1,int(os.getenv('HAILA_SLM_THREADS','4'))))
        conf=json.loads((self.adapter_path/'adapter_config.json').read_text())
        if conf['base_model_name_or_path']!=self.base_model:raise RuntimeError('Adapter pertence a outro modelo base.')
        tok=AutoTokenizer.from_pretrained(str(self.adapter_path),use_fast=True)
        tok.pad_token=tok.pad_token or tok.eos_token
        dtype=torch.float16 if device.startswith('cuda') else torch.float32
        load_args={'revision':self.config['revisao'],'dtype':dtype,'low_cpu_mem_usage':True,'device_map':{'':device}}
        self.quantizacao=os.getenv('HAILA_SMOLLM3_QUANTIZATION','none').lower()
        if self.quantizacao=='nf4':
            from transformers import BitsAndBytesConfig
            # Validar o kernel antes de baixar/carregar vários GB.
            import bitsandbytes as bnb
            probe=torch.randn(128,128,device=device,dtype=torch.float16)
            bnb.functional.quantize_4bit(probe,quant_type='nf4');del probe
            load_args['quantization_config']=BitsAndBytesConfig(load_in_4bit=True,
                bnb_4bit_quant_type='nf4',bnb_4bit_compute_dtype=torch.float16,bnb_4bit_use_double_quant=True)
        base=AutoModelForCausalLM.from_pretrained(self.base_model,**load_args)
        # Não fundir em CPU: evita uma cópia extra dos pesos durante a fusão.
        model=PeftModel.from_pretrained(base,str(self.adapter_path),is_trainable=False)
        model.config.use_cache=True
        self._tokenizer=tok;self._model=model.eval();self.device=device

    def mensagens(self,nucleo,evitar=None):
        usuario=self.config['prefixo_usuario']+str(nucleo.enunciado)+'\n\n### Resposta correta:\n'+str(nucleo.resposta_correta)
        evitar=[str(x).strip()[:300] for x in (evitar or []) if str(x).strip()][-6:]
        if evitar:
            usuario += ('\n\n### Orientação de nova tentativa:\n'
                        'As alternativas a seguir foram usadas ou rejeitadas; não as repita nem as parafraseie. '
                        'Proponha erros conceituais diferentes, incorretos e plausíveis. '
                        'Mantenha o formato JSON solicitado com quatro distratores.\n'
                        + json.dumps(evitar, ensure_ascii=False))
        usuario += '\n\n### Saida:\n'
        return [{'role':'system','content':'/system_override /no_think\n'+self.config['system']},
                {'role':'user','content':usuario}]

    def _amostra(self,nucleo,numero,evitar=None):
        if self.device=='cpu-llamacpp':
            return self._cpu.complete(self.mensagens(nucleo,evitar),max(64,min(2048,int(os.getenv('HAILA_SMOLLM3_MAX_NEW_TOKENS','768')))),numero,True)
        import torch
        ids=self._tokenizer.apply_chat_template(self.mensagens(nucleo,evitar),tokenize=True,
            add_generation_prompt=True,enable_thinking=False,return_tensors='pt').to(self.device)
        limite=int(os.getenv('HAILA_SLM_MAX_INPUT_TOKENS','2048'))
        if ids.shape[1]>limite:raise ValueError('Entrada SmolLM3 excede o limite; nenhum enunciado será truncado.')
        maximo=max(64,min(2048,int(os.getenv('HAILA_SLM_MAX_NEW_TOKENS','768'))))
        kwargs={'max_new_tokens':maximo,'do_sample':numero>1,'pad_token_id':self._tokenizer.pad_token_id,'use_cache':True}
        if numero>1:kwargs.update(temperature=.4,top_p=.9)
        if self.device.startswith('cuda'):torch.cuda.synchronize()
        inicio=time.perf_counter()
        with torch.inference_mode():
            out=self._model.generate(input_ids=ids,attention_mask=torch.ones_like(ids),**kwargs)
        if self.device.startswith('cuda'):torch.cuda.synchronize()
        novos=out[0,ids.shape[1]:]
        return self._tokenizer.decode(novos,skip_special_tokens=True).strip(),{
            'input_tokens':int(ids.shape[1]),'output_tokens':int(len(novos)),
            'atingiu_limite':len(novos)>=maximo,'segundos':round(time.perf_counter()-inicio,3),'amostra':numero,'do_sample':numero>1}

    def __call__(self,nucleo,feedback):
        return self.generate_candidates(nucleo,feedback,target_count=4)

    def generate_candidates(self,nucleo,feedback,target_count=4,avoid_texts=None,max_samples=None):
        from .generator import chave_semantica_curta, resumir_feedback_distratores, normalizar_distratores
        with self._lock:
            if self._model is None:self._load()
            rejeitados=resumir_feedback_distratores(feedback)
            vistos={chave_semantica_curta(x) for x in list(avoid_texts or [])+rejeitados}
            gabarito=chave_semantica_curta(nucleo.resposta_correta)
            candidatos=[];rastros=[];normalizacoes=[]
            alvo=max(1,int(target_count or 4));amostras=max(1,min(5,int(max_samples if max_samples is not None else os.getenv('HAILA_SMOLLM3_MAX_AMOSTRAS','3'))))
            chave=hashlib.sha256(json.dumps([str(nucleo.enunciado),str(nucleo.resposta_correta)],ensure_ascii=False).encode()).hexdigest()
            for n in range(1,amostras+1):
                numero=max(self._sample_counts.get(chave,0)+1,2 if vistos else 1)
                self._sample_counts[chave]=numero
                raw,trace=self._amostra(nucleo,numero,list(avoid_texts or [])+rejeitados);trace['resposta_bruta']=raw;trace['rejeicoes']=[]
                rastros.append(trace)
                try:obj=json.loads(raw)
                except ValueError:
                    trace['erro']='json_invalido';continue
                ds=obj.get('distratores') if isinstance(obj,dict) else None
                if not isinstance(ds,list) or len(ds)!=4 or not all(isinstance(x,str) and x.strip() for x in ds):
                    trace['erro']='schema_invalido';continue
                itens,ns=normalizar_distratores(obj);normalizacoes.extend(ns)
                for d in itens:
                    k=chave_semantica_curta(d.texto)
                    if not k or k==gabarito or k in vistos:
                        trace['rejeicoes'].append({'texto':d.texto,'motivo':'vazio_copia_ou_repeticao'});continue
                    vistos.add(k);candidatos.append(d)
                if len(candidatos)>=alvo:break
            inp=sum(x['input_tokens'] for x in rastros);out=sum(x['output_tokens'] for x in rastros)
            provenance={'modelo':self.model,'adapter_path':str(self.adapter_path),
                'base_revision':self.config['revisao'],'prompt_version':'smollm3-v3-feedback-v1','sampling_policy':'ordinal_por_nucleo-v2',
                'normalizacoes':normalizacoes,'amostras':len(rastros),'candidatos_gerados':len(candidatos),
                'target_count':alvo,'modo_incremental':True,'rastros_smollm3':rastros,
                'semantica':'nao_certificada_pelo_carregador','device':self.device,'quantizacao':self.quantizacao,
                'token_usage_local':{'input_tokens':inp,'output_tokens':out,'total_tokens':inp+out}}
            if not candidatos:raise SmolCandidateBatchError(provenance)
            return candidatos,provenance

    def validate_candidates_quality(self,nucleo,candidates):
        """Auditor experimental com o modelo base, sem LoRA de geração."""
        if os.getenv('HAILA_SMOLLM3_ENGINE','transformers')=='llamacpp':
            with self._lock:
                if self._model is None:self._load()
                return self._cpu.audit(nucleo,candidates)
        import torch
        with self._lock:
            if self._model is None:self._load()
            system='/system_override /no_think\nVocê avalia distratores. Responda somente JSON com a chave rejeicoes, uma lista de objetos com indice (base zero), codigo e motivo. Rejeite alternativas que respondem corretamente à questão, equivalem ao gabarito, usam termos inventados ou são implausíveis. Códigos: segunda_resposta, equivalente_gabarito, termo_nao_padronizado, fora_do_dominio, implausivel, nivel_conceitual_incompativel. Se não identificar problemas, responda {"rejeicoes":[]}.'
            user=json.dumps({'enunciado':nucleo.enunciado,'gabarito':nucleo.resposta_correta,'explicacao':getattr(nucleo,'explicacao',''),'distratores':[{'indice':i,'texto':c.texto} for i,c in enumerate(candidates)]},ensure_ascii=False)
            ids=self._tokenizer.apply_chat_template([{'role':'system','content':system},{'role':'user','content':user}],tokenize=True,add_generation_prompt=True,enable_thinking=False,return_tensors='pt').to(self.device)
            prov={'enabled':True,'modelo':self.base_model+':base-sem-adapter','modo':'smollm3-base-auditor-experimental','parse_ok':False,'candidatos_avaliados':len(candidates),'rejeitados':0,'semantica':'auditor_nao_calibrado','prompt_version':'smollm3-quality-v1'}
            if ids.shape[1]>int(os.getenv('HAILA_SLM_MAX_INPUT_TOKENS','2048')):
                return [],{**prov,'erro':'entrada_auditor_excede_limite'}
            with torch.inference_mode(),self._model.disable_adapter():
                output=self._model.generate(input_ids=ids,attention_mask=torch.ones_like(ids),max_new_tokens=512,do_sample=False,pad_token_id=self._tokenizer.pad_token_id,use_cache=True)
            raw=self._tokenizer.decode(output[0,ids.shape[1]:],skip_special_tokens=True).strip()
            prov['resposta_bruta']=raw;prov['token_usage_local']={'input_tokens':int(ids.shape[1]),'output_tokens':int(output.shape[1]-ids.shape[1]),'total_tokens':int(output.shape[1])}
            try:
                obj=json.loads(raw)
                if not isinstance(obj,dict) or not isinstance(obj.get('rejeicoes'),list):raise ValueError('schema')
                allowed={'segunda_resposta','equivalente_gabarito','termo_nao_padronizado','fora_do_dominio','implausivel','nivel_conceitual_incompativel'}
                rejected=[];seen=set()
                for item in obj['rejeicoes']:
                    if not isinstance(item,dict):raise ValueError('item')
                    i=item.get('indice');code=item.get('codigo');reason=item.get('motivo')
                    if type(i) is not int or not 0<=i<len(candidates) or i in seen or code not in allowed or not isinstance(reason,str) or not reason.strip():raise ValueError('rejeicao_invalida')
                    seen.add(i);rejected.append({'indice':i,'codigo':code,'motivo':reason[:500],'texto':candidates[i].texto})
            except (ValueError,TypeError):return [],{**prov,'erro':'json_ou_schema_invalido'}
            return rejected,{**prov,'parse_ok':True,'rejeitados':len(rejected)}

    def validate_candidates_semantically(self,nucleo,candidates):
        return self.validate_candidates_quality(nucleo,candidates)
