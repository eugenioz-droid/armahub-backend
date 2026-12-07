# -*- coding: utf-8 -*-
"""CALUGA OBRAS Y MIS OBRAS DE ARMASCANNER (3-dic y 4-dic, SPECS §5; programa 7.8).

Dos cosas distintas (usuario 4-dic):
  - Mis obras sigue en la caluga ArmaScanner, igual que antes del 3-dic: es el control de lo que se sube con la
    herramienta. «NO TIENES QUE SACARLO». Tampoco lleva el protocolo: «NO DEBE IR en ArmaScanner».
  - La caluga Obras: un buscador donde se AGREGA la obra desde aSa y recién ahí se ve su estado global (lo cubicado
    con ArmaScanner, A Detailer, Despieces y Despieces 3D; Solo aSa; Total en aSa y, al lado, Barras: el gemelo
    «- BARRAS»). Sólo las obras agregadas. En su ficha se habilitan cosas: hoy el protocolo.

Sin base de datos (la lógica es pura; las rutas se prueban hasta el permiso). Las consultas se midieron contra la
base real en modo lectura el 4-dic (San Pablo: 596,7 t en aSa, 86,0 t por ArmaHub en sus tres obras, 20,5 t de
Barras aparte). Correr con: python tests/test_obras_registro.py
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

from fastapi import HTTPException, Response  # noqa: E402

from armahub import obras_registro as OR, obras_registro_api as API  # noqa: E402

fallos = 0


def check(nombre, cond, detalle=""):
    global fallos
    print(("  OK  " if cond else "  XX  ") + nombre + (("  -- " + str(detalle)[:300]) if not cond else ""))
    if not cond:
        fallos += 1


def lee(*partes):
    return open(os.path.join(ROOT, "armahub", *partes), encoding="utf-8").read().replace("\r\n", "\n")


APP, REG, SH = lee("templates", "app.html"), lee("static", "js", "app", "registry.js"), lee("static", "js", "app", "shell.js")
ASC_HTML, OBR_HTML = lee("templates", "tabs", "armascanner.html"), lee("templates", "tabs", "obras_registro.html")
JS_ASC = os.path.join(ROOT, "armahub", "static", "js", "features", "armascanner")
JS_OBR = os.path.join(ROOT, "armahub", "static", "js", "features", "obras_registro")
TODO_ASC = "\n".join(open(os.path.join(JS_ASC, f), encoding="utf-8").read() for f in os.listdir(JS_ASC) if f.endswith(".js"))
TODO_OBR = "\n".join(open(os.path.join(JS_OBR, f), encoding="utf-8").read() for f in os.listdir(JS_OBR) if f.endswith(".js"))


def modulo(id_):
    return REG.split("id: '%s'," % id_)[1].split("});")[0]


print("TEST: Mis obras sigue en la caluga ArmaScanner, como antes del 3-dic")
check("su pestaña, la primera, con su cargador; la caluga abre en ella",
      """<button class="tab-btn mod-armascanner" onclick="switchTab('asc_obras')" style="display:none;">Mis obras</button>""" in APP
      and APP.index("switchTab('asc_obras')") < APP.index("switchTab('asc_instalar')")
      and "defaultTab: 'asc_obras'" in modulo("armascanner") and "asc_obras: 'ascCargarObras'" in SH
      and "global.ascCargarObras = A.cargarObras;" in TODO_ASC)
check("su lista y la ventana de la obra están en su plantilla",
      'id="tab-asc_obras"' in ASC_HTML and 'id="ascObraModal"' in ASC_HTML and 'id="ascAgregarObra"' in ASC_HTML)
PIEZAS = ("obras.js", "obra.js", "planos.js", "asa.js", "visor.js")
check("sus piezas en features/armascanner/, cargadas por app.html",
      all(os.path.exists(os.path.join(JS_ASC, f)) and "/features/armascanner/" + f in APP for f in PIEZAS))
check("sin protocolo: ni pestaña en la ventana de la obra ni lecturas del protocolo",
      'data-sec="protocolo"' not in ASC_HTML and "/protocolo/" not in TODO_ASC)
check("nada quedó en features/mis_obras/ ni en tabs/mis_obras.html (la mudanza del 3-dic se deshizo)",
      not os.path.exists(os.path.join(ROOT, "armahub", "static", "js", "features", "mis_obras"))
      and not os.path.exists(os.path.join(ROOT, "armahub", "templates", "tabs", "mis_obras.html")) and "mis_obras" not in APP)

print("\nTEST: la caluga Obras es otra cosa")
OBRAS = modulo("obras")
check("registrada para los usuarios internos, no para el cliente; abre en Obras",
      "defaultTab: 'obr_obras'" in OBRAS and "'usc'" in OBRAS and "'miembro'" in OBRAS and "'cliente'" not in OBRAS
      and "licencia:" not in OBRAS)
check("pestañas Obras y Protocolos (7-dic; antes Plantilla); ninguna «Mis obras»",
      """<button class="tab-btn mod-obras" onclick="switchTab('obr_obras')" style="display:none;">Obras</button>""" in APP
      and "switchTab('obr_protocolos')" in APP and "obr_obras: 'Obras'" in SH and "obr_plantilla" not in APP
      and not re.search(r'mod-obras"[^>]*>Mis obras<', APP))
check("su plantilla está incluida, con la lista, Agregar obra y la ventana con Estado de obra; el protocolo, en su pestaña",
      "{% include 'tabs/obras_registro.html' %}" in APP and 'id="tab-obr_obras"' in OBR_HTML
      and 'id="obrAgregarObra"' in OBR_HTML and 'id="obrObraModal"' in OBR_HTML
      and 'data-sec="estado">Estado de obra</button>' in OBR_HTML and 'data-sec="protocolo"' not in OBR_HTML
      and 'id="tab-obr_protocolos"' in OBR_HTML and 'id="obrProtocolo"' in OBR_HTML and "Resumen" not in OBR_HTML)
CABEZA = OBR_HTML.split('id="obrObrasTabla"')[1].split("</thead>")[0]
GRUPOS, COLUMNAS = CABEZA.split("</tr>")[0], CABEZA.split("</tr>")[1]
check("la lista en bloques, en ese orden: Obra · Cubicación · aSa · Protocolo · Producción (usuario 4-dic: la "
      "producción «a continuación de protocolo»)",
      re.search(r">Obra</th>.*colspan=\"5\"[^>]*>Cubicación \(t\)</th>.*colspan=\"2\"[^>]*>aSa \(t\)</th>"
                r".*>Protocolo</th>.*>Producción en aSa \(t\)</th>", GRUPOS, re.S) is not None, GRUPOS)
check("las columnas del estado global, en ese orden, y Barras al lado del total",
      re.search(r"ArmaScanner</th>.*A Detailer</th>.*Despieces</th>.*Despieces 3D</th>.*Solo aSa</th>.*Total en aSa</th>"
                r".*Barras</th>", COLUMNAS, re.S) is not None, COLUMNAS)
check("producción: los estados de aSa tal cual (usuario 4-dic), sin cancelados",
      re.search(r">Open</th>.*>Processed</th>.*>Shipped</th>.*>Incomplete</th>", COLUMNAS, re.S) is not None
      and "Cancelled" not in COLUMNAS, COLUMNAS)
check("una línea vertical al empezar cada bloque, en la cabeza y en la fila",
      COLUMNAS.count("obr-sep") == 3 and "'<td class=\"num obr-sep\">' + celda(f.armascanner)" in TODO_OBR
      and "'<td class=\"num obr-total obr-sep\">'" in TODO_OBR and "'<td class=\"obr-sep\">' + celdaProtocolo" in TODO_OBR
      and "'<td class=\"num obr-sep\">' + celda(e.Open)" in TODO_OBR)
check("Incomplete sólo si alguna obra agregada lo tiene", "obr-con-inc" in OBR_HTML
      and "A.el('obrColProduccion').colSpan = hay ? 4 : 3;" in TODO_OBR)
check("la ficha: Obra, Cubicación, Producción en aSa (con próxima entrega y último despacho) y Gestión (el protocolo)",
      re.search(r"<h3>Obra</h3>.*<h3>Cubicación</h3>.*<h3>Producción en aSa</h3>.*id=\"obrFiProxima\".*"
                r"id=\"obrFiUltimo\".*<h3>Gestión</h3>.*id=\"obrFiVerProtocolo\"", OBR_HTML, re.S) is not None)
check("la ficha también con los estados de aSa tal cual (no traducidos)", "'Despachado'" not in TODO_OBR
      and "'En proceso'" not in TODO_OBR and "'\">' + k + '</span></td>'" in TODO_OBR)
check("no lee nada de Mis obras de ArmaScanner: sólo /obras/registro y /protocolo",
      "/armascanner/" not in TODO_OBR and "'/obras/registro'" in TODO_OBR and "'/obras/registro/agregar'" in TODO_OBR)
ids_js = set(re.findall(r"(?:A\.el|el|poner)\('(obr[A-Za-z]+)'", TODO_OBR))
generados = set(re.findall(r'id="(obr[A-Za-z]+)"', TODO_OBR))   # los que pinta el propio JS (protocolo, plantilla)
fuera = sorted(i for i in ids_js - generados if 'id="%s"' % i not in OBR_HTML)
check("cada contenedor que pide el JS está en la plantilla", not fuera, fuera)
check("scripts en orden: armascanner/comun.js (formatos) → comun → lista → ficha → figura → protocolo → plantilla → "
      "protocolos → index",
      APP.index("features/armascanner/comun.js") < APP.index("features/obras_registro/comun.js")
      < APP.index("features/obras_registro/lista.js") < APP.index("features/obras_registro/ficha.js")
      < APP.index("features/obras_registro/figura.js") < APP.index("features/obras_registro/protocolo.js")
      < APP.index("features/obras_registro/plantilla.js") < APP.index("features/obras_registro/protocolos.js")
      < APP.index("features/obras_registro/index.js"))

print("\nTEST: Estado de obra (7-dic): el Edificio de obra, la misma pieza que Deep Audit (componente común)")
FICHA_JS = open(os.path.join(JS_OBR, "ficha.js"), encoding="utf-8").read()
EDIFICIO_JS = lee("static", "js", "shared", "edificio_obra.js")
EDIFICIO_CSS = lee("static", "css", "edificio_obra.css")
DA_JS = lee("static", "js", "features", "auditorias", "deep_audit.js")
check("una sola pieza: Deep Audit y el Estado de obra pintan con shared/edificio_obra.js, cargado antes de deep_audit.js",
      "global.EdificioObra = {" in EDIFICIO_JS and "var E = global.EdificioObra;" in DA_JS and "E.mapa(e, opciones(hs, cubs))" in DA_JS
      and "E.mapa(e, color.op)" in FICHA_JS and "E.listaFuera(e.fuera, {})" in FICHA_JS
      and APP.index("shared/edificio_obra.js") < APP.index("features/auditorias/deep_audit.js")
      and "auditorias/edificio.js" not in APP and "global.Edificio " not in EDIFICIO_JS)
check("sus estilos .edo-* en una hoja común (static/css/edificio_obra.css), cargada en app.html; ya no en la pestaña de Deep Audit",
      "/static/css/edificio_obra.css" in APP and ".edo-ed td{" in EDIFICIO_CSS and ".edo-ficha{" in EDIFICIO_CSS
      and "dpa-" not in EDIFICIO_JS and "dpa-" not in EDIFICIO_CSS.split("*/", 1)[1]
      and re.search(r"dpa-(ed|ficha|est|tip|piso|terreno|punto|ley|fuera|mas|tot|quieta|arrastra|suelta)\b",
                    lee("templates", "tabs", "auditorias.html") + DA_JS) is None)
check("el edificio no se copió: ni la grilla ni la lista ni el detalle viven fuera de edificio_obra.js",
      all(f not in TODO_OBR + DA_JS for f in ("function filaEdificio(p, e, op)", "function listaFuera(fuera, op)",
                                              "edo-terreno", "function despachoTip", "function ordenPiso")))
check("sin hallazgos, sin «Reubicar» y sin ventana del CC: el edificio va sin opciones (sólo el color, si es por cubicador)",
      re.search(r"E\.(mapa|listaFuera)\([^)]*\{\s*[a-z]", FICHA_JS) is None and "EdificioObra.tarjeta(c, {})" in FICHA_JS
      and "/deep-audit/" not in TODO_OBR and not re.search(r"\b(abre|mover|marca|apagada|detalle)\s*:", FICHA_JS))
check("el edificio se lee de aSa en vivo al abrir la ventana, a la vez que los resúmenes; si aSa falla, «Reintentar»",
      "cargarEdificio(asa);\n    var d = await global.apiGet('/obras/registro/' + encodeURIComponent(asa));" in FICHA_JS
      and "'/edificio'" in FICHA_JS and 'id="obrEdificioReintentar"' in OBR_HTML and ">Reintentar</button>" in OBR_HTML)

from datetime import date, datetime  # noqa: E402
from armahub import deep_audit as D  # noqa: E402
from armahub import edificio_obra as EO  # noqa: E402


class Cur:
    """Un cursor de mentira: guarda lo que se ejecuta y devuelve las filas que se le dejan."""
    def __init__(self, filas=()):
        self.filas, self.hechos = list(filas), []

    def execute(self, sql, params=()):
        self.hechos.append((" ".join(sql.split()), params))

    def fetchall(self):
        return self.filas


crudos = [{"cc": "SU6F", "descr": "ELEV Z2 P2", "estado": "Processed", "kg": 8034.0, "fecha": "2026-10-16",
           "cubicador": "nlopez", "job": "2013218", "obra": "PL - EDIFICIO OPERA", "planta": "Scheduled",
           "fab": "2026-12-01", "envio_plan": "2026-12-09"},
          {"cc": "SU1S", "descr": "ELEV Z1 P1", "estado": "Shipped", "kg": 100.0, "fecha": "2026-10-01", "job": "2013218",
           "obra": "PL - EDIFICIO OPERA", "envio": "2026-12-01", "remitos": ["REM-1"]},
          {"cc": "SVAT", "descr": "BARRAS STOCK", "estado": "Shipped", "kg": 1513.0, "fecha": "2026-10-22", "job": "2013218B",
           "obra": "PL - EDIFICIO OPERA - BARRAS"}]
cur = Cur([("SU6F", "S1", "Z2", "eugenio.z@x.cl", "Eugenio", datetime(2026, 12, 7, 12, 0))])
viva = EO.edificio_vivo(cur, ["2013218", "2013218B"], ("PL - EDIFICIO OPERA", crudos, False), date(2026, 12, 7))
f = {c["cc"]: c for c in viva["foto"]}
check("el armado de una corrida, sin auditar: cada CC con su piso y ciclo, tipo y despacho reciente",
      (f["SU1S"]["piso"], f["SU1S"]["ciclo"], f["SU1S"]["reciente"], f["SVAT"]["tipo"]) == ("P1", "Z1", True, "aparte"), f)
check("lo reubicado a mano en Deep Audit (mig 192) también ubica el CC acá",
      (f["SU6F"]["piso"], f["SU6F"]["reubicado"]["piso"], f["SU6F"]["reubicado"]["nombre"]) == ("S1", "P2", "Eugenio")
      and f["SU1S"]["reubicado"] is None)
check("los campos de la foto de una corrida (más reubicado); sin reglas: la única consulta es lo reubicado",
      list(f["SU6F"]) == list(EO.CAMPOS_FOTO) + ["reubicado"] and len(cur.hechos) == 1
      and "FROM deep_audit_ubicacion" in cur.hechos[0][0] and cur.hechos[0][1] == (["2013218", "2013218B"],))
FUENTE_DA = open(D.__file__, encoding="utf-8").read()
FUENTE_EO = open(EO.__file__, encoding="utf-8").read()
check("lo común vive en edificio_obra.py y Deep Audit lo importa, sin copias; edificio_obra no depende de Deep Audit",
      "from .edificio_obra import (" in FUENTE_DA
      and not any(f in FUENTE_DA for f in ("def leer_ccs(", "def en_su_lugar(", "def foto_de(", "def edificio_vivo(",
                                           "def cubicadores_obra(", "def por_cubicador(", "CAMPOS_FOTO =", "def leer_nombre(",
                                           "def ubicar(", "def jobs_de(", "def _planta_asa("))
      and "deep_audit import" not in FUENTE_EO and "import deep_audit" not in FUENTE_EO
      and D.leer_ccs is EO.leer_ccs and D.en_su_lugar is EO.en_su_lugar and D.por_cubicador is EO.por_cubicador)
check("Deep Audit arma igual: auditar usa en_su_lugar, leer_asa usa leer_ccs y la corrida guarda foto_de",
      "ccs = en_su_lugar(cur, jobs, crudos, hoy)" in FUENTE_DA.split("def auditar(")[1]
      and "obra, ccs, _ = leer_ccs(jobs)" in FUENTE_DA.split("def leer_asa(")[1].split("def ")[0]
      and "foto = foto_de(ccs)" in FUENTE_DA.split("def guardar(")[1].split("def ")[0])
FUENTE_RUTAS = open(os.path.join(ROOT, "armahub", "obras_registro_api.py"), encoding="utf-8").read()
RUTA = FUENTE_RUTAS.split('"/obras/registro/{job}/edificio"')[1]
check("la ruta: sólo una obra agregada (404), con su «- BARRAS», y aSa entre dos conexiones a la base (502 si falla)",
      "OR.esta_agregada(cur, job)" in RUTA and "edificio_obra.jobs_de(cur, job)" in RUTA
      and RUTA.index("edificio_obra.leer_edificio(jobs)") > RUTA.index("jobs = edificio_obra.jobs_de(cur, job)")
      and "except AsaError" in RUTA and "status_code=502" in RUTA and "edificio_obra.edificio_vivo(cur, jobs, leido)" in RUTA
      and "deep_audit" not in FUENTE_RUTAS)

print("\nTEST: Estado de obra, segunda tanda (7-dic): rápido, sin tope de 500 filas y por cubicador")
check("la foto trae qué cubicó cada uno (sin DetailPerson: «—») y si la planta quedó cortada",
      viva["cortado"] is False and [(x["cubicador"], x["cc"], x["kg"], x["pct"]) for x in viva["cubicadores"]]
      == [("nlopez", 1, 8034.0, 83.3), ("—", 2, 1613.0, 16.7)], viva["cubicadores"])
check("«Por cubicador» reusa por_cubicador, el mismo de los indicadores de Deep Audit (no lo copia)",
      "por_cubicador(ccs, [])" in FUENTE_EO.split("def cubicadores_obra(")[1].split("def ")[0]
      and '"cubicadores": por_cubicador(ccs, hs)' in FUENTE_DA.split("def kpis(")[1].split("def ")[0])

import threading  # noqa: E402
import time as _time  # noqa: E402
from armahub import asa as ASA  # noqa: E402


class AsaFalsa:
    """aSa de mentira: cuenta las consultas, anota cuántas van a la vez y devuelve lo que se le deja."""
    def __init__(self, planta_por_pagina, filas_resumen, espera=0.05):
        self.planta, self.resumen, self.espera = planta_por_pagina, filas_resumen, espera
        self.llamadas, self.a_la_vez, self.max_a_la_vez, self.cerrojo = [], 0, 0, threading.Lock()
        self.esperas = []

    def _entra(self, que):
        with self.cerrojo:
            self.llamadas.append(que)
            self.a_la_vez += 1
            self.max_a_la_vez = max(self.max_a_la_vez, self.a_la_vez)
        _time.sleep(self.espera)
        with self.cerrojo:
            self.a_la_vez -= 1

    def consultar(self, endpoint, select=None, filtro=None, top=200, skip=0, orderby=None, timeout=None):
        self.esperas.append(("planta", timeout))
        self._entra((endpoint, filtro, top, skip))
        return self.planta(filtro, top, skip)

    def consultar_agregado(self, endpoint, dims, medida, alias="Total", filtro=None, carga=False, extra=None, timeout=None):
        self.esperas.append(("resumen", carga, timeout))
        self._entra((endpoint, filtro))
        return self.resumen(filtro)


def con_asa(falsa, f):
    viejas = ASA.consultar, ASA.consultar_agregado
    ASA.consultar, ASA.consultar_agregado = falsa.consultar, falsa.consultar_agregado
    try:
        return f()
    finally:
        ASA.consultar, ASA.consultar_agregado = viejas


def resumen_de(filtro):
    job = filtro.split("'")[1]
    return [{"ControlCode": "CC%s%d" % (job[-1], i), "Descr": "ELEV P%d C1" % i, "Status": "Processed", "OrderDate": "2026-11-01",
             "DetailPerson": "nlopez", "JobName": "OBRA " + job, "Kg": 10} for i in range(1, 4)]


def planta_de(filtro, top, skip):
    job = filtro.split("'")[1]
    return [{"CtrlCode": "CC%s%d" % (job[-1], i), "ProjShipDate": "2026-12-0%d" % i, "ShipID": None, "ProjFabDate": None,
             "SchedStatusDescr": "Scheduled"} for i in range(1, 4)] if not skip else []


falsa = AsaFalsa(planta_de, resumen_de)
leido = con_asa(falsa, lambda: EO.leer_ccs(["9", "9B"]))
check("las 4 consultas del edificio (resumen y planta de la obra y de su «- BARRAS») van a la vez",
      len(falsa.llamadas) == 4 and falsa.max_a_la_vez == 4, (falsa.llamadas, falsa.max_a_la_vez))
check("y el resultado se arma en el mismo orden de antes: la obra, después su «- BARRAS», con el despacho",
      leido[0] == "OBRA 9" and [c["cc"] for c in leido[1]] == ["CC91", "CC92", "CC93", "CCB1", "CCB2", "CCB3"]
      and leido[1][0]["envio_plan"] == "2026-12-01" and leido[2] is False, leido)
check("la primera página de la planta es la misma consulta de siempre (500 filas, sin $skip)",
      ("getScheduling", "JobID eq '9'", 500, 0) in falsa.llamadas)

paginas = AsaFalsa(lambda f, top, skip: [{"CtrlCode": "X%d" % (skip + i)} for i in range(min(top, 1203 - skip))], lambda f: [], 0)
filas, cortado = con_asa(paginas, lambda: EO._planta_asa("9"))
check("sin tope de 500: la planta se pide por páginas de 500 hasta que se acaba",
      len(filas) == 1203 and not cortado and [x[3] for x in paginas.llamadas] == [0, 500, 1000], paginas.llamadas)
siempre = AsaFalsa(lambda f, top, skip: [{"CtrlCode": "X"}] * top, lambda f: [], 0)
filas, cortado = con_asa(siempre, lambda: EO._planta_asa("9"))
check("si una obra pasa del máximo, se corta ahí y se avisa (cortado)",
      cortado and len(filas) == EO.MAX_FILAS_PLANTA and len(siempre.llamadas) == EO.MAX_FILAS_PLANTA // EO.PAGINA_ASA)
check("el aviso se ve en el Estado de obra", 'id="obrEdificioCortado"' in OBR_HTML and "d.cortado" in FICHA_JS)

leidas = []
def leer_falso(jobs):
    leidas.append(list(jobs))
    return ("OBRA", [], False)
EO._leidos.clear()
uno, g1 = EO.leer_edificio(["7", "7B"], leer_falso)
dos, g2 = EO.leer_edificio(["7", "7B"], leer_falso)
check("volver a abrir la obra no le pide de nuevo a aSa: lo leído se guarda unos minutos",
      leidas == [["7", "7B"]] and (g1, g2) == (False, True) and uno is dos and EO.SEGUNDOS_EDIFICIO <= 600)
EO._leidos[("7", "7B")] = (_time.monotonic() - EO.SEGUNDOS_EDIFICIO - 1, uno)
EO.leer_edificio(["7", "7B"], leer_falso)
check("pasados esos minutos se lee de nuevo", len(leidas) == 2)
def leer_que_falla(jobs):
    raise ASA.AsaError("aSa se atoró")
EO._leidos.clear()
try:
    EO.leer_edificio(["8"], leer_que_falla)
except ASA.AsaError:
    pass
check("un error de aSa no se guarda («Reintentar» vuelve a leer)", ("8",) not in EO._leidos)
check("cuánto tardó cada parte queda en la respuesta (Server-Timing) y en el log",
      'response.headers["Server-Timing"]' in RUTA and "log.info(" in RUTA)
check("«Color: Estado · Cubicador» arriba del edificio, Estado por omisión; la tabla «Por cubicador» antes de las listas",
      'data-color="estado">Estado</button>' in OBR_HTML and 'data-color="cubicador">Cubicador</button>' in OBR_HTML
      and "colorEdificio: 'estado'" in TODO_OBR and OBR_HTML.index('id="obrEdificio"') < OBR_HTML.index('id="obrEdificioCubicadores"')
      < OBR_HTML.index('id="obrEdificioFuera"') and "E.listaCubicadores(d.cubicadores || [], color.cubs)" in FICHA_JS)
check("el color por cubicador es el de Deep Audit: una sola función en la pieza común",
      "E.colorCubicador(foto)" in FICHA_JS and "E.colorCubicador(foto)" in DA_JS and "function colorCubicador" not in DA_JS
      and "SERIES" not in DA_JS and "function colorCubicador(foto)" in EDIFICIO_JS)

print("\nTEST: Estado de obra, cuarta tanda (7-dic): colores, nombres y tiempo máximo")
check("Deep Audit lee como siempre: sin tope, la consulta agregada con la espera de una carga (150 s)",
      ("resumen", True, None) in falsa.esperas and ("planta", None) in falsa.esperas)
lenta = AsaFalsa(planta_de, resumen_de, espera=1.5)
t0 = _time.monotonic()
try:
    con_asa(lenta, lambda: EO.leer_ccs(["9", "9B"], 0.3))
    corto = None
except ASA.AsaError as e:
    corto = str(e)
check("con tope, la lectura se corta a tiempo (no espera lo que tarda aSa)",
      corto == EO.SIN_RESPUESTA and _time.monotonic() - t0 < 1.2, (corto, _time.monotonic() - t0))
check("...y cada consulta espera a lo más lo que queda (la agregada ya no 150 s; la planta, no más que la de siempre)",
      all(e[2] is not None and e[2] <= 0.3 for e in lenta.esperas if e[0] == "resumen")
      and all(e[1] is not None and e[1] <= 0.3 for e in lenta.esperas if e[0] == "planta"), lenta.esperas)
check("el Estado de obra lee con el tope del servidor (90 s); la pantalla deja de esperar antes, a los 60 s",
      EO.LIMITE_EDIFICIO == 90 and "return leer_ccs(jobs, LIMITE_EDIFICIO)" in FUENTE_EO
      and "leido = (leer or _leer_con_tope)(jobs)" in FUENTE_EO and "var ESPERA_EDIFICIO_MS = 60000;" in FICHA_JS
      and EO.LIMITE_EDIFICIO * 1000 > 60000)
check("a los 60 s: «aSa no responde.» con «Reintentar»; si lo leído llega después, se pinta igual",
      "sin_respuesta: 'aSa no responde.'" in FICHA_JS and "est.edificioLeido = 'sin_respuesta';" in FICHA_JS
      and "est.edificioLeido === 'error' || est.edificioLeido === 'sin_respuesta'" in FICHA_JS
      and "if (!d && est.edificioLeido === 'sin_respuesta') return;" in FICHA_JS)
lecturas_lentas = []
def leer_lento(jobs):
    lecturas_lentas.append(list(jobs))
    _time.sleep(0.3)
    return ("OBRA", [], False)
EO._leidos.clear()
dos_a_la_vez = []
hilos = [threading.Thread(target=lambda: dos_a_la_vez.append(EO.leer_edificio(["5", "5B"], leer_lento))) for _ in range(2)]
for h in hilos:
    h.start()
for h in hilos:
    h.join()
check("«Reintentar» mientras el servidor sigue leyendo esa obra: espera esa lectura, no le pide todo de nuevo a aSa",
      lecturas_lentas == [["5", "5B"]] and len(dos_a_la_vez) == 2 and dos_a_la_vez[0][0] is dos_a_la_vez[1][0]
      and sorted(g for _, g in dos_a_la_vez) == [False, True] and not EO._en_curso, (lecturas_lentas, dos_a_la_vez))
EO._leidos.clear()
check("el nombre de cada cubicador, el de toda ArmaHub (cargarNomCub: jrodriguez → J Rodriguez), en las dos pantallas",
      "global.cargarNomCub().then(" in FICHA_JS and "global.cargarNomCub().then(" in DA_JS
      and "fuerte: true" in FICHA_JS and "fuerte: DPA.color === 'cubicador'" in DA_JS)

print("\nTEST: de qué herramienta salió cada barra")
check("ArmaScanner: csv subido por ArmaScanner", OR.fuente_de("csv", "ArmaScanner") == "armascanner")
check("A Detailer: csv del resto (y el origen vacío de las barras viejas)",
      OR.fuente_de("csv", None) == "armadetailer" and OR.fuente_de(None, None) == "armadetailer")
check("Despieces: manual", OR.fuente_de("manual", None) == "despieces")
check("Despieces 3D: enfierrador (lo que graba el editor 3D) y template",
      OR.fuente_de("enfierrador", None) == "despieces_3d" and OR.fuente_de("template", None) == "despieces_3d")
check("un origen desconocido no se pierde: va a Otros y suma al total", OR.fuente_de("pedido", None) == "otros")
kg = OR.kg_por_fuente([("csv", "ArmaScanner", 8213.3), ("csv", None, 46930.4), ("manual", None, 30816.6),
                       ("csv", None, 0), ("pedido", None, 10)])
check("kg por fuente: todas las fuentes, sumadas", kg == {"armascanner": 8213.3, "armadetailer": 46930.4,
                                                          "despieces": 30816.6, "despieces_3d": 0.0, "otros": 10.0}, kg)

print("\nTEST: el estado global (usuario 4-dic)")
r = OR.resumen(OR.kg_por_fuente([("csv", "ArmaScanner", 8213.3), ("csv", None, 46930.4), ("manual", None, 30816.6)]),
               596666.5, 20529.8)
check("San Pablo: Solo aSa = Total en aSa − lo de ArmaHub", r["armahub"] == 85960.3 and r["solo_asa"] == 510706.2, r)
check("Barras va al lado: no entra al total ni a Solo aSa", r["asa"] == 596666.5 and r["barras"] == 20529.8)
check("qué parte de aSa pasó por ArmaHub", r["pct_armahub"] == 14.4 and r["por_pasar"] == 0)
r = OR.resumen(OR.kg_por_fuente([("manual", None, 1200)]), 1000, 0)
check("ArmaHub con más que aSa: Solo aSa 0 y la diferencia «por pasar a aSa»; el % no pasa de 100",
      r["solo_asa"] == 0 and r["por_pasar"] == 200 and r["pct_armahub"] == 100, r)
r = OR.resumen(OR.kg_por_fuente([]), 0, 0)
check("sin nada en aSa: el % queda vacío (no 0)", r["pct_armahub"] is None and r["solo_asa"] == 0)
check("el gemelo «- BARRAS» es el mismo código con B", OR.gemelo_barras("2013218") == "2013218B"
      and OR.es_gemelo_barras("2013218B") and not OR.es_gemelo_barras("2013218"))

print("\nTEST: las consultas")
FUENTE = open(OR.__file__, encoding="utf-8").read()
check("aSa sin cancelados (los estados que cuentan, sin Cancelled)",
      "Cancelled" not in OR.ESTADOS_ASA and set(OR.ESTADOS_ASA) == {"Open", "Processed", "Shipped", "Incomplete"}
      and "estado = ANY(%s)" in FUENTE)
check("aSa sin los pedidos eliminados: lee la vista asa_pedidos, no la tabla con todos",
      "FROM asa_pedidos" in FUENTE and "asa_pedidos_todos" not in FUENTE)
check("ArmaHub sin borradores", FUENTE.count("b.estado IS DISTINCT FROM 'borrador'") == 2)
check("producción en la lista: los kg por estado del trabajo, sin el gemelo «- BARRAS»",
      'o["asa_estados"] = {e: round(kg, 1) for e, (kg, _) in (asa.get(o["asa"]) or {}).items()}' in FUENTE)
check("próxima entrega: la fecha prometida más cercana, desde hoy, de lo no despachado; último despacho: lo despachado",
      "MIN(promised_date) FILTER (WHERE estado <> 'Shipped' AND promised_date >= CURRENT_DATE)" in FUENTE
      and "MAX(proj_ship_date) FILTER (WHERE estado = 'Shipped')" in FUENTE)
check("ArmaHub suma todas las obras de ArmaHub del trabajo de aSa (San Pablo son tres)",
      "JOIN proyectos p ON p.asa_job_id = r.asa_job_id" in FUENTE)
check("Agregar obra no ofrece los gemelos «- BARRAS» ni las obras marcadas no válidas",
      "NOT a.excluida AND a.asa_job_id !~ 'B$'" in FUENTE)
check("quitar de Obras no borra nada más", "DELETE FROM obras_registro WHERE asa_job_id" in FUENTE
      and FUENTE.count("DELETE") == 1)
check("la lógica no sabe de HTTP (PROTOCOLO_GENERAL_REP §10)", "fastapi" not in FUENTE)
MIG = lee("migrations", "191_obras_registro.sql")
check("migración 191: la obra es el trabajo de aSa; sin llave foránea (no traba Eliminar obra de Cubicaciones)",
      "asa_job_id    TEXT PRIMARY KEY" in MIG and "REFERENCES" not in MIG)

print("\nTEST: quién")


class Paso(Exception):
    """La ruta pasó el permiso y fue a la base."""


def _sin_base():
    raise Paso()


API.get_conn = _sin_base


def resultado(f, *a, **k):
    try:
        f(*a, **k)
    except Paso:
        return "pasa"
    except HTTPException as e:
        return e.status_code
    return "pasa"


CLI, USC = {"email": "c@x.cl", "role": "cliente"}, {"email": "u@x.cl", "role": "usc"}
lecturas = [(API.lista, ()), (API.obras_asa, ()), (API.ficha, ("2013218",)), (API.edificio, ("2013218", Response())),
            (API.agregar, (API.ObraAsa(asa="2013218"),))]
check("el cliente no entra (403)", all(resultado(f, *a, user=CLI) == 403 for f, a in lecturas),
      [resultado(f, *a, user=CLI) for f, a in lecturas])
check("cualquier usuario interno sí (un USC, sin licencia)", all(resultado(f, *a, user=USC) == "pasa" for f, a in lecturas),
      [resultado(f, *a, user=USC) for f, a in lecturas])
check("un gemelo «- BARRAS» no se agrega solo (400)", resultado(API.agregar, API.ObraAsa(asa="2013218B"), user=USC) == 400)
FUENTE_API = open(API.__file__, encoding="utf-8").read()
check("quitar de Obras: sólo administración",
      "admin=Depends(require_admin_or_admin_calidad)" in FUENTE_API.split('"/obras/registro/quitar"')[1].split("@router")[0])
check("agregar pasa por la única puerta (obra_asa.adoptar, la misma de programacion.adoptar_obra)",
      "obra_asa.adoptar(cur, job, email)" in FUENTE_API and "return obra_asa.adoptar(" in lee("programacion.py"))
MAIN = lee("main.py")
check("el router se monta por /api/v1 (por donde habla el front)",
      "        obras_registro_router," in MAIN.split("_api_routers = [")[1])
check("el cliente tampoco pasa el filtro global", "/obras" not in lee("auth.py").split("CLIENTE_PUEDE = (")[1].split(")\n")[0])

print("\nFALLOS: %d" % fallos if fallos else "\nTODO OK")
sys.exit(1 if fallos else 0)
