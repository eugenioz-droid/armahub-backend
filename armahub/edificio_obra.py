# -*- coding: utf-8 -*-
"""
EDIFICIO DE OBRA (componente común, 7-dic; SPECS §5 y §16.1) — el edificio en corte de una obra, del lado del
servidor. Nació en Deep Audit (26-nov) y desde el 7-dic es una pieza común con nombre propio [usuario: «renombra el
componente, ya que no es exclusivo de deep audit (o no lo será)»]. La pantalla: static/js/shared/edificio_obra.js.

QUÉ HACE:
  - Lee de aSa los CC de una obra y de su «- BARRAS» (jobs_de): estado, kilos, cubicador y despacho (leer_ccs). Las
    consultas van a la vez y la planta por páginas de 500, el tope de aSa; leer_edificio lo guarda unos minutos.
  - Ubica cada CC en su piso y ciclo: lo que dice su nombre (leer_nombre, el estándar «SECTOR PISO CICLO» que exporta
    ArmaHub) o lo reubicado a mano en Deep Audit (deep_audit_ubicacion, migración 192): ficha_cc, ubicar, en_su_lugar.
  - Arma la foto que pinta el edificio (foto_de, CAMPOS_FOTO) y qué cubicó cada uno (por_cubicador, cubicadores_obra).

QUIÉN LO USA: Deep Audit (deep_audit.py, que agrega las reglas y guarda las corridas) y el Estado de obra de Obras
(obras_registro_api.py, edificio_vivo). Una pantalla nueva arma su ruta con edificio_vivo y el permiso que le toque.

Sin rutas ni fastapi. aSa se lee sin una conexión a la base abierta (quien llama abre una antes y otra después).
"""
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as SinRespuesta
from datetime import date, datetime, timezone
from typing import Optional

log = logging.getLogger("armahub.edificio_obra")

SECTORES = ("ELEV", "LCIELO", "VCIELO", "FUND")
# Cómo se escriben los sectores fuera de norma (para decir cuál debió ser).
ABREVIADOS = {"LC": "LCIELO", "VC": "VCIELO", "ELEVACION": "ELEV", "ELEVACIONES": "ELEV",
              "FUNDACION": "FUND", "FUNDACIONES": "FUND", "LOSA": "LCIELO", "LOSAS": "LCIELO"}
REPROCESO = re.compile(r"^\s*(REP\b|REPOSICI|ADICIONAL)", re.I)
APARTE = re.compile(r"^\s*BARRAS STOCK", re.I)       # la obra «- BARRAS»: barra en punta
DIAS_RECIENTE = 21                                   # «despachado las últimas 3 semanas»


# ---------------------------------------------------------------------------
# Qué obras son una obra: la obra y su «- BARRAS»
# ---------------------------------------------------------------------------
def jobs_de(cur, job: str) -> list:
    """La obra y, si existe, su obra «- BARRAS» (job con B al final)."""
    cur.execute("SELECT asa_job_id FROM asa_obras WHERE asa_job_id = ANY(%s)", ([job, job + "B"],))
    hay = {r[0] for r in cur.fetchall()}
    return [j for j in (job, job + "B") if j in hay] or [job]


# ---------------------------------------------------------------------------
# El nombre del CC: sector, piso y ciclo (el estándar de ArmaHub; lo que falla lo reporta Deep Audit, N1)
# ---------------------------------------------------------------------------
RE_PISO = re.compile(r"^(P|S)(\d{1,2})$")
RE_CICLO = re.compile(r"^([A-Z])(\d{1,2})$")


def _token_piso(tokens: list, i: int) -> Optional[tuple]:
    """(piso, cuántos tokens usa) o None: «P2», «S1» o «PISO 1»."""
    t = tokens[i].upper().rstrip(".")
    m = RE_PISO.match(t)
    if m:
        return m.group(1) + str(int(m.group(2))), 1
    if t == "PISO" and i + 1 < len(tokens) and tokens[i + 1].isdigit():
        return "P" + str(int(tokens[i + 1])), 2
    return None


def _recorrer(tokens: list) -> dict:
    """Los tokens después del sector: pisos, ciclo (letra y número), su orden y lo que sobra."""
    r = {"pisos": [], "ciclo": None, "letra": None, "orden": [], "extras": []}
    i = 1
    while i < len(tokens):
        p = _token_piso(tokens, i)
        m = RE_CICLO.match(tokens[i].upper().rstrip("."))
        if p:
            r["pisos"].append(p[0])
            r["orden"].append("piso")
            i += p[1]
            continue
        if m and not r["ciclo"] and m.group(1) not in "PS":
            r["ciclo"], r["letra"] = m.group(1) + str(int(m.group(2))), m.group(1)
            r["orden"].append("ciclo")
        else:
            r["extras"].append(tokens[i])
        i += 1
    return r


