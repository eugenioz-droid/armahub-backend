# -*- coding: utf-8 -*-
"""CORREO DIARIO DE CC CONFIRMADOS MODIFICADOS (10-dic). Sin base de datos: la tabla, la fecha, las variables de la
plantilla, los destinatarios y la decisión de enviar (con una base simulada).

Correr con: python tests/test_correo_cc_modificados.py
"""
import os
import sys
from datetime import date, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("DATABASE_URL", "postgresql://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET", "test-local-secret-que-no-vale-en-produccion")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from armahub import correo_cc_modificados as M  # noqa: E402

fallos = 0


def check(nombre, cond, detalle=""):
    global fallos
    print(("  OK  " if cond else "  XX  ") + nombre + ("" if cond else "  -- " + str(detalle)[:300]))
    if not cond:
        fallos += 1


def f(cc, estado="Open", dia=9, conf=1000.0, hoy=1100.0, cambios=None, cub="jrodriguez", repro=False):
    return {"id": hash(cc) % 1000, "cc": cc, "obra": "Hospital Illapel", "descr": "Muros piso 3", "cubicador": cub,
            "estado": estado, "modificado": datetime(2026, 12, dia, 15, 40), "kg_confirmado": conf, "kg_actual": hoy,
            "cambios": cambios, "reprogramado": repro}


CAMBIOS = {"n": {"agregadas": 2, "quitadas": 1, "cambiadas": 3}, "por_diametro": [["12mm", 100.0, 135.0], ["16 mm", 50.0, 40.0]]}

print("Reglas")
check("barras como la pantalla: +2 · −1 · 3 cambiadas", M.barras(f("A", cambios=CAMBIOS)) == "+2 · −1 · 3 cambiadas")
check("sin foto antes del cambio: «Sin foto»", M.barras(f("A")) == "Sin foto")
check("por diámetro, con el φ como lo escribe aSa («12mm»): φ12 +35 · φ16 −10", M.por_diametro(f("A", cambios=CAMBIOS)) == "φ12 +35 · φ16 −10",
      M.por_diametro(f("A", cambios=CAMBIOS)))
check("diferencia: kilos de hoy menos los confirmados", M.diferencia(f("A")) == 100.0)
check("sin kilos al confirmar no hay diferencia", M.diferencia(f("A", conf=None)) is None)
check("un día: 09-12-2026", M.texto_fecha([f("A"), f("B")]) == "09-12-2026")
check("varios días: 06-12 al 08-12-2026", M.texto_fecha([f("A", dia=8), f("B", dia=6)]) == "06-12 al 08-12-2026")
check("destinatarios: separa por coma, punto y coma o línea; sin repetidos ni basura",
      M.destinatarios("a@x.cl, b@x.cl; A@x.cl\nnadie, c@x.cl") == ["a@x.cl", "b@x.cl", "c@x.cl"])

print("\nEl correo")
filas = [f("CC-1", estado="Processed", cambios=CAMBIOS, repro=True), f("CC-2", hoy=900.0)]
tabla = M.tabla_html(filas, lambda login: {"jrodriguez": "J Rodriguez"}.get(login, login))
check("la tabla trae las 9 columnas de la pantalla", all(c in tabla for c in M.COLUMNAS))
check("con el nombre del cubicador, no su login", "J Rodriguez" in tabla and "jrodriguez" not in tabla)
check("Processed en rojo y con «Reprogramado»", "Processed · Reprogramado" in tabla and M.ROJO in tabla)
check("la diferencia con signo y miles con punto: +100 y −100", "+100" in tabla and "−100" in tabla)
plantilla = {"asunto": "CC modificados · {{fecha}} · {{cantidad}} código(s)",
             "cuerpo": "<p>El {{fecha}}:</p>{{tabla}}<a href=\"{{enlace}}\">Ver</a>"}
asunto, cuerpo = M.armar(plantilla, filas, lambda x: x, "https://www.armahub.cl/#mod=reclamos&tab=auditorias&sub=confirmados")
check("asunto con fecha y cantidad", asunto == "CC modificados · 09-12-2026 · 2 código(s)", asunto)
check("cuerpo con la tabla y el enlace a la línea de Auditorías",
      "<table" in cuerpo and "sub=confirmados" in cuerpo and "{{" not in cuerpo)


print("\nCuándo se manda (base simulada)")


class Cur:
    def __init__(self, plantilla, enviado, filas):
        self.p, self.enviado, self.filas, self.res, self.sql = plantilla, enviado, filas, None, []

    def execute(self, sql, args=None):
        self.sql.append((sql, args))
        if "FROM correo_templates" in sql:
            self.res = [self.p] if self.p else []
        elif "FROM correo_envios_auto" in sql:
            self.res = [(1,)] if self.enviado else []
        elif "FROM cc_modificados m" in sql:
            self.res = self.filas
        else:
            self.res = []

    def fetchone(self):
        return self.res[0] if self.res else None

    def fetchall(self):
        return self.res

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Conn:
    def __init__(self, cur):
        self.c = cur

    def cursor(self):
        return self.c

    def commit(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


enviados = []
import armahub.mailer as mailer  # noqa: E402
mailer.send_email = lambda to, subject, html, **k: enviados.append((to, subject))
FILA = (7, "CC-1", "Obra", "Desc", "jrodriguez", "Open", datetime(2026, 12, 9, 10, 0), 1000, 1100, None, None)
ACTIVA = ("CC · {{fecha}}", "{{tabla}}", True, "jose@x.cl, constanza@x.cl")


def correr(plantilla, enviado=False, filas=(FILA,)):
    cur = Cur(plantilla, enviado, list(filas))
    M.get_conn = lambda: Conn(cur)
    del enviados[:]
    return M.enviar_diario(hoy=date(2026, 12, 10)), cur


r, cur = correr(ACTIVA)
check("con cambios de ayer: se manda a los destinatarios de la plantilla",
      r["enviado"] and enviados == [(["jose@x.cl", "constanza@x.cl"], "CC · 09-12-2026")], (r, enviados))
check("y queda en la bitácora y marcado como avisado",
      any("INSERT INTO correo_envios_auto" in s for s, _ in cur.sql) and
      any("SET avisado_el = now()" in s for s, _ in cur.sql))
r, _ = correr(ACTIVA, filas=())
check("sin cambios: no se manda nada", not r["enviado"] and r["motivo"] == "sin cambios" and not enviados)
r, _ = correr(("a", "b", False, "jose@x.cl"))
check("plantilla apagada: no se manda", not r["enviado"] and r["motivo"] == "plantilla apagada" and not enviados)
r, _ = correr(ACTIVA, enviado=True)
check("uno por día: si ya salió hoy, no se repite", not r["enviado"] and r["motivo"] == "ya se envió hoy")
r, _ = correr(("a", "b", True, ""))
check("sin destinatarios: no se manda", not r["enviado"] and r["motivo"] == "sin destinatarios")

print(fallos and "\nFALLOS: %d" % fallos or "\nTODO OK")
sys.exit(1 if fallos else 0)
