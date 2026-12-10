# -*- coding: utf-8 -*-
"""ADMINISTRACIÓN › MAILING (10-dic). Sin base de datos.

  1. El catálogo (armahub/mailing.py) tiene a TODOS los correos: cada `send_email` del repositorio está contado, y un
     envío nuevo obliga a sumarlo al catálogo (y a esta prueba).
  2. Estado de cada correo, interruptor y lo que dicen las bitácoras (con una base simulada).
  3. Las rutas: sólo admin; el listado de plantillas trae área y variables.
  4. Los correos de auditorías quedan en la bitácora con su clave.
  5. Pantallas: Administración salió del Hub (botón del banner, sólo admin), Mailing en Administración y Calidad
     sin Mailing (queda «Cierre Reclamos»).

Correr con: python tests/test_mailing.py
"""
import io
import os
import re
import sys
from contextlib import contextmanager

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("ARMAHUB_INIT_DB", "0")
os.environ.setdefault("DATABASE_URL", "postgresql://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET", "test-local-secret-que-no-vale-en-produccion")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from armahub import mailing as M  # noqa: E402

fallos = 0


def check(nombre, cond, detalle=""):
    global fallos
    print(("  OK  " if cond else "  XX  ") + nombre + ("" if cond else "  -- " + str(detalle)[:300]))
    if not cond:
        fallos += 1


def leer(*p):
    return io.open(os.path.join(ROOT, *p), encoding="utf-8").read()


print("1. El catálogo tiene a todos los correos")
# Dónde se llama a send_email y qué correos del catálogo salen de ahí. Si aparece un envío nuevo, esta tabla falla
# hasta que el correo se agregue a mailing.CORREOS.
ENVIOS = {
    "admin.py": (1, ["correo_prueba"]),
    "auditorias.py": (1, ["auditoria_asignada", "auditoria_cerrada"]),
    "correo_cc_modificados.py": (2, ["cc_modificados_diario"]),
    "protocolo_api.py": (1, ["protocolo_envio"]),
    "reclamos.py": (1, ["informe_validado", "aviso_reclamo_externo", "aviso_reclamo_interno"]),
}
hallados = {}
for f in sorted(os.listdir(os.path.join(ROOT, "armahub"))):
    if f.endswith(".py") and f != "mailer.py":
        n = len(re.findall(r"\bsend_email\(", leer("armahub", f)))
        if n:
            hallados[f] = n
check("cada archivo que manda correo está contado (y con la cantidad de envíos)",
      hallados == {k: v[0] for k, v in ENVIOS.items()}, hallados)
claves = [c["clave"] for c in M.CORREOS]
check("cada correo contado está en el catálogo",
      all(M.correo(k) for v in ENVIOS.values() for k in v[1]), claves)
check("el catálogo no tiene correos que nadie manda", sorted(claves) == sorted(k for v in ENVIOS.values() for k in v[1]))
check("claves únicas", len(set(claves)) == len(claves))
check("áreas conocidas", all(c["area"] in M.AREAS for c in M.CORREOS))
check("cada correo dice pestaña, disparo y destinatarios",
      all(c["pestana"] and c["disparo"] and c["destinatarios"] for c in M.CORREOS))
check("interruptor o prueba de plantilla exigen plantilla",
      all(c["plantilla"] for c in M.CORREOS if c["interruptor"] or c["prueba"] == "plantilla"))
check("hoy sólo el diario de CC modificados tiene interruptor", M.con_interruptor() == ("cc_modificados_diario",))
from armahub import admin  # noqa: E402
check("admin.py toma las automáticas del catálogo", admin.PLANTILLAS_AUTOMATICAS == M.con_interruptor())
SEMBRADAS = leer("armahub", "db.py") + leer("armahub", "migrations", "196_correo_cc_modificados.sql")
check("cada plantilla del catálogo está sembrada en una migración",
      all("'%s'" % c["plantilla"] in SEMBRADAS for c in M.CORREOS if c["plantilla"]))
MIG = leer("armahub", "migrations", "197_mailing_areas.sql")
for c in M.CORREOS:
    if c["plantilla"]:
        check("mig 197 le pone a %s el área del catálogo (%s)" % (c["plantilla"], c["area"]),
              re.search(r"SET area = '%s'[^;]*'%s'" % (c["area"], c["plantilla"]), MIG) is not None)
check("área de plantilla: la del catálogo; si no, la guardada; si no, «Otras»",
      M.area_de_plantilla("informe_validado", "X") == "Calidad" and M.area_de_plantilla("mia", "Obras") == "Obras"
      and M.area_de_plantilla("mia", "") == "Otras")
check("el historial une las cuatro bitácoras",
      all(t in M.SQL_ENVIOS for t in ("correo_envios_auto", "reclamo_envios", "protocolo_envios", "audit_log")))


print("\n2. Estado y bitácoras (base simulada)")


