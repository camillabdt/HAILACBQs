"""Executa ou retoma uma questão pelos mesmos endpoints do Studio."""

import argparse
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


SPECIFICATION = {
    "solicitante_id": "piloto-haila-1.0",
    "curso": "Computação",
    "objeto_conhecimento": "Transações e isolamento",
    "objetivo_pedagogico": "Diferenciar leitura suja de leitura não repetível em transações concorrentes",
    "dificuldade": 3,
}


def request(base_url, path, body=None):
    if body is None:
        query = Request(base_url + path)
    else:
        query = Request(
            base_url + path,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
    with urlopen(query, timeout=900 if body is not None else 15) as response:
        return json.load(response)


def save(path, report):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--saida", type=Path, default=Path("runtime/piloto-operacional.json"))
    parser.add_argument("--retomar", action="store_true", help="reusa a solicitação registrada na saída")
    args = parser.parse_args()
    base_url = args.base_url.rstrip("/")
    output_exists = args.saida.exists()
    if args.retomar != output_exists:
        parser.error("--retomar exige uma saída existente; para uma nova execução, escolha uma saída nova")

    args.saida.parent.mkdir(parents=True, exist_ok=True)
    report = json.loads(args.saida.read_text(encoding="utf-8")) if args.retomar else {
        "base_url": base_url,
        "specification": SPECIFICATION,
    }
    if report["base_url"] != base_url:
        parser.error("use a mesma API e o mesmo banco da execução original")

    report.pop("error", None)
    report.pop("history_error", None)
    try:
        health = request(base_url, "/health")
        report["runtime"] = {
            key: health.get(key)
            for key in (
                "build", "generation_pipeline", "llm_configured", "slm_backend",
                "slm_base_model", "slm_configured", "slm_mode",
                "jev_enabled", "jev_configured", "jev_mode", "jev_model",
            )
        }
        missing = [model for model in ("llm", "slm") if not health.get(f"{model}_configured")]
        if health.get("jev_enabled") and not health.get("jev_configured"):
            missing.append("jev")
        if missing:
            raise RuntimeError("Configuração pendente: " + ", ".join(missing))

        if "request_id" not in report:
            created = request(base_url, "/requests", report["specification"])
            report["request_id"] = created["id"]
            save(args.saida, report)
        path = "/requests/" + quote(report["request_id"], safe="")
        try:
            report["result"] = request(base_url, path + "/generate", {})
        finally:
            # A solicitação permanece consultável quando o provedor falha.
            try:
                report["history"] = request(base_url, path)
            except (HTTPError, URLError, TimeoutError) as exc:
                report["history_error"] = str(exc)
    except (RuntimeError, HTTPError, URLError, TimeoutError) as exc:
        report["error"] = str(exc)

    save(args.saida, report)
    print(report.get("error") or report.get("result", {}).get("state", "Estado indisponível"))
    print(f"Registro: {args.saida}")
    if report.get("error") or report.get("history_error"):
        return 2
    return 0 if report.get("result", {}).get("state") == "GENERATION_COMPLETED" else 2


if __name__ == "__main__":
    raise SystemExit(main())
