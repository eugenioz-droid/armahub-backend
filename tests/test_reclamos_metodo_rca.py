"""EL MÉTODO DE CAUSA RAÍZ LO DECIDE EL ÁREA (02-dic).

Usuario: abrir 5 Por Qué donde el área tiene matriz Ishikawa rompe la herramienta, porque
esas causas no se pueden tabular. 5 Por Qué queda como método de respaldo: sólo se ofrece
cuando el área no tiene matriz. La pantalla muestra sólo el método del área y el servidor
rechaza 5 Por Qué en un área con matriz.

Correr con: python tests/test_reclamos_metodo_rca.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("JWT_SECRET", "test-local-secret-que-no-vale-en-produccion")

from fastapi import HTTPException  # noqa: E402
from armahub import reclamos as R  # noqa: E402

fallos = 0


def check(nombre, cond, detalle=""):
    global fallos
    print(("  OK  " if cond else "  XX  ") + nombre + (("  -- " + str(detalle)[:120]) if not cond else ""))
    if not cond:
        fallos += 1


class _Cur:
    """Cursor de mentira: responde si el área tiene matriz."""
    def __init__(self, areas_con_matriz):
        self.areas = set(areas_con_matriz)
        self._r = None

    def execute(self, sql, params=None):
        self._r = (params[0] in self.areas,)

    def fetchone(self):
        return self._r


def _rechaza(cur, body, rec):
    try:
        R._exigir_ishikawa_si_hay_matriz(cur, body, rec)
        return False
    except HTTPException as e:
        return e.status_code == 400


def _leer(*p):
    return open(os.path.join(ROOT, *p), encoding="utf-8").read()


cur = _Cur({6})
print("TEST: el método de causa raíz lo decide el área")

print("\n1. Servidor")
check("área con matriz: 5 Por Qué se rechaza",
      _rechaza(cur, R.ReclamoUpdate(metodo_rca="5_por_que"), {"area_id": 6}))
check("área sin matriz: 5 Por Qué se acepta",
      not _rechaza(cur, R.ReclamoUpdate(metodo_rca="5_por_que"), {"area_id": 4}))
check("sin área rige la matriz general: 5 Por Qué se rechaza",
      _rechaza(cur, R.ReclamoUpdate(metodo_rca="5_por_que"), {"area_id": None}))
check("Ishikawa se acepta siempre",
      not _rechaza(cur, R.ReclamoUpdate(metodo_rca="ishikawa"), {"area_id": 6}))
check("si el PATCH cambia el área, manda la nueva",
      _rechaza(cur, R.ReclamoUpdate(metodo_rca="5_por_que", area_id=6), {"area_id": 4}))
check("la regla corre en el PATCH", "_exigir_ishikawa_si_hay_matriz(cur, body, rec)" in _leer("armahub", "reclamos.py"))

print("\n2. Pantalla")
EDIT = _leer("armahub", "static", "js", "features", "reclamos", "detail-edit.js")
PERM = _leer("armahub", "static", "js", "features", "reclamos", "detail-permissions.js")
check("el método inicial sale sólo de la matriz, no del guardado",
      "return hayMatriz ? 'ishikawa' : '5_por_que';" in EDIT)
check("se muestra sólo el método del área", "_mostrarSoloMetodoDelArea(hayMatriz);" in EDIT)
check("el radio del otro método queda deshabilitado", "el.disabled = !puedeResponder || (esIsh === sinMatrizIsh);" in PERM)

print("\n" + ("TODO OK" if not fallos else f"{fallos} FALLAS"))
sys.exit(1 if fallos else 0)