class Cur:
    def __init__(self, plantillas, envios=(), rowcount=1):
        self.plantillas, self.envios, self.rowcount, self.sql = plantillas, list(envios), rowcount, []

    def execute(self, sql, params=None):
        self.sql.append((sql, params))
        self._ult = sql

    def fetchall(self):
        if "FROM correo_templates" in self._ult:
            return self.plantillas
        if "GROUP BY clave" in self._ult:
            return self.envios
        return []


cur = Cur([(4, "cc_modificados_diario", False, "a@x.cl, b@x.cl"), (1, "informe_validado", True, "")],
          [("informe_validado", "2026-12-09T10:00:00+00:00", 12, 1), ("auditoria_asignada", "2026-12-08", 30, 0)])
filas = {f["clave"]: f for f in M.automaticos(cur)}
check("están todos los correos", list(filas) == claves)
check("el diario, apagado y con sus destinatarios fijos",
      filas["cc_modificados_diario"]["estado"] == "apagado"
      and filas["cc_modificados_diario"]["destinatarios"] == "a@x.cl, b@x.cl"
      and filas["cc_modificados_diario"]["plantilla_id"] == 4
      and filas["cc_modificados_diario"]["copia"] == "Copia: cubicador a cargo de cada código")
check("los avisos de reclamo: «sin disparo» (el envío existe, nadie lo llama)",
      filas["aviso_reclamo_externo"]["estado"] == "sin_disparo")
check("auditorías y protocolo: «siempre» y cuerpo fijo en código",
      filas["auditoria_asignada"]["estado"] == "siempre" and filas["protocolo_envio"]["plantilla"] is None)
check("último envío, cuántos y con error desde las bitácoras",
      filas["informe_validado"]["cantidad"] == 12 and filas["informe_validado"]["errores"] == 1
      and filas["auditoria_asignada"]["cantidad"] == 30 and filas["correo_prueba"]["cantidad"] == 0)
check("el resumen no cuenta las pruebas de una plantilla", "WHERE NOT prueba" in cur.sql[-1][0])

cur = Cur([])
M.fijar_activo(cur, "cc_modificados_diario", True)
check("activar: cambia «activo» de su plantilla", cur.sql[-1][1] == (True, "cc_modificados_diario"))
for clave in ("auditoria_asignada", "informe_validado", "no_existe"):
    try:
        M.fijar_activo(Cur([]), clave, True)
        check("%s no tiene interruptor" % clave, False)
    except LookupError:
        check("%s no tiene interruptor: LookupError" % clave, True)
try:
    M.fijar_activo(Cur([], rowcount=0), "cc_modificados_diario", False)
    check("sin la plantilla en la base: LookupError", False)
except LookupError:
    check("sin la plantilla en la base: LookupError", True)


print("\n3. Rutas")
from fastapi.testclient import TestClient  # noqa: E402
from armahub import auth  # noqa: E402
from armahub.main import create_app  # noqa: E402

app = create_app()
admin.audit = lambda *a, **k: None
BASE = Cur([(4, "cc_modificados_diario", False, "a@x.cl", ), (1, "informe_validado", True, "")])


class CurRutas(Cur):
    def fetchall(self):
        if "SELECT id, clave, nombre, asunto, cuerpo, activo, destinatarios, area" in self._ult:
            return [(1, "informe_validado", "Informe", "Asunto", "<p>x</p>", True, "", ""),
                    (9, "mia", "Mía", "A", "", True, "", "Obras")]
        if "ORDER BY fecha DESC" in self._ult:
            return [("auditoria_cerrada", "2026-12-10T09:00:00+00:00", "a@x.cl", "Auditoría A-1 cerrada", "enviado",
                     None, "sistema", False, "")]
        return super().fetchall()


ultimo = {}


@contextmanager
def conn_falsa():
    c = CurRutas([(4, "cc_modificados_diario", False, "a@x.cl"), (1, "informe_validado", True, "")])
    ultimo["cur"] = c

    class Conn:
        def cursor(self, *a, **k):
            @contextmanager
            def cm():
                yield c
            return cm()

        def commit(self):
            pass
    yield Conn()


admin.get_conn = conn_falsa
cli = TestClient(app)
check("sin sesión no entra", cli.get("/admin/mailing").status_code in (401, 403))
app.dependency_overrides[auth.require_admin] = lambda: {"email": "eugenio@armacero.cl", "role": "admin"}
r = cli.get("/admin/mailing")
check("admin: el catálogo con su estado y las áreas en orden",
      r.status_code == 200 and len(r.json()["correos"]) == len(M.CORREOS) and r.json()["areas"] == list(M.AREAS),
      r.text[:200])
r = cli.put("/admin/mailing/cc_modificados_diario/activo", json={"activo": True})
check("activar el diario", r.status_code == 200 and ultimo["cur"].sql[-1][1] == (True, "cc_modificados_diario"))
r = cli.put("/admin/mailing/auditoria_asignada/activo", json={"activo": False})
check("un correo sin interruptor: 400", r.status_code == 400)
r = cli.get("/admin/mailing/historial")
check("historial con nombre y área del catálogo",
      r.status_code == 200 and r.json()["envios"][0]["nombre"] == "Auditoría cerrada · resultado"
      and r.json()["envios"][0]["area"] == "Auditorías", r.text[:200])