def leer_nombre(descr: str) -> dict:
    """{sector, piso, ciclo, letra, problemas}. El sector es el primer token; piso y ciclo, donde
    estén. Lo que no es ninguno de los tres es un agregado."""
    tokens = str(descr or "").split()
    out = {"sector": None, "piso": None, "ciclo": None, "letra": None, "problemas": []}
    if not tokens:
        return out
    primero = tokens[0].upper().rstrip(".")
    out["sector"] = primero if primero in SECTORES else ABREVIADOS.get(primero)
    r = _recorrer(tokens)
    out["ciclo"], out["letra"] = r["ciclo"], r["letra"]
    # Con dos pisos («ELEV Z1 S1 P4») manda el de la torre, y se reporta.
    out["piso"] = next((x for x in r["pisos"] if x.startswith("P")), r["pisos"][0] if r["pisos"] else None)
    out["problemas"] = _problemas_nombre(descr, primero, out, r["orden"], r["extras"])
    if len(r["pisos"]) > 1:
        out["problemas"].append("dos pisos: %s" % " y ".join(r["pisos"]))
    return out


def _problemas_nombre(descr, primero, out, orden, extras) -> list:
    p = []
    if descr != descr.upper():
        p.append("minúsculas")
    if primero not in SECTORES:
        p.append("sector «%s»%s" % (primero, (" (debe ser %s)" % out["sector"]) if out["sector"] else " fuera de norma"))
    if not out["piso"] and out["sector"] != "FUND":
        p.append("sin piso")
    if not out["ciclo"]:
        p.append("sin ciclo")
    if orden[:2] == ["ciclo", "piso"]:
        p.append("el ciclo va antes que el piso")
    if extras:
        p.append("agregados: %s" % " ".join(extras))
    if descr.strip().endswith("."):
        p.append("termina en punto")
    return p


# ---------------------------------------------------------------------------
# Cada CC en su lugar: el del nombre o el puesto a mano (Deep Audit «Reubicar», §16.5)
# ---------------------------------------------------------------------------
def tipo_de(descr: str) -> str:
    if APARTE.match(descr or ""):
        return "aparte"
    return "reproceso" if REPROCESO.match(descr or "") else "normal"


def ficha_cc(c: dict, hoy: date) -> dict:
    """Un CC como lo usan las reglas y la pantalla."""
    n = leer_nombre(c["descr"])
    envio = c.get("envio")
    reciente = c["estado"] == "Shipped" and bool(envio) and (hoy - date.fromisoformat(envio[:10])).days <= DIAS_RECIENTE
    return dict(c, sector=n["sector"], piso=n["piso"], ciclo=n["ciclo"], letra=n["letra"], tipo=tipo_de(c["descr"]),
                problemas_nombre=n["problemas"], reciente=reciente)


FILA_FUND = "FUND"


def ubicaciones(cur, jobs: list) -> dict:
    """{cc: {piso, ciclo, por, nombre, el}}: lo reubicado a mano en esas obras."""
    from .material import nombre_de
    # El alias no puede ser «u»: nombre_de ya lo usa para la tabla de usuarios.
    cur.execute("""SELECT lugar.cc, lugar.piso, lugar.ciclo, lugar.puesto_por, %s, lugar.puesto_el
                     FROM deep_audit_ubicacion lugar WHERE lugar.job = ANY(%%s)""" % nombre_de("lugar.puesto_por"), (jobs,))
    return {r[0]: {"piso": r[1], "ciclo": r[2], "por": r[3], "nombre": r[4], "el": r[5].isoformat()}
            for r in cur.fetchall()}


def ubicar(c: dict, u: Optional[dict]) -> dict:
    """El CC en su lugar: el que dice su nombre o, si alguien lo reubicó, el puesto a mano. En
    `reubicado` queda lo que decía el nombre, quién lo movió y cuándo."""
    n = leer_nombre(c.get("descr"))
    c["sector"], c["piso"], c["ciclo"] = n["sector"], n["piso"], n["ciclo"]
    c.pop("reubicado", None)
    if not u:
        return c
    c["reubicado"] = {"sector": n["sector"], "piso": n["piso"], "ciclo": n["ciclo"], "por": u.get("por"),
                      "nombre": u.get("nombre"), "el": u.get("el")}
    c["ciclo"] = u["ciclo"]
    if u["piso"] == FILA_FUND:
        c["sector"], c["piso"] = "FUND", None
    else:
        c["piso"] = u["piso"]
        c["sector"] = None if n["sector"] == "FUND" else n["sector"]
    return c


