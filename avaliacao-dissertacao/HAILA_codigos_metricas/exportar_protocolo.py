"""Exporta a proveniência da campanha sem salvar credenciais nem textos."""
import argparse
import hashlib
import json
from pathlib import Path

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("resultados", type=Path)
args = p.parse_args()
fields = ("backend", "batches", "slm", "judge", "runner_sha256",
          "code_sha256", "adapter_sha256", "judge_threshold")
env_keys = ("HAILA_SMOLLM3_ENGINE", "HAILA_SMOLLM3_DEVICE",
            "HAILA_SMOLLM3_QUANTIZATION", "HAILA_SMOLLM3_MAX_NEW_TOKENS",
            "HAILA_QWEN_MAX_NEW_TOKENS", "HAILA_SLM_MAX_INPUT_TOKENS",
            "HAILA_SLM_THREADS", "HAILA_SLM_TEMPERATURE", "HAILA_SLM_TOP_P")
out = {}
for model in ("qwen", "smollm3"):
    protocols, versions, cases = {}, set(), {}
    for path in sorted((args.resultados / model).glob("Q[0-9][0-9][0-9].json")):
        r = json.loads(path.read_text())
        cfg = r["protocol"]
        if cfg["backend"] != model or r["case_id"] != path.stem:
            p.error(f"Registro incompatível: {path}")
        clean = {k: cfg[k] for k in fields if k in cfg}
        clean["environment"] = {k: cfg["environment"][k] for k in env_keys
                                if k in cfg.get("environment", {})}
        fingerprint = hashlib.sha256(json.dumps(clean, sort_keys=True).encode()).hexdigest()
        protocols[fingerprint] = clean
        cases[path.stem] = {"sha256": r["input_sha256"], "protocolo": fingerprint}
        versions.update(j.get("model_resolved") for j in r["judgments"]
                        if j.get("model_resolved"))
    if not cases:
        p.error(f"Nenhum JSON por questão para {model} em {args.resultados}")
    out[model] = {"casos": cases, "protocolos": protocols,
                  "versoes_jev_resolvidas": sorted(versions)}
print(json.dumps(out, indent=2, ensure_ascii=False))
