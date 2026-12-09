def generate_candidates(self, nucleo, feedback, target_count=4, avoid_texts=None, max_samples=None):
    from .generator import chave_semantica_curta, resumir_feedback_distratores, normalizar_distratores_parciais
    with self._lock:
        if self._model is None:
            self._load()
        rejeitados = resumir_feedback_distratores(feedback)
        vistos = {chave_semantica_curta(x) for x in list(avoid_texts or []) + rejeitados}
        gabarito = chave_semantica_curta(nucleo.resposta_correta)
        candidatos = []
        rastros = []
        normalizacoes = []
        alvo = max(1, int(target_count or 4))
        amostras = max(1, min(5, int(max_samples if max_samples is not None else os.getenv('HAILA_SMOLLM3_MAX_AMOSTRAS', '3'))))
        chave = hashlib.sha256(json.dumps([str(nucleo.enunciado), str(nucleo.resposta_correta)], ensure_ascii=False).encode()).hexdigest()
        for n in range(1, amostras + 1):
            numero = max(self._sample_counts.get(chave, 0) + 1, 2 if vistos else 1)
            self._sample_counts[chave] = numero
            raw, trace = self._amostra(nucleo, numero, list(avoid_texts or []) + rejeitados)
            trace['resposta_bruta'] = raw
            trace['rejeicoes'] = []
            rastros.append(trace)
            try:
                obj = json.loads(raw)
            except ValueError:
                trace['erro'] = 'json_invalido'
                continue
            ds = obj.get('distratores') if isinstance(obj, dict) else None
            if not isinstance(ds, list) or not ds or (not all((isinstance(x, str) and x.strip() for x in ds))):
                trace['erro'] = 'schema_invalido'
                continue
            itens, ns = normalizar_distratores_parciais(obj)
            normalizacoes.extend(ns)
            for d in itens:
                k = chave_semantica_curta(d.texto)
                if not k or k == gabarito or k in vistos:
                    trace['rejeicoes'].append({'texto': d.texto, 'motivo': 'vazio_copia_ou_repeticao'})
                    continue
                vistos.add(k)
                candidatos.append(d)
            if len(candidatos) >= alvo:
                break
        inp = sum((x['input_tokens'] for x in rastros))
        out = sum((x['output_tokens'] for x in rastros))
        provenance = {'modelo': self.model, 'adapter_path': str(self.adapter_path), 'base_revision': self.config['revisao'], 'prompt_version': 'smollm3-v3-feedback-v1', 'parser_version': 'lista-candidatos-v2', 'sampling_policy': 'ordinal_por_nucleo-v2', 'normalizacoes': normalizacoes, 'amostras': len(rastros), 'candidatos_gerados': len(candidatos), 'target_count': alvo, 'modo_incremental': True, 'rastros_smollm3': rastros, 'semantica': 'nao_certificada_pelo_carregador', 'device': self.device, 'quantizacao': self.quantizacao, 'token_usage_local': {'input_tokens': inp, 'output_tokens': out, 'total_tokens': inp + out}}
        if not candidatos:
            raise SmolCandidateBatchError(provenance)
        return (candidatos, provenance)