# ---------------------------------------------------------------------------
# La foto que pinta el edificio y qué cubicó cada uno
# ---------------------------------------------------------------------------
# Lo que guarda la foto de una corrida de cada CC (y lo que pinta el edificio).
CAMPOS_FOTO = ("cc", "descr", "estado", "kg", "fecha", "envio", "envio_plan", "remitos", "fab", "planta", "cubicador",
               "sector", "piso", "ciclo", "tipo", "reciente", "job")


def en_su_lugar(cur, jobs: list, crudos: list, hoy: date) -> list:
    """Los CC leídos de aSa (leer_ccs) como los usan las reglas y el edificio: piso, ciclo y sector
    del nombre o lo puesto a mano, tipo y si salió en las últimas 3 semanas."""
    puestos = ubicaciones(cur, jobs)
    return [ubicar(ficha_cc(c, hoy), puestos.get(c["cc"])) for c in crudos]


def foto_de(ccs: list, campos: tuple = CAMPOS_FOTO) -> list:
    return [{k: c.get(k) for k in campos} for c in ccs]


def edificio_vivo(cur, jobs: list, leido: tuple, hoy: Optional[date] = None) -> dict:
    """EL EDIFICIO DE HOY, SIN AUDITAR (Obras › Estado de obra, SPECS §5): la misma foto de una
    corrida, de aSa en vivo y con lo reubicado a mano, sin reglas ni hallazgos."""
    hoy = hoy or datetime.now(timezone.utc).date()
    obra, crudos, cortado = leido
    ccs = en_su_lugar(cur, jobs, crudos, hoy)
    return {"obra": obra, "jobs": jobs, "foto": foto_de(ccs, CAMPOS_FOTO + ("reubicado",)),
            "cubicadores": cubicadores_obra(ccs), "cortado": cortado}


def cubicadores_obra(ccs: list) -> list:
    """Qué cubicó cada uno (por_cubicador, sin lo de hallazgos), el de más kilos primero, con su % de la obra
    (usuario, 7-dic: «reflejar de alguna forma qué cubicador cubicó qué cosa»). Sin DetailPerson: «—»."""
    total = sum(c["kg"] for c in ccs) or 1
    return sorted(({"cubicador": n, "cc": v["cc"], "kg": v["kg"], "pct": round(100 * v["kg"] / total, 1)}
                   for n, v in por_cubicador(ccs, []).items()), key=lambda f: (-f["kg"], f["cubicador"]))


def por_cubicador(ccs: list, hs: list) -> dict:
    """Qué cubicó cada uno y en cuántos de sus CC hubo nombre (N1) o marcas (N2) observadas."""
    cub = {}
    for c in ccs:
        k = cub.setdefault(c.get("cubicador") or "—", {"cc": 0, "kg": 0.0, "nombre": 0, "marcas": 0})
        k["cc"] += 1
        k["kg"] = round(k["kg"] + c["kg"], 1)
    quien = {c["cc"]: c.get("cubicador") or "—" for c in ccs}
    for h in hs:
        if h["regla"] in ("N1", "N2") and h["cc"] in quien:
            cub[quien[h["cc"]]]["nombre" if h["regla"] == "N1" else "marcas"] += 1
    return cub


# ---------------------------------------------------------------------------
# Lo que se lee de aSa
# ---------------------------------------------------------------------------
# aSa no entrega más de 500 filas por consulta (HTTP 400 con $top=2000, medido 7-dic): la planta se pide por páginas.
# 10 páginas por obra caben de sobra (HOSPITAL ILLAPEL, 397 pedidos: 416 filas); si una obra pasa, se avisa.
PAGINA_ASA = 500
MAX_FILAS_PLANTA = 5000

