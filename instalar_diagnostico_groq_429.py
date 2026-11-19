#!/usr/bin/env python3
from pathlib import Path
from datetime import datetime

path = Path.home() / "HAILA" / "backend" / "haila" / "api.py"
text = path.read_text(encoding="utf-8")

old = """    except Exception as exc:
        rate_limited = getattr(exc,"status_code",None)==429 or exc.__class__.__name__=="RateLimitError"
        timed_out = exc.__class__.__name__ in {"APITimeoutError", "APIConnectionError"}
        if rate_limited or timed_out:
            status = 429 if rate_limited else 504
            code = "groq_rate_limit" if rate_limited else "groq_timeout"
            message = (
                "Limite da Groq atingido. Aguarde a renovação da cota ou escolha outro modelo."
                if rate_limited else
                "A Groq não respondeu dentro do limite de tempo. Tente novamente mais tarde."
            )
            repo.save_artifact(request_id,"provider_error",{
                "code":code,"status":status,"message":message,
            },{"provider":"groq"})
            try:
                repo.transition(request_id,None,Estado.GENERATION_FAILED,"HAILA",message,{"provider":"groq","status":status})
            except RuntimeError:
                # O artefato permanece disponível mesmo se a solicitação já
                # tiver alcançado um estado terminal concorrente.
                pass
            raise HTTPException(status,message) from exc
        raise
"""

new = """    except Exception as exc:
        rate_limited = getattr(exc,"status_code",None)==429 or exc.__class__.__name__=="RateLimitError"
        timed_out = exc.__class__.__name__ in {"APITimeoutError", "APIConnectionError"}
        if rate_limited or timed_out:
            status = 429 if rate_limited else 504
            code = "groq_rate_limit" if rate_limited else "groq_timeout"
            message = (
                "Limite da Groq atingido. Aguarde a renovação da cota ou escolha outro modelo."
                if rate_limited else
                "A Groq não respondeu dentro do limite de tempo. Tente novamente mais tarde."
            )

            # Observabilidade apenas: preserva mensagem e headers do provedor.
            response = getattr(exc, "response", None)
            headers = getattr(response, "headers", None) or {}
            wanted_headers = (
                "retry-after",
                "x-ratelimit-limit-requests",
                "x-ratelimit-remaining-requests",
                "x-ratelimit-reset-requests",
                "x-ratelimit-limit-tokens",
                "x-ratelimit-remaining-tokens",
                "x-ratelimit-reset-tokens",
                "x-request-id",
            )
            provider_headers = {
                key: headers.get(key)
                for key in wanted_headers
                if headers.get(key) is not None
            }
            provider_details = {
                "error_type": exc.__class__.__name__,
                "provider_message": str(exc)[:4000],
                "provider_body": repr(getattr(exc, "body", None))[:4000],
                "headers": provider_headers,
            }

            if rate_limited:
                print(
                    "[GROQ_RATE_LIMIT_DIAGNOSTIC]",
                    {"request_id": request_id, **provider_details},
                    flush=True,
                )

            repo.save_artifact(request_id,"provider_error",{
                "code":code,
                "status":status,
                "message":message,
                "provider_details":provider_details,
            },{"provider":"groq"})
            try:
                repo.transition(
                    request_id,
                    None,
                    Estado.GENERATION_FAILED,
                    "HAILA",
                    message,
                    {"provider":"groq","status":status},
                )
            except RuntimeError:
                # O artefato permanece disponível mesmo se a solicitação já
                # tiver alcançado um estado terminal concorrente.
                pass
            raise HTTPException(status,message) from exc
        raise
"""

if old not in text:
    raise SystemExit("❌ Bloco esperado não encontrado; nenhum arquivo foi alterado.")

stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
backup = path.with_name(f"api.py.backup-rate-limit-{stamp}")
backup.write_text(text, encoding="utf-8")

updated = text.replace(old, new, 1)
compile(updated, str(path), "exec")
path.write_text(updated, encoding="utf-8")

print("✅ Diagnóstico Groq 429 instalado.")
print("Backup:", backup)
print("Alterado:", path)
print("A geração não foi alterada; somente o logging/artefato do erro 429.")
