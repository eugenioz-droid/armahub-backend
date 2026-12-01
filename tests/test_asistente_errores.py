# 30-nov: dos errores del chat del asistente que vio el refactor del bloque 4.
# 1) Un timeout de la API mostraba «no se pudo conectar» (502): APITimeoutError es subclase de
#    APIConnectionError y se preguntaba después. Debe ser 504 «tardó demasiado».
# 2) El aviso «mi respuesta se cortó por largo» se agregaba después de pegar los avisos al texto
#    y nunca llegaba al usuario.
import os, sys, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("ARMAHUB_INIT_DB", "0")
os.environ.setdefault("JWT_SECRET", "prueba-local-asistente-xxxxxxxxxxxxxxxxxxxxxxxxxx")
fallos = 0


def check(n, c):
    global fallos
    print(("  OK  " if c else "  XX  ") + n)
    if not c:
        fallos += 1


from armahub import asistente


class APIStatusError(Exception): pass
class AuthenticationError(APIStatusError): pass
class RateLimitError(APIStatusError): pass
class APIConnectionError(Exception): pass
class APITimeoutError(APIConnectionError): pass


sdk = types.SimpleNamespace(APIStatusError=APIStatusError, AuthenticationError=AuthenticationError,
                            RateLimitError=RateLimitError, APIConnectionError=APIConnectionError,
                            APITimeoutError=APITimeoutError)
e = asistente._http_de_error_api(sdk, APITimeoutError("timed out"), "x@x.cl")
check("un timeout responde 504 «tardó demasiado», no «no se pudo conectar»",
      e.status_code == 504 and "tardo demasiado" in e.detail)
e = asistente._http_de_error_api(sdk, APIConnectionError("red caída"), "x@x.cl")
check("un corte de red sigue respondiendo 502 «no se pudo conectar»",
      e.status_code == 502 and "No se pudo conectar" in e.detail)

r = asistente._respuesta_chat(None, None, "Hola", [], types.SimpleNamespace(stop_reason="max_tokens"))
check("si la respuesta se cortó por largo, el aviso llega al texto", "se cortó por largo" in r["texto"])
r = asistente._respuesta_chat(None, None, "Hola", [], types.SimpleNamespace(stop_reason="end_turn"))
check("si no se cortó, no aparece el aviso", "se cortó" not in r["texto"])

print("\nFALLOS: %d" % fallos if fallos else "\nTODO OK")
sys.exit(1 if fallos else 0)