# EL TOPE DEL ESTADO DE OBRA (7-dic, cuarta tanda). La primera vez después de un despliegue el Estado de obra quedó más
# de 9 minutos en «Leyendo aSa…». La lectura no tenía tope: la consulta agregada espera hasta 150 s (la espera de una
# carga) y se reintenta una vez, unos 5 minutos; cada página de planta, 20 s y su reintento, unos 43 s y hasta 10
# páginas; y la pantalla esperaba sin límite. Con tope (leer_ccs(jobs, LIMITE_EDIFICIO), lo que usa el Estado de
# obra), cada consulta espera a lo más lo que queda, la planta no pide otra página pasado el tope y a los
# LIMITE_EDIFICIO s se corta (AsaError: la ruta responde 502). La pantalla deja de esperar a los 60 s; el servidor
# sigue hasta los 90 s y, si llega, lo guarda (leer_edificio), así «Reintentar» lo trae al tiro. Deep Audit lee sin
# tope, como siempre (leer_ccs(jobs)).
LIMITE_EDIFICIO = 90
SIN_RESPUESTA = "no hubo respuesta a tiempo"   # la ruta: «aSa no respondió: no hubo respuesta a tiempo»


def _espera(fin: Optional[float], normal: Optional[float] = None) -> Optional[float]:
    """La espera de una consulta: sin tope (fin None), la de siempre; con tope, lo que queda y no más que `normal`."""
    if fin is None:
        return None
    from . import asa
    queda = fin - time.monotonic()
    if queda <= 0:
        raise asa.AsaError(SIN_RESPUESTA)
    return min(queda, normal) if normal else queda


def _resumen_asa(job: str, fin: Optional[float] = None) -> list:
    """Los CC de una obra en aSa, agrupados por aSa (una consulta): estado, kilos, fecha, cubicador."""
    from . import asa
    return asa.consultar_agregado("getOrderSummary", ["ControlCode", "Descr", "Status", "OrderDate", "DetailPerson",
                                                      "JobName"], "TotalKgs", alias="Kg",
                                  filtro="JobID eq '%s'" % job.replace("'", "''"), carga=True, timeout=_espera(fin))


def _planta_asa(job: str, fin: Optional[float] = None) -> tuple:
    """(filas, cortado): la planta de una obra (getScheduling), de a una página hasta MAX_FILAS_PLANTA."""
    from . import asa
    filas = []
    while len(filas) < MAX_FILAS_PLANTA:
        pagina = asa.consultar("getScheduling", select=["CtrlCode", "ProjShipDate", "ShipID", "ProjFabDate",
                                                        "SchedStatusDescr"],
                               filtro="JobID eq '%s'" % job.replace("'", "''"), top=PAGINA_ASA, skip=len(filas),
                               timeout=_espera(fin, asa._timeout()))
        filas += pagina
        if len(pagina) < PAGINA_ASA:
            return filas, False
    log.warning("Edificio de obra: la planta de %s pasa de %d filas; el despacho queda incompleto.", job, MAX_FILAS_PLANTA)
    return filas, True


def _resultado(f, fin: Optional[float]):
    """Lo de una consulta en vuelo: sin tope se espera lo que tarde; con tope, hasta `fin`."""
    if fin is None:
        return f.result()
    from . import asa
    try:
        return f.result(timeout=max(0.0, fin - time.monotonic()))
    except SinRespuesta:
        raise asa.AsaError(SIN_RESPUESTA)


def leer_ccs(jobs: list, limite: Optional[float] = None) -> tuple:
    """(obra, [CC], cortado) en vivo desde aSa: estado, kilos y despacho de hoy, sin los anulados ni las barras.
    `cortado`: la planta de alguna obra pasó de MAX_FILAS_PLANTA. Lo usan la auditoría (leer_asa, sin tope) y el
    Estado de obra de Obras (SPECS §5, con `limite` segundos: LIMITE_EDIFICIO), que no audita. Las consultas van a la
    vez (7-dic: en fila sumaban sus tiempos); el resultado se arma en el mismo orden de antes."""
    fin = time.monotonic() + limite if limite else None
    hilos = ThreadPoolExecutor(max_workers=2 * len(jobs))
    try:
        resumenes = [hilos.submit(_resumen_asa, job, fin) for job in jobs]
        plantas = [hilos.submit(_planta_asa, job, fin) for job in jobs]
        resumenes = [_resultado(f, fin) for f in resumenes]
        plantas = [_resultado(f, fin) for f in plantas]
    finally:
        # Sin tope se espera a todas, como siempre. Con tope no: lo que siga en vuelo termina solo, con su espera.
        hilos.shutdown(wait=fin is None, cancel_futures=fin is not None)
    return _armar_ccs(jobs, resumenes, plantas)


