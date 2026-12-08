"""Experimento isolado, sem alterar a política de geração da API principal."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import uuid
# Reutiliza a mesma adaptação Docker do backend ao executar python -m.
if os.getenv('HAILA_DOCKER') == '1':
    import haila as _haila_package
    _overlay = Path('/opt/haila-overlay')
    if _overlay.is_dir() and str(_overlay) not in _haila_package.__path__:
        _haila_package.__path__.insert(0, str(_overlay))

from .contracts import NucleoQuestao, ReferenciaRAG, RedFlag
from .jev import JevSemanticEvaluator, DEFAULT_ENDPOINT, DEFAULT_MODEL
from .orchestrator import HailaOrchestrator, _candidate_key, _candidate_flags
from .repository import HailaRepository

POLICY = 'jev-localized-repair-experiment-v1'

def save(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    with tmp.open('w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)

def judge_checks(judge, state, checks, threshold):
    """Uma chamada com critérios binários explícitos, sem inventar justificativa."""
    if not checks:
        raise ValueError('Nenhum critério para avaliação')
    questions = {k: {'type': 'noul', 'instructions': instruction,
                    'criteria': {'true': 'O critério está atendido.',
                                 'false': 'O critério não está atendido.'}}
                 for k, instruction in checks.items()}
    started = time.perf_counter()
    raw = judge._post({'model': judge.model, 'state': state, 'questions': questions})
    answers = raw.get('answers')
    if not isinstance(answers, dict):
        raise ValueError('JEV não devolveu answers')
    scores = {}
    for key in checks:
        answer = answers.get(key)
        if not isinstance(answer, dict) or 'noul' not in answer:
            raise ValueError(f'Critério ausente: {key}')
        value = answer['noul']
        if isinstance(value, bool):
            raise ValueError(f'Probabilidade inválida: {key}')
        value = float(value)
        if not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError(f'Probabilidade fora do intervalo: {key}')
        scores[key] = {'probability_yes': value, 'pass': value >= threshold}
    return {'criteria': scores, 'threshold': threshold,
            'instructions': checks, 'usage': raw.get('usage'),
            'model_resolved': raw.get('model'),
            'seconds': round(time.perf_counter() - started, 4)}

class FrozenStem:
    def __init__(self, fixture):
        self.fixture = fixture
        self.model = fixture['llm']
    def __call__(self, specification, reference, feedback):
        return NucleoQuestao(**self.fixture['stem']), {
            'model': self.model, 'frozen_source_request': self.fixture['source_id'],
            'policy': POLICY, 'new_remote_stem_call': False}

class ExperimentOrchestrator(HailaOrchestrator):
    def __init__(self, repo, *, judge=None, threshold=.8, max_repairs=2):
        super().__init__(repo)
        self.judge = judge
        self.threshold = threshold
        self.max_repairs = max_repairs
        self.timing = {}
    def _load_or_generate_stem(self, rid, req, reference, stem_generator):
        started = time.perf_counter()
        stem, warnings = super()._load_or_generate_stem(rid, req, reference, stem_generator)
        if not self.judge:
            return stem, warnings
        from .structural import avaliar_nucleo
        from .orchestrator import _FATAL_STEM_CODES
        # Never invalidate distractors already tied to a previous nucleus.
        for cycle in range(3):
            result = judge_checks(self.judge,
                {'nucleo': stem.to_dict(), 'specification': req['specification'],
                 'reference': reference.to_dict()}, {
                  'comando_claro': 'O enunciado apresenta uma tarefa explícita, autocontida e sem ambiguidade material?',
                  'gabarito_correto': 'A resposta correta fornecida responde corretamente ao comando e às premissas do enunciado?',
                  'resposta_completa': 'A resposta correta, por si só e sem depender da explicação ou das alternativas, responde a todas as partes explícitas do comando? Se o comando pedir identificação específica, como uma dependência funcional, a resposta a identifica explicitamente?',
                  'comando_criterio_unico': ('O comando define com clareza uma única tarefa e o tipo de resposta esperado, de forma que respostas corretas em níveis diferentes de generalidade não disputem o gabarito? Por exemplo, não confundir tipo de dependência com forma normal violada ou consequência. Considere a resposta correta fornecida.'),
                  'explicacao_coerente': 'A explicação é correta e consistente com o enunciado e com a resposta correta?',
                  'alinhamento': 'O núcleo avalia o objetivo pedagógico solicitado?'}, self.threshold)
            self.repo.save_artifact(rid, 'JEV_STEM_CHECK', result, {'policy': POLICY, 'cycle': cycle})
            failed = [k for k, v in result['criteria'].items() if not v['pass']]
            if not failed:
                self.timing['nucleus_validation_seconds'] = round(time.perf_counter() - started, 4)
                return stem, warnings
            feedback = [RedFlag('jev_nucleo_revisar', 'NUCLEO', k,
                'Critério abaixo do limiar experimental: ' + k + '. '
                + result['instructions'][k], 'NUCLEO').to_dict()
                for k in failed]
            if 'resposta_completa' in failed or 'comando_criterio_unico' in failed:
                feedback.append({'codigo': 'jev_comando_gabarito_revisar', 'etapa': 'NUCLEO',
                    'campo': 'enunciado', 'reparo': 'NUCLEO',
                    'evidencia': ('Reformule o comando para solicitar uma única decisão e uma classe precisa de resposta. '
                        'O gabarito deve responder de modo completo a tudo que foi perguntado; '
                        'não misture mecanismo, consequência e classificação como respostas concorrentes. '
                        'Preserve o objetivo pedagógico e justifique o gabarito.')})
            self.repo.record_flags(rid, feedback)
            if cycle == 2:
                raise RuntimeError('Limite de regenerações do núcleo atingido; tentativas preservadas.')
            if self.repo.load_distractor_pool(rid):
                raise RuntimeError('Núcleo precisa de revisão e há distratores já associados; crie nova solicitação.')
            # A reprovação de um JEV é um sinal, não uma explicação semântica detalhada.
            previous = stem.to_dict()
            feedback.append({'codigo': 'jev_nucleo_anterior', 'etapa': 'NUCLEO',
                'campo': 'nucleo', 'evidencia': json.dumps(previous, ensure_ascii=False),
                'reparo': 'NUCLEO'})
            candidate, prov = stem_generator(req['specification'], reference, feedback)
            self.repo.increment_attempt(rid, 'stem')
            self.repo.save_artifact(rid, 'STEM', candidate.to_dict(),
                {**prov, 'policy': POLICY, 'repair_cycle': cycle + 1})
            flags = avaliar_nucleo(candidate, reference.texto)
            self.repo.save_artifact(rid, 'STEM_QUALITY_FLAGS', [f.to_dict() for f in flags],
                {'policy': POLICY, 'repair_cycle': cycle + 1})
            if any(f.codigo in _FATAL_STEM_CODES for f in flags):
                raise RuntimeError('Núcleo regenerado sem campos essenciais; tentativas preservadas.')
            # Invalidate the older checkpoint only by adding the new candidate as latest;
            # the next judge evaluation still decides whether it can progress.
            self.repo.save_artifact(rid, 'STEM_CHECKPOINT', candidate.to_dict(),
                {**prov, 'locked': False, 'quality_flags': [f.to_dict() for f in flags],
                 'policy': POLICY, 'repair_cycle': cycle + 1})
            stem, warnings = candidate, flags
        raise AssertionError('Fluxo inesperado')
    def _grow_pool(self, *args, **kwargs):
        started = time.perf_counter()
        try:
            return super()._grow_pool(*args, **kwargs)
        finally:
            self.timing['pool_generation_seconds'] = self.timing.get('pool_generation_seconds', 0) + time.perf_counter() - started
    def _select_four(self, nucleo, distractor_generator, pool):
        selected, provenance = super()._select_four(nucleo, distractor_generator, pool)
        provenance['modelo'] = 'active_pool_selection'
        return selected, provenance
    def _quality_gate_pool(self, rid, req, stem, generator, pool, feedback):
        if not self.judge:
            return pool, feedback, [], {'enabled': False, 'verified': False,
                'reason': 'experimental_baseline_without_semantic_gate'}
        rejected_total = 0
        fallback_attempted = False
        for cycle in range(self.max_repairs + 1):
            if len(pool) < 4 and cycle > 0 and not fallback_attempted:
                # Uma recuperação remota limitada, registrada separadamente;
                # os candidatos ainda passam pelas regras e pelo mesmo JEV.
                fallback_attempted = True
                try:
                    from .haila_fallback import gerar
                    avoid = self._rejected_texts(rid)
                    candidates, provenance = gerar(stem, [d.texto for d in pool], avoid, 4 - len(pool))
                    self.repo.save_artifact(rid, 'JEV_FALLBACK_BATCH',
                        [d.to_dict() for d in candidates], {**provenance, 'cycle': cycle})
                    seen = {_candidate_key(d.texto) for d in pool}
                    rejected_keys = {_candidate_key(t) for t in avoid}
                    for candidate in candidates:
                        key = _candidate_key(candidate.texto)
                        if key and key not in seen and key not in rejected_keys and not _candidate_flags(stem, candidate):
                            pool.append(candidate)
                            seen.add(key)
                            if len(pool) == 4:
                                break
                    self.repo.save_distractor_pool(rid, pool, {'policy': POLICY,
                        'cycle': cycle, 'source': 'fallback_llm', 'required': 4})
                except Exception as exc:
                    self.repo.save_artifact(rid, 'JEV_FALLBACK_ERROR',
                        {'type': type(exc).__name__, 'message': str(exc)[:500]}, {'cycle': cycle})
            if len(pool) < 4:
                pool, feedback = self._grow_pool(rid, req, stem, generator, feedback, pool)
            active = list(pool[:4])
            checks = {}
            for i in range(4):
                checks[f'd{i}_incorreto'] = f'A alternativa de índice {i} é necessariamente falsa diante de TODAS as premissas do enunciado e não responde ao comando? Rejeite se for total ou parcialmente correta de modo a também responder à pergunta, mesmo que use termos diferentes do gabarito; formas normais inferiores podem continuar verdadeiras.'
                checks[f'd{i}_plausivel'] = f'O distrator de índice {i} representa um erro conceitual plausível e está no mesmo nível e formato do gabarito?'
                checks[f'd{i}_distinto'] = f'O distrator de índice {i} tem significado diferente dos demais? Alternativas do mesmo tipo podem ser distintas quando valores, símbolos, setas, sinais, ordem ou negação alteram seu significado; não as considere duplicadas apenas por formato semelhante.'
            checks['conjunto_resposta_unica'] = (
                'Considere o enunciado, o gabarito e TODOS os distratores juntos. '
                'O gabarito responde integralmente a cada exigência do comando e é a única '
                'alternativa defensável? Reprove se algum distrator também responder '
                'corretamente, ainda que tenha formulação diferente ou seja parcialmente verdadeiro; '
                'reprove também se o gabarito omitir uma identificação pedida no comando.')
            result = judge_checks(self.judge,
                {'nucleo': stem.to_dict(), 'specification': req['specification'],
                 'distratores': [d.to_dict() for d in active]}, checks, self.threshold)
            self.timing['candidate_judge_seconds'] = self.timing.get('candidate_judge_seconds', 0) + result['seconds']
            bad = {i: [k for k, v in result['criteria'].items()
                       if k.startswith(f'd{i}_') and not v['pass']] for i in range(4)}
            bad = {i: keys for i, keys in bad.items() if keys}
            if not result['criteria']['conjunto_resposta_unica']['pass']:
                # Um julgamento global não identifica qual alternativa é o problema.
                # Todos entram em revisão; não se inventa uma culpada específica.
                for i in range(4):
                    bad.setdefault(i, []).append('conjunto_resposta_unica')
            self.repo.save_artifact(rid, 'JEV_CANDIDATE_CHECK', {
                'cycle': cycle, 'candidates': [d.to_dict() for d in active],
                'rejected_indices': list(bad), **result}, {'policy': POLICY})
            if not bad:
                return pool, feedback, [], {'enabled': True, 'verified': True,
                    'verified_by': 'jev_experimental_threshold', 'threshold': self.threshold,
                    'human_verified': False, 'checks': cycle + 1, 'repairs': cycle,
                    'rejected_total': rejected_total, 'fallback_attempted': fallback_attempted}
            if cycle == self.max_repairs:
                # O conjunto entregue é exatamente o conjunto avaliado no último
                # ciclo. Preservar avaliações e explicitar que a validação falhou.
                issues = []
                for i, keys in bad.items():
                    issues.append(RedFlag(
                        'jev_reparo_esgotado_revisao', 'DISTRATORES',
                        f'distratores[{i}]',
                        'JEV não aprovou os critérios ' + ', '.join(keys)
                        + '; alternativa: ' + active[i].texto,
                        'DISTRATORES'))
                self.repo.record_flags(rid, [f.to_dict() for f in issues])
                self.repo.save_artifact(rid, 'JEV_CANDIDATE_REVIEW_REQUIRED', {
                    'cycle': cycle, 'candidates': [d.to_dict() for d in active],
                    'rejected_indices': list(bad), 'criteria_below_threshold': bad,
                    'verified': False, 'requires_human_review': True,
                }, {'policy': POLICY})
                return active, feedback, issues, {
                    'enabled': True, 'verified': False,
                    'reason': 'jev_repair_limit_reached',
                    'requires_human_review': True,
                    'threshold': self.threshold, 'checks': cycle + 1,
                    'repairs': cycle, 'rejected_total': rejected_total,
                    'unapproved_indices': list(bad), 'fallback_attempted': fallback_attempted,
                }
            rejected = {_candidate_key(active[i].texto) for i in bad}
            feedback = []
            for i, keys in bad.items():
                candidate = active[i]
                reason = 'Critérios abaixo do limiar experimental: ' + ', '.join(keys)
                code = ('distrator_parafraseia_gabarito' if any(k.endswith('_incorreto') for k in keys)
                        else 'distrator_implausivel' if any(k.endswith('_plausivel') for k in keys)
                        else 'distrator_repetido')
                item = {'codigo': code, 'etapa': 'DISTRATORES',
                        'campo': f'distratores[{i}]', 'evidencia': reason,
                        'reparo': 'DISTRATORES', 'alternativa_rejeitada': candidate.texto}
                feedback.append(item)
                self.repo.record_flags(rid, [item])
                self.repo.save_artifact(rid, 'DISTRACTOR_CANDIDATE_REJECTED_QUALITY',
                    candidate.to_dict(), {'gate': 'jev', 'reason': reason,
                                          'cycle': cycle, 'policy': POLICY})
            rejected_total += len(bad)
            reserves = {_candidate_key(d.texto) for d in pool[4:]}
            pool = [d for d in pool if _candidate_key(d.texto) not in rejected]
            for d in pool[:4]:
                if _candidate_key(d.texto) in reserves:
                    self.repo.save_artifact(rid, 'DISTRACTOR_RESERVE_PROMOTED',
                        d.to_dict(), {'gate': 'jev', 'cycle': cycle, 'policy': POLICY})
            self.repo.save_distractor_pool(rid, pool, {'policy': POLICY, 'cycle': cycle,
                'required': 4, 'accepted_total': len(pool), 'rejected_total': rejected_total})
        raise AssertionError('Fluxo inesperado')

def worker(args):
    from .generator import slm_generator_from_env
    from .redflags import deterministic_analyzer_from_env
    fixture = json.loads(Path(args.input).read_text())
    folder = Path(args.out)
    repo = HailaRepository(str(folder / (args.worker + '.sqlite3')))
    judge = None
    if args.worker == 'jev':
        judge = JevSemanticEvaluator(api_key=os.getenv('TYPESAFE_API_KEY', ''),
            endpoint=os.getenv('HAILA_JEV_ENDPOINT', DEFAULT_ENDPOINT),
            model=os.getenv('HAILA_JEV_MODEL', DEFAULT_MODEL),
            timeout_seconds=float(os.getenv('HAILA_JEV_TIMEOUT_SECONDS', '20')),
            max_retries=0, mode='gate', pass_threshold=args.threshold,
            fail_policy='error')
    runner = ExperimentOrchestrator(repo, judge=judge, threshold=args.threshold,
                                    max_repairs=args.max_repairs)
    request = runner.solicitar('experimento-jev-reparo', fixture['specification'], 1, 3)
    rid = request['id']
    record = {'arm': args.worker, 'request_id': rid, 'source_id': fixture['source_id'],
              'policy': POLICY, 'threshold': args.threshold, 'max_repairs': args.max_repairs,
              'same_frozen_nucleus': True, 'semantic_human_approval': False,
              'status': 'RUNNING', 'started_unix': time.time()}
    output = folder / (args.worker + '.json')
    save(output, record)
    start = time.perf_counter()
    try:
        record['result'] = runner.executar(rid,
            lambda spec: ReferenciaRAG(**fixture['reference']), FrozenStem(fixture),
            slm_generator_from_env(), deterministic_analyzer_from_env(), judge)
        record['status'] = record['result']['state']
    except KeyboardInterrupt:
        record['status'] = 'CLIENT_INTERRUPTED'
    except Exception as exc:
        # Não incluir respostas de provedores que possam conter detalhes da conta.
        record['status'] = 'ERROR'
        record['error'] = {'type': type(exc).__name__}
        if isinstance(exc, RuntimeError) and str(exc).startswith(('JEV pediu', 'Limite de reparos', 'SLM local')):
            record['error']['message'] = str(exc)
    finally:
        record['total_seconds'] = round(time.perf_counter() - start, 4)
        record['stage_seconds'] = {k: round(v, 4) for k, v in runner.timing.items()}
        record['history'] = repo.history(rid)
        arts = record['history'].get('artifacts', [])
        record['metrics'] = {
            'generator_batches': sum(a['kind'] in {'DISTRACTOR_BATCH', 'DISTRACTOR_BATCH_ERROR'} for a in arts),
            'jev_candidate_checks': sum(a['kind'] == 'JEV_CANDIDATE_CHECK' for a in arts),
            'jev_stem_checks': sum(a['kind'] == 'JEV_STEM_CHECK' for a in arts),
            'jev_final_checks': sum(a['kind'] == 'JEV_SEMANTIC_EVALUATION' for a in arts),
            'jev_rejections': sum(a['kind'] == 'DISTRACTOR_CANDIDATE_REJECTED_QUALITY'
                                  and a.get('provenance', {}).get('gate') == 'jev' for a in arts)}
        traces = []
        source_counts = {}
        for artifact in arts:
            if artifact['kind'] not in {'DISTRACTOR_BATCH', 'DISTRACTOR_BATCH_ERROR'}:
                continue
            prov = artifact.get('provenance') or {}
            for source in prov.get('fontes', []):
                name = source.get('fonte', 'unknown')
                source_counts[name] = source_counts.get(name, 0) + int(source.get('adicionados') or 0)
            def collect(value):
                if isinstance(value, dict):
                    for key, child in value.items():
                        if key == 'rastros_smollm3' and isinstance(child, list):
                            traces.extend(child)
                        else:
                            collect(child)
                elif isinstance(value, list):
                    for child in value:
                        collect(child)
            collect(prov)
        record['metrics']['candidate_sources_added'] = source_counts
        record['metrics']['smollm3_generation_calls'] = len(traces)
        record['metrics']['smollm3_input_tokens'] = sum(int(t.get('input_tokens') or 0) for t in traces)
        record['metrics']['smollm3_output_tokens'] = sum(int(t.get('output_tokens') or 0) for t in traces)
        finals = [a for a in arts if a['kind'] == 'JEV_SEMANTIC_EVALUATION']
        if finals:
            criteria = finals[-1]['payload'].get('criteria', {})
            record['final_jev_all_criteria_pass'] = bool(criteria) and all(v.get('decision') == 'PASS' for v in criteria.values())
            record['stage_seconds']['final_jev_seconds'] = float(finals[-1].get('provenance', {}).get('latency_ms') or 0) / 1000
        else:
            record['final_jev_all_criteria_pass'] = None
        save(output, record)
        print(args.worker, record['status'], record['total_seconds'], 's', flush=True)
    return 0

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source-id')
    ap.add_argument('--threshold', type=float, required=True,
                    help='Limiar experimental, ainda não calibrado com docentes')
    ap.add_argument('--max-repairs', type=int, default=2)
    ap.add_argument('--worker', choices=['baseline', 'jev'])
    ap.add_argument('--input')
    ap.add_argument('--out')
    args = ap.parse_args()
    if not math.isfinite(args.threshold) or not 0 < args.threshold <= 1 or not 0 <= args.max_repairs <= 3:
        ap.error('threshold deve estar em (0,1], max-repairs entre 0 e 3')
    if args.worker:
        return worker(args)
    if not os.getenv('TYPESAFE_API_KEY', '').strip():
        raise SystemExit('TYPESAFE_API_KEY ausente no contêiner. Não altere HAILA_JEV_ENABLED da campanha.')
    root = Path(os.getenv('HAILA_PROJECT_ROOT', Path(__file__).resolve().parents[2]))
    db = Path(os.getenv('HAILA_DB', root / 'runtime/haila.sqlite3'))
    # Abre o banco da campanha somente para leitura.
    with sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True) as con:
        con.row_factory = sqlite3.Row
        if args.source_id:
            row = con.execute('SELECT * FROM versions WHERE request_id=? ORDER BY version_number DESC LIMIT 1', (args.source_id,)).fetchone()
        else:
            row = con.execute('SELECT * FROM versions ORDER BY created_at DESC LIMIT 1').fetchone()
        if row is None:
            raise SystemExit('Nenhuma questão salva encontrada para congelar o núcleo')
        req = con.execute('SELECT * FROM requests WHERE id=?', (row['request_id'],)).fetchone()
        reference = con.execute("SELECT * FROM artifacts WHERE request_id=? AND kind='REFERENCE' ORDER BY created_at DESC LIMIT 1", (row['request_id'],)).fetchone()
        stem = con.execute("SELECT * FROM artifacts WHERE request_id=? AND kind='STEM_CHECKPOINT' ORDER BY created_at DESC LIMIT 1", (row['request_id'],)).fetchone()
    if not reference or not stem:
        raise SystemExit('Solicitação sem referência ou núcleo salvo. Informe outra --source-id')
    fixture = {'source_id': row['request_id'], 'stem': json.loads(stem['payload_json']),
               'reference': json.loads(reference['payload_json']),
               'specification': json.loads(req['specification_json']),
               'llm': json.loads(row['provenance_json']).get('llm', 'frozen-source')}
    folder = root / 'runtime/jev-repair-tests' / (time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:8])
    folder.mkdir(parents=True, exist_ok=False)
    save(folder / 'input.json', fixture)
    sources = {}
    for name in ['jev_repair_experiment.py', 'orchestrator.py', 'generator.py', 'hybrid.py', 'smollm3.py', 'jev.py']:
        path = Path(__file__).with_name(name)
        sources[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    save(folder / 'policy.json', {'policy': POLICY, 'source_hashes': sources,
        'threshold': args.threshold, 'max_repairs': args.max_repairs,
        'backend': os.getenv('HAILA_SLM_BACKEND'),
        'order': ['baseline', 'jev'], 'same_hardware': True,
        'limitations': ['uma questão, sem inferência estatística',
                       'ordem fixa, cache do servidor pode favorecer o segundo braço',
                       'RAG e geração remota do núcleo excluídos do tempo',
                       'limiar experimental sem calibração humana',
                       'avaliação pelo mesmo juiz não é validação independente']})
    print('Núcleo de origem:', fixture['source_id'], '\nSaída:', folder, flush=True)
    print('Execute sem a campanha de 100 ou geração pelo front em paralelo.', flush=True)
    for arm in ['baseline', 'jev']:
        subprocess.run([sys.executable, '-m', 'haila.jev_repair_experiment', '--worker', arm,
            '--input', str(folder / 'input.json'), '--out', str(folder),
            '--threshold', str(args.threshold), '--max-repairs', str(args.max_repairs)], check=True, env={**os.environ, 'HAILA_SUSTAINABLE_PIPELINE': '1'})
    results = {arm: json.loads((folder / (arm + '.json')).read_text()) for arm in ['baseline', 'jev']}
    save(folder / 'resumo.json', {arm: {k: r.get(k) for k in ['status', 'total_seconds', 'stage_seconds', 'metrics', 'final_jev_all_criteria_pass']}
                                 for arm, r in results.items()})
    with (folder / 'questoes.md').open('w') as f:
        for arm, r in results.items():
            q = (r.get('history', {}).get('latest_version') or {}).get('question')
            f.write(f'## {arm}\n\nEstado: {r["status"]}\nTempo: {r["total_seconds"]} s\n\n')
            if q:
                f.write(q['enunciado'] + '\n\n')
                for i, a in enumerate(q['alternativas']):
                    f.write(f'{chr(65+i)}) {a}\n\n')
                f.write('Gabarito: ' + chr(65+q['correta']) + '\n\n')
    print(json.dumps(json.loads((folder / 'resumo.json').read_text()), ensure_ascii=False, indent=2))
    print('Relatórios preservados em:', folder)
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
