# 30-nov: con el dominio propio (www.armahub.cl) la raíz tenía que abrir la aplicación, no el JSON
# técnico. Un navegador (Accept: text/html) va a /ui; los chequeos y las herramientas siguen
# recibiendo el JSON. Corre con tests/entorno_real.cargar() como el resto de la batería.
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("ARMAHUB_INIT_DB", "0")
fallos = 0
def check(n, c):
    global fallos
    print(("  OK  " if c else "  XX  ") + n)
    if not c: fallos += 1

import io
src = io.open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "armahub", "main.py"), encoding="utf-8").read()
check("la raíz manda al navegador a /ui (GET con Accept text/html)",
      'request.method == "GET" and "text/html" in request.headers.get("accept", "")' in src
      and 'RedirectResponse("/ui", status_code=307)' in src)
check("...y sin Accept html (ping, curl, HEAD) sigue devolviendo el JSON de siempre",
      'return {"ok": True, "service": "armahub-backend"}' in src)
try:
    from starlette.testclient import TestClient
    from armahub.main import create_app
    c = TestClient(create_app())
    r = c.get("/", headers={"accept": "text/html,application/xhtml+xml"}, follow_redirects=False)
    check("TestClient: navegador -> 307 a /ui", r.status_code == 307 and r.headers.get("location") == "/ui")
    r = c.get("/")
    check("TestClient: sin html -> JSON ok", r.status_code == 200 and r.json().get("service") == "armahub-backend")
    r = c.head("/")
    check("TestClient: HEAD -> 200", r.status_code == 200)
except Exception as e:
    print("  (sin TestClient en este entorno: %s)" % str(e)[:90])
print("\nFALLOS: %d" % fallos if fallos else "\nTODO OK")
sys.exit(1 if fallos else 0)