def _armar_ccs(jobs: list, resumenes: list, plantas: list) -> tuple:
    ccs = {}
    for job, filas in zip(jobs, resumenes):
        for x in filas:
            if x["Status"] == "Cancelled":
                continue
            c = ccs.setdefault(x["ControlCode"], {"cc": x["ControlCode"], "descr": x["Descr"] or "", "estado": x["Status"],
                                                  "kg": 0.0, "fecha": x["OrderDate"], "cubicador": x["DetailPerson"],
                                                  "job": job, "obra": x["JobName"]})
            c["kg"] = round(c["kg"] + float(x["Kg"] or 0), 1)
    for filas, _ in plantas:
        _con_despacho(ccs, filas)
    obra = next((c["obra"] for c in ccs.values() if c["job"] == jobs[0]), jobs[0])
    return obra, list(ccs.values()), any(cortado for _, cortado in plantas)


def _fecha10(v) -> Optional[str]:
    return (v or "")[:10] or None


def _despacho_de(c: dict, x: dict):
    """Una fila de planta sobre su CC: con remito suma el despacho; sin remito, lo programado."""
    c["planta"] = x.get("SchedStatusDescr")
    c["fab"] = c.get("fab") or _fecha10(x.get("ProjFabDate"))
    if x.get("ShipID"):
        c.setdefault("remitos", []).append(x["ShipID"])
        c["envio"] = max(c.get("envio") or "", _fecha10(x.get("ProjShipDate")) or "") or None
    elif not c.get("envio"):
        c["envio_plan"] = _fecha10(x.get("ProjShipDate"))


def _con_despacho(ccs: dict, filas: list):
    """EL DESPACHO, DE aSa EN VIVO (usuario, 26-nov: «corroborar con lo que está en aSa y no usar
    una foto de ArmaHub»): la fecha de despacho de cada CC con remito, sus remitos y lo que planta
    tiene programado."""
    for x in filas:
        c = ccs.get(x.get("CtrlCode"))
        if c:
            _despacho_de(c, x)


# LO LEÍDO, GUARDADO UNOS MINUTOS POR OBRA (7-dic): volver a abrir la obra no le pide de nuevo a aSa. Son hasta
# 4 consultas por obra y aSa da 1.000 por hora a toda ArmaHub. Lo reubicado a mano se lee siempre de la base. Deep
# Audit no lo usa: una auditoría lee aSa en el momento.
SEGUNDOS_EDIFICIO = 300
_leidos = {}
_en_curso = {}        # {obras: threading.Event}: la lectura que va en vuelo
_leidos_cerrojo = threading.Lock()


def _leer_con_tope(jobs: list) -> tuple:
    return leer_ccs(jobs, LIMITE_EDIFICIO)


def _guardado(clave: tuple):
    """Lo leído de esas obras hace menos de SEGUNDOS_EDIFICIO, o None. Con el cerrojo tomado."""
    hace = _leidos.get(clave)
    return hace[1] if hace and time.monotonic() - hace[0] < SEGUNDOS_EDIFICIO else None


def _esperar_otra(clave: tuple, otra: threading.Event):
    """«Reintentar» mientras el servidor sigue leyendo esas obras: se espera esa lectura en vez de pedirle todo de
    nuevo a aSa. Si termina sin nada guardado (falló o pasó el tope), AsaError."""
    from . import asa
    otra.wait(LIMITE_EDIFICIO)
    with _leidos_cerrojo:
        leido = _guardado(clave)
    if leido is None:
        raise asa.AsaError(SIN_RESPUESTA)
    return leido


def leer_edificio(jobs: list, leer=None) -> tuple:
    """(leído, guardado): lo leído hace menos de SEGUNDOS_EDIFICIO para las mismas obras o, si no, leer(jobs) (por
    omisión leer_ccs con el tope LIMITE_EDIFICIO). Si ya hay una lectura de esas obras en vuelo, se espera esa. Un
    error de aSa no se guarda."""
    clave = tuple(jobs)
    with _leidos_cerrojo:
        leido = _guardado(clave)
        otra = _en_curso.get(clave) if leido is None else None
        if leido is None and otra is None:
            _en_curso[clave] = mia = threading.Event()
    if leido is not None:
        return leido, True
    if otra is not None:
        return _esperar_otra(clave, otra), True
    try:
        leido = (leer or _leer_con_tope)(jobs)
        ahora = time.monotonic()
        with _leidos_cerrojo:
            for k in [k for k, (cuando, _) in _leidos.items() if ahora - cuando >= SEGUNDOS_EDIFICIO]:
                del _leidos[k]
            _leidos[clave] = (ahora, leido)
        return leido, False
    finally:
        with _leidos_cerrojo:
            _en_curso.pop(clave, None)
        mia.set()
