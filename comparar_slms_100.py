import argparse
import hashlib
import json
import time
from pathlib import Path
import experimento_100_haila_jev_pareado as exp

ap = argparse.ArgumentParser()
ap.add_argument("modelo", choices=["qwen", "smollm3"])
ap.add_argument("--limite", type=int, default=100)
args = ap.parse_args()
if not 1 <= args.limite <= 100:
    raise SystemExit("--limite deve estar entre 1 e 100.")

raiz = Path(__file__).resolve().parent
pasta = raiz / "evaluation/results/comparacao-slms-100-v1"
pasta.mkdir(parents=True, exist_ok=True)

def salvar(path, obj):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    tmp.replace(path)

def verificar():
    h = exp.http_json("GET", "/health", timeout=30)
    if h.get("slm_backend") != args.modelo:
        raise SystemExit(
            f"Modelo ativo: {h.get('slm_backend')}; esperado: {args.modelo}."
        )
    j = exp.http_json("GET", "/settings/jev", timeout=30)
    if j.get("enabled"):
        raise SystemExit(
            "JEV está ligado. Desligue-o igualmente nas duas configurações "
            "antes de iniciar esta campanha."
        )
    return h

health = verificar()
casos = [
    {"case_id": c["case_id"], "payload": exp.payload_for(c)}
    for c in exp.cases_100()
]
conteudo = json.dumps(casos, ensure_ascii=False, sort_keys=True).encode()
matriz = pasta / "matriz.json"
if matriz.exists():
    if json.loads(matriz.read_text()) != casos:
        raise SystemExit("A matriz mudou. Preserve esta campanha e crie outra.")
else:
    salvar(matriz, casos)

destino = pasta / args.modelo
destino.mkdir(exist_ok=True)
salvar(destino / f"health-{time.time_ns()}.json", health)
print("Modelo:", args.modelo, flush=True)
print("Matriz SHA256:", hashlib.sha256(conteudo).hexdigest(), flush=True)
print("Saída:", destino, flush=True)

for i, caso in enumerate(casos[:args.limite], 1):
    cid = caso["case_id"]
    arquivo = destino / f"{cid}.json"
    registro = json.loads(arquivo.read_text()) if arquivo.exists() else {
        "case_id": cid, "modelo": args.modelo,
        "specification": caso["payload"], "tentativas": []
    }
    if registro.get("finalizado"):
        print(f"[{i}/100] {cid}: já registrado", flush=True)
        continue

    verificar()
    if not registro.get("request_id"):
        criado = exp.http_json("POST", "/requests", caso["payload"], timeout=30)
        registro["request_id"] = criado["id"]
        salvar(arquivo, registro)

    rid = registro["request_id"]
    inicio = time.perf_counter()
    tentativa = {"inicio_unix": time.time()}
    print(f"[{i}/100] {cid}: gerando — {rid}", flush=True)
    try:
        tentativa["resposta"] = exp.http_json(
            "POST", f"/requests/{rid}/generate", timeout=1800
        )
    except Exception as exc:
        tentativa["erro"] = {
            "tipo": type(exc).__name__, "mensagem": str(exc)
        }
    tentativa["segundos"] = round(time.perf_counter() - inicio, 4)
    registro["tentativas"].append(tentativa)

    try:
        registro["history"] = exp.http_json(
            "GET", f"/requests/{rid}", timeout=30
        )
    finally:
        salvar(arquivo, registro)

    estado = (registro["history"].get("request") or {}).get("state")
    resposta = tentativa.get("resposta") or {}
    estado = estado or resposta.get("state")
    registro["estado"] = estado
    registro["finalizado"] = estado in {
        "GENERATION_COMPLETED", "GENERATION_FAILED"
    }
    salvar(arquivo, registro)
    print(f"{cid}: {estado} | {tentativa['segundos']:.1f}s", flush=True)

    if "erro" in tentativa or not registro["finalizado"]:
        raise SystemExit(
            "Campanha pausada; registro e ID preservados. "
            "Confira o erro antes de retomar com o mesmo comando."
        )
    time.sleep(45)

print("Lote concluído. Históricos completos preservados.", flush=True)