app.dependency_overrides.clear()
app.dependency_overrides[auth.require_admin_or_admin_calidad] = lambda: {"email": "jefa@armacero.cl", "role": "admin_calidad"}
r = cli.get("/admin/correo-templates")
t = {x["clave"]: x for x in r.json()} if r.status_code == 200 else {}
check("plantillas: siguen abiertas a Calidad (el informe las lee) y traen área y variables",
      r.status_code == 200 and t["informe_validado"]["area"] == "Calidad"
      and "correlativo" in t["informe_validado"]["variables"] and t["mia"]["area"] == "Obras", r.text[:200])
check("...pero Mailing no: es sólo admin", cli.get("/admin/mailing").status_code in (401, 403))
app.dependency_overrides.clear()


print("\n4. Los correos de auditorías quedan en la bitácora")
from armahub import auditorias, mailer  # noqa: E402
anotados = []
auditorias.registrar_envio = lambda clave, para, asunto, error=None: anotados.append((clave, para, error))
mailer.is_configured = lambda: True
mailer.send_email = lambda **k: {"id": "x"}
r = auditorias._avisar_correo(["b@x.cl", "a@x.cl", "no-es-correo"], "Asunto", "Título", ["línea"],
                              clave="auditoria_asignada")
check("enviado: se anota con su clave y sus destinatarios",
      r["enviado"] and anotados == [("auditoria_asignada", ["a@x.cl", "b@x.cl"], None)], anotados)


def falla(**k):
    raise RuntimeError("buzón caído")


mailer.send_email = falla
anotados.clear()
r = auditorias._avisar_correo(["a@x.cl"], "Asunto", "Título", [], clave="auditoria_cerrada")
check("si falla: no tumba nada y queda anotado con el error",
      not r["enviado"] and anotados == [("auditoria_cerrada", ["a@x.cl"], "buzón caído")], anotados)
anotados.clear()
auditorias._avisar_correo([], "Asunto", "Título", [], clave="auditoria_cerrada")
check("sin destinatarios no se anota nada", anotados == [])
SRC = leer("armahub", "auditorias.py")
check("los cuatro envíos de auditorías dicen su clave",
      SRC.count('clave="auditoria_asignada"') == 3 and SRC.count('clave="auditoria_cerrada"') == 1)


print("\n5. Pantallas")
APP, REG, SH = leer("armahub", "templates", "app.html"), leer("armahub", "static", "js", "app", "registry.js"), \
    leer("armahub", "static", "js", "app", "shell.js")
AUTH = leer("armahub", "static", "js", "shared", "auth.js")
mod_admin = REG[REG.index("id: 'admin'"):]
check("Administración: sólo admin y fuera del Hub",
      "allowedRoles: ['admin']," in mod_admin[:400] and "enHub: false" in mod_admin[:400])
check("el Hub se salta los módulos con enHub false", "moduleDefinition.enHub === false" in SH)
check("botón «Administración» en el banner, escondido hasta saber el rol",
      'id="btnAdministracion"' in APP and "switchModule('admin')" in APP
      and APP.index('id="btnAdministracion"') < APP.index("cambiarMiClave()"))
check("...y sólo el rol admin lo ve", "currentRole === 'admin' ? '' : 'none'" in AUTH)
check("Mailing es pestaña de Administración",
      "class=\"tab-btn mod-admin\" onclick=\"switchTab('adm_mailing')\"" in APP
      and "{% include 'tabs/adm_mailing.html' %}" in APP and "features/admin/mailing.js" in APP
      and "adm_mailing: 'loadMailing'" in SH)
check("Calidad: la pestaña se llama Cierre Reclamos y ya no hay Mailing ahí",
      "switchTab('rec_settings')\" style=\"display:none;\">✅ Cierre Reclamos" in APP
      and "rec_settings: 'Cierre Reclamos'" in SH)
RS = leer("armahub", "templates", "tabs", "rec_settings.html")
check("Cierre Reclamos conserva su lista y sin plantillas ni sub-tabs",
      'id="recCierreLista"' in RS and "Plantillas" not in RS and "subtab" not in RS)
ML = leer("armahub", "templates", "tabs", "adm_mailing.html")
check("Mailing: Automáticos (la primera, activa), una por área e Historial",
      ML.index('data-sub="automaticos"') < ML.index('id="mlgNavAreas"') < ML.index('data-sub="historial"')
      and 'class="subtab activa" data-sub="automaticos"' in ML)
JS = leer("armahub", "static", "js", "features", "admin", "mailing.js")
check("acciones de Automáticos: Editar plantilla, Enviar prueba y Activar/Apagar",
      all(x in JS for x in ("'Editar plantilla'", "'Enviar prueba'", "'Apagar' : 'Activar'")))
check("el editor muestra las variables de cada plantilla", "'Variables: '" in JS)

print("\nFALLOS: %d" % fallos if fallos else "\nTODO OK")
sys.exit(1 if fallos else 0)
