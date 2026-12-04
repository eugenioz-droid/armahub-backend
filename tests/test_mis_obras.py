# -*- coding: utf-8 -*-
"""MIS OBRAS EN LAS CALUGAS ARMASCANNER Y OBRAS (3-dic y 4-dic, SPECS §5; programa 7.8).

«Mis obras» es una sola pantalla (tabs/mis_obras.html, features/mis_obras/) con dos entradas: la caluga ArmaScanner
(el control de lo que se sube con ArmaScanner; usuario 4-dic: «no tienes que sacarlo») y la caluga Obras (la obra
de suministro, con el protocolo), que la ven los usuarios internos (cubicadores y USC); el cliente, todavía no.
Un solo código: el botón de cada caluga abre el mismo tab-obr_obras. La pantalla pide a ArmaHub exactamente lo
mismo de antes (las rutas /armascanner/... no cambian: las usa también la aplicación de escritorio).

Las lecturas de Mis obras dejan de pedir licencia (un USC no la tiene); lo que cambia algo la sigue pidiendo, y
la lista dice si el usuario puede hacerlo (`trabaja`) para mostrar o no los botones.

Sin base de datos. Correr con: python tests/test_mis_obras.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("DATABASE_URL", "postgresql://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET", "test-local-secret-que-no-vale-en-produccion")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from fastapi import HTTPException  # noqa: E402

from armahub import armascanner as ASC  # noqa: E402
from armahub.armascanner import acceso, obras as OB, planos as PL  # noqa: E402

fallos = 0


def check(nombre, cond, detalle=""):
    global fallos
    print(("  OK  " if cond else "  XX  ") + nombre + (("  -- " + str(detalle)[:300]) if not cond else ""))
    if not cond:
        fallos += 1


def lee(*partes):
    return open(os.path.join(ROOT, "armahub", *partes), encoding="utf-8").read().replace("\r\n", "\n")


JS_ASC = os.path.join(ROOT, "armahub", "static", "js", "features", "armascanner")
JS_OBR = os.path.join(ROOT, "armahub", "static", "js", "features", "mis_obras")
APP, REG, SH = lee("templates", "app.html"), lee("static", "js", "app", "registry.js"), lee("static", "js", "app", "shell.js")
ASC_HTML, OBR_HTML = lee("templates", "tabs", "armascanner.html"), lee("templates", "tabs", "mis_obras.html")
PIEZAS = ("obras.js", "obra.js", "planos.js", "asa.js", "visor.js")


def modulo(id_):
    return REG.split("id: '%s'," % id_)[1].split("});")[0]


print("TEST: la caluga ArmaScanner sigue teniendo Mis obras (la misma pantalla, sin copia)")
check("su botón Mis obras abre el tab compartido y es el primero de la caluga",
      """<button class="tab-btn mod-armascanner" onclick="switchTab('obr_obras')" style="display:none;">Mis obras</button>""" in APP
      and APP.index("mod-armascanner\" onclick=\"switchTab('obr_obras')") < APP.index("switchTab('asc_instalar')"))
check("abre en Mis obras", "defaultTab: 'obr_obras'" in modulo("armascanner"))
check("sin una segunda copia: ni tab-asc_obras ni cargador propio",
      'id="tab-asc_obras"' not in ASC_HTML and "asc_obras" not in SH and "asc_obras" not in APP)
check("sus piezas de la obra no están duplicadas en features/armascanner/",
      not any(os.path.exists(os.path.join(JS_ASC, f)) for f in PIEZAS)
      and not any("/features/armascanner/" + f in APP for f in PIEZAS))
check("ni la ventana de la obra en su plantilla", "ObraModal" not in ASC_HTML and "Agregar obra" not in ASC_HTML)
check("lo de la herramienta sigue: Instalar, Licencias, Uso, Desarrollo y Versiones",
      all("switchTab('asc_%s')" % t in APP and 'id="tab-asc_%s"' % t in ASC_HTML
          for t in ("instalar", "licencias", "uso", "desarrollo", "versiones")))

print("\nTEST: la caluga Obras la tiene")
OBRAS = modulo("obras")
check("registrada para los usuarios internos (cubicadores y USC), no para el cliente",
      "defaultTab: 'obr_obras'" in OBRAS and "'usc'" in OBRAS and "'miembro'" in OBRAS and "'cliente'" not in OBRAS
      and "licencia:" not in OBRAS)
check("pestaña Mis obras con su cargador",
      """<button class="tab-btn mod-obras" onclick="switchTab('obr_obras')" style="display:none;">Mis obras</button>""" in APP
      and "obr_obras: 'obrCargarObras'" in SH and "obr_obras: 'Mis obras'" in SH)
check("su plantilla está incluida y trae la lista y la ventana de la obra",
      "{% include 'tabs/mis_obras.html' %}" in APP and 'id="tab-obr_obras"' in OBR_HTML and 'id="obrObraModal"' in OBR_HTML
      and 'id="obrAgregarObra"' in OBR_HTML)
check("las piezas están en features/mis_obras/ y se cargan después de armascanner/comun.js (de ahí toman los formatos)",
      all(os.path.exists(os.path.join(JS_OBR, f)) for f in PIEZAS)
      and APP.index("features/armascanner/comun.js") < APP.index("features/mis_obras/comun.js")
      < APP.index("features/mis_obras/obras.js") < APP.index("features/mis_obras/index.js"))
TODO = "\n".join(open(os.path.join(JS_OBR, f), encoding="utf-8").read() for f in os.listdir(JS_OBR) if f.endswith(".js"))
check("no queda nada con el prefijo de ArmaScanner (ids, clases, funciones)",
      not re.search(r"\basc[A-Z_-]|\bAsc\.|global\.Asc\b(?!;)", TODO.replace("var base = global.Asc;", "")),
      re.findall(r".{20}\basc[A-Z_-].{20}", TODO)[:3])
ids_js = set(re.findall(r"getElementById\('(obr[A-Za-z]+)'\)", TODO)) | set(re.findall(r"A\.el\('(obr[A-Za-z]+)'\)", TODO))
fuera = sorted(i for i in ids_js if 'id="%s"' % i not in OBR_HTML and i not in ("obrVisorModal",))
check("cada contenedor que pide el JS está en la plantilla", not fuera, fuera)

print("\nTEST: pide a ArmaHub lo mismo de antes")
llamadas = set(re.findall(r"'(/armascanner/[a-z/\-]+)", TODO))
check("las mismas rutas /armascanner/... que usaba Mis obras", llamadas == {
    "/armascanner/obras-asa", "/armascanner/obras-linea", "/armascanner/obras-linea/agregar", "/armascanner/obras-linea/asa",
    "/armascanner/obras-linea/quitar", "/armascanner/planos-linea", "/armascanner/planos-linea/barras",
    "/armascanner/planos-linea/dwg", "/armascanner/planos-linea/eliminar", "/armascanner/planos-linea/grupo",
    "/armascanner/planos-linea/pdf", "/armascanner/planos-linea/pedido", "/armascanner/planos-linea/reemplazo/responder"},
    sorted(llamadas))
rutas = {r.path for r in ASC.router.routes}
check("y siguen en el servidor, con su ruta de siempre", llamadas <= rutas, sorted(llamadas - rutas))

print("\nTEST: quién lee y quién cambia")


class Paso(Exception):
    """La ruta pasó el permiso y fue a la base."""


def _sin_base():
    raise Paso()


OB.get_conn = PL.get_conn = _sin_base


def resultado(f, *a, **k):
    try:
        f(*a, **k)
    except Paso:
        return "pasa"
    except HTTPException as e:
        return e.status_code
    return "pasa"


CLI, USC = {"email": "c@x.cl", "role": "cliente"}, {"email": "u@x.cl", "role": "usc"}
lecturas = [(OB.obras_linea, ()), (OB.asa_de_obra, ("O1",)), (PL.planos_linea, ("O1",)), (PL.barras_del_plano, ("O1", "P1")),
            (PL.pdf_del_plano, ("O1", "P1")), (PL.dwg_del_plano, ("O1", "P1"))]
check("el cliente no lee Mis obras (403)", all(resultado(f, *a, user=CLI) == 403 for f, a in lecturas),
      [resultado(f, *a, user=CLI) for f, a in lecturas])
check("un usuario interno sin licencia (USC) sí las lee", all(resultado(f, *a, user=USC) == "pasa" for f, a in lecturas),
      [resultado(f, *a, user=USC) for f, a in lecturas])
FUENTE_OB = open(OB.__file__, encoding="utf-8").read()
check("agregar obra y el pedido siguen pidiendo licencia o administrador",
      "_con_licencia_o_admin(cur, user)" in FUENTE_OB.split('@router.post("/armascanner/obras-linea/agregar")')[1].split("@router")[0]
      and "_con_licencia_o_admin(cur, user)" in open(os.path.join(os.path.dirname(OB.__file__), "pedido.py"),
                                                       encoding="utf-8").read().split('"/armascanner/planos-linea/pedido"')[1])
acceso.licencias_vigentes = lambda cur, email: ["armascanner"] if email == "lic@x.cl" else []
check("la lista dice si puede cambiar algo: licencia vigente o administrador",
      acceso._trabaja(None, {"email": "lic@x.cl", "role": "usc"}) and acceso._trabaja(None, {"email": "a@x.cl", "role": "admin"})
      and not acceso._trabaja(None, USC))
check("obras-linea lo devuelve (`trabaja`) y la pantalla esconde «Agregar obra» y los pedidos sin él",
      '"trabaja": trabaja' in FUENTE_OB and "est.trabaja ? '' : 'none'" in TODO and "if (!est.trabaja) return '';" in TODO)

print("\nFALLOS: %d" % fallos if fallos else "\nTODO OK")
sys.exit(1 if fallos else 0)
