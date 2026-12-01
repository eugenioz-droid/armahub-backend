# 1-dic: tres brechas de la revisión de seguridad.
# 1) Las claves iban en la URL (login, alta, cambio y reseteo): la URL queda escrita en los
#    registros del servidor. Ahora van en el cuerpo.
# 2) Mínimo de 6 caracteres (y el alta no validaba nada): ahora 8 en toda clave que se fija.
# 3) Un usuario desactivado o borrado seguía con su sesión, y la renovación se la extendía.
import io, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("ARMAHUB_INIT_DB", "0")
os.environ.setdefault("JWT_SECRET", "prueba-local-claves-xxxxxxxxxxxxxxxxxxxxxxxxxxxx")
fallos = 0


def check(n, c):
    global fallos
    print(("  OK  " if c else "  XX  ") + n)
    if not c:
        fallos += 1


from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from armahub import auth as A


def codigo(f, *a):
    try:
        f(*a)
        return 200
    except HTTPException as e:
        return e.status_code


print("1. Las claves no viajan en la URL")
for archivo in ("armahub/templates/login.html", "armahub/templates/bootstrap.html",
                "armahub/static/js/shared/auth.js", "armahub/static/js/features/admin/index.js"):
    src = io.open(os.path.join(ROOT, archivo), encoding="utf-8").read()
    check("%s no arma la URL con la clave" % archivo,
          not re.search(r"URLSearchParams\(\{[^}]*password", src))
from fastapi.testclient import TestClient
from armahub.main import create_app
app = create_app()
ops = app.openapi()["paths"]
for ruta, metodo in (("/api/v1/auth/register", "post"), ("/api/v1/me/password", "post"),
                     ("/api/v1/admin/users/{user_id}/password", "patch"), ("/api/v1/bootstrap/create-admin", "post")):
    params = [p["name"] for p in ops[ruta][metodo].get("parameters", [])]
    check("%s %s no recibe la clave como parámetro de URL" % (metodo.upper(), ruta),
          not any("password" in p for p in params) and "requestBody" in ops[ruta][metodo])

print("\n2. Mínimo de 8 caracteres")
check("7 caracteres: rechazada", codigo(A.validar_clave_nueva, "1234567") == 400)
check("8 caracteres: aceptada", codigo(A.validar_clave_nueva, "12345678") == 200)

print("\n3. Usuario desactivado o borrado: sin sesión")


class _Req:
    method, url = "GET", type("U", (), {"path": "/api/v1/reclamos"})()


def sesion(email, rol_en_base):
    A._ROLES[email] = (rol_en_base, 1e18)  # lo que diría la base, sin ir a ella
    cred = HTTPAuthorizationCredentials(scheme="Bearer", credentials=A.create_token(email, "admin"))
    return codigo(A.get_current_user, _Req(), cred)


check("activo: entra", sesion("activo@x.cl", "admin") == 200)
check("desactivado o borrado (la base no da rol): 401 aunque el token diga admin",
      sesion("baja@x.cl", None) == 401)
c = TestClient(app)
r = c.post("/api/v1/auth/login", json={"email": "", "password": ""})
check("login sin datos: 422 con mensaje", r.status_code == 422)

print("\nFALLOS: %d" % fallos if fallos else "\nTODO OK")
sys.exit(1 if fallos else 0)
