"""Backend experimental SmolLM3 v3. Sem alteração do backend Qwen."""
from __future__ import annotations
import json, os, threading, time
from pathlib import Path

class SmolLM3DistractorGenerator:
    def __init__(self, base_model, adapter_path):
        self.base_model=base_model
        self.adapter_path=Path(adapter_path)
        self.model=f'{base_model}+LoRA:{self.adapter_path.name}'
        self._model=None; self._tokenizer=None
        self._lock=threading.RLock()
        self.config=json.loads((self.adapter_path/'haila_inferencia.json').read_text(encoding='utf-8'))
        if self.base_model!=self.config['modelo']:
            raise RuntimeError('Modelo base não corresponde ao adapter SmolLM3 v3.')

    @staticmethod
    def recursos(torch):
        device=os.getenv('HAILA_SMOLLM3_DEVICE','auto').strip()
        if device=='auto':device='cuda:0' if torch.cuda.is_available() else 'cpu'
        if device not in ('cpu','cuda','cuda:0'):raise ValueError('Device esperado: auto, cpu ou cuda:0.')
        if device.startswith('cuda'):
            if not torch.cuda.is_available():raise RuntimeError('CUDA não está disponível neste computador.')
            livre,_=torch.cuda.mem_get_info(0)
            if livre < 8*1024**3:raise RuntimeError('SmolLM3 FP16 precisa de margem de memória: menos de 8 GiB livres na GPU. Não foi carregado.')
        else:
            info=Path('/proc/meminfo')
            if info.exists():
                linhas=dict((l.split(':',1)[0],l.split(':',1)[1].strip()) for l in info.read_text().splitlines())
                livre=int(linhas['MemAvailable'].split()[0])*1024
                if livre < 14*1024**3:
                    raise RuntimeError(f'SmolLM3 FP32 em CPU: apenas {livre/1024**3:.1f} GiB de RAM disponíveis. O teste exige 14 GiB livres por precaução e não carregou os pesos. Pare o backend Qwen e outros programas antes de repetir; se a RAM total for insuficiente, teste em uma máquina com mais memória/GPU.')
        return device

    def _load(self):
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
        base=AutoModelForCausalLM.from_pretrained(self.base_model,revision=self.config['revisao'],
            dtype=dtype,low_cpu_mem_usage=True,device_map={'':device})
        # Não fundir em CPU: evita uma cópia extra dos pesos durante a fusão.
        model=PeftModel.from_pretrained(base,str(self.adapter_path),is_trainable=False)
        model.config.use_cache=True
        self._tokenizer=tok;self._model=model.eval();self.device=device

    def mensagens(self,nucleo):
        usuario=self.config['prefixo_usuario']+str(nucleo.enunciado)+'\n\n### Resposta correta:\n'+str(nucleo.resposta_correta)+'\n\n### Saida:\n'
        return [{'role':'system','content':'/system_override /no_think\n'+self.config['system']},
                {'role':'user','content':usuario}]

    def _amostra(self,nucleo,numero):
        import torch
        ids=self._tokenizer.apply_chat_template(self.mensagens(nucleo),tokenize=True,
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
            for n in range(1,amostras+1):
                raw,trace=self._amostra(nucleo,n);trace['resposta_bruta']=raw;trace['rejeicoes']=[]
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
            if not candidatos:raise ValueError('SmolLM3 não produziu candidatos novos após as verificações; tente outra questão. Nenhuma aprovação semântica foi presumida.')
            inp=sum(x['input_tokens'] for x in rastros);out=sum(x['output_tokens'] for x in rastros)
            return candidatos,{'modelo':self.model,'adapter_path':str(self.adapter_path),
                'base_revision':self.config['revisao'],'prompt_version':'smollm3-v3-exato',
                'normalizacoes':normalizacoes,'amostras':len(rastros),'candidatos_gerados':len(candidatos),
                'target_count':alvo,'modo_incremental':True,'rastros_smollm3':rastros,
                'semantica':'nao_certificada_pelo_carregador','device':self.device,
                'token_usage_local':{'input_tokens':inp,'output_tokens':out,'total_tokens':inp+out}}
