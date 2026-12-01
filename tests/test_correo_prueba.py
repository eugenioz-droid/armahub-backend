# 30-nov: botón «Enviar correo de prueba» (Calidad → Mailing). Llega SÓLO a quien lo pide; sólo
# admin/admin_calidad; si el correo no está configurado responde 503 sin intentar enviar.
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("ARMAHUB_INIT_DB", "0")
os.environ.setdefault("JWT_SECRET", "prueba-local-correo-xxxxxxxxxxxxxxxxxxxxxxxxxxxx")
fallos = 0


def check(n, c):
    global fallos
    print(("  OK  " if c else "  XX  ") + n)
    if not c:
        fallos += 1


from fastapi.testclient import TestClient
from armahub import admin, mailer, auth
from armahub.main import create_app

app = create_app()
enviados = []
admin.audit = lambda *a, **k: None
mailer.send_email = lambda to, subject, html, **k: enviados.append((to, subject)) or {"id": "x"}
mailer.health = lambda: {"mail": "ok", "via": "resend", "from": "notificaciones@armahub.cl"}
app.dependency_overrides[auth.require_admin_or_admin_calidad] = lambda: {"email": "jefa@armacero.cl", "role": "admin"}
c = TestClient(app)

r = c.post("/admin/correo-prueba")
check("responde ok y dice a quién llegó", r.status_code == 200 and r.json().get("destino") == "jefa@armacero.cl")
check("se manda una sola vez y sólo al usuario conectado", enviados == [(["jefa@armacero.cl"], "ArmaHub · Correo de prueba")])

mailer.health = lambda: {"mail": "remitente-de-pruebas"}
enviados.clear()
r = c.post("/admin/correo-prueba")
check("sin correo configurado: 503 y no intenta enviar", r.status_code == 503 and not enviados)

app.dependency_overrides.clear()
r = c.post("/admin/correo-prueba")
check("sin sesión de admin no entra", r.status_code in (401, 403))

print("\nFALLOS: %d" % fallos if fallos else "\nTODO OK")
sys.exit(1 if fallos else 0)
