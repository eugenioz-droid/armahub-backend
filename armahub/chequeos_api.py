# -*- coding: utf-8 -*-
"""LA REVISIÓN AUTOMÁTICA, por la API (8-oct).

EL FLUJO, y por qué es así:

  1. Se elige una OBRA. No hay un botón «revisar todo»: pedirle a aSa los ítems de un
     código cuesta 1,7 segundos y hay 3.232 códigos vivos en 296 obras. Revisar todo son
     85 minutos y nadie se queda mirando eso.
  2. La pantalla pide los códigos Open y Processed de esa obra y los recorre UNO POR UNO,
     una llamada por código. Así se ve avanzar, no hay un request largo que se caiga por
     timeout, y si el usuario se va la revisión simplemente se detiene donde iba. Eso es
     lo que pidió el usuario con «una forma de checkear sin romper el sistema».
  3. Cada código revisado deja sus señales. La segunda revisión del mismo código no
     duplica nada: la señal se reconoce por su firma y sólo sube el contador.
  4. Lo que ya no aparece se cierra SOLO. Si una señal estaba marcada para corregir y en
     la siguiente revisión del código ya no está, el sistema la da por corregida. Nadie
     tiene que avisar que arregló algo.

QUÉ SE REGISTRA. Cada revisión deja una fila con quién la lanzó, cuándo, cuántos códigos
y barras miró y qué encontró — sin que nadie llene un formulario. La única firma humana
está en resolver una señal: «está bien» o «hay que corregirla». Un clic, y queda con
nombre y fecha. Lo demás sería burocracia.
"""
import logging
import os
import threading
import time
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from . import cc_confirmados, deep_audit
from .asa import AsaError
from .auditorias import (PATRON_OBRAS_FUERA, ROLES_ADMINISTRAN, _avisar, alias_cubicador, correo_de_login,
                         _es_barra, _items_de, _puede_auditar, _puede_ver, refs_de_barras)
from .chequeos_elementos import (REGLAS_ELEMENTO, correr_elemento, firma_elemento, gemelos_de, pares_de_obra,
                                 resumir)
from .auth import get_current_user
from .chequeos import EXCEPCIONES, REGLAS, correr, ejemplo_dibujado, normalizar_asa
from .db import audit, get_conn

log = logging.getLogger("armahub.chequeos")

router = APIRouter(prefix="/api/v1", tags=["chequeos"])

# QUÉ CÓDIGOS SE REVISAN, Y POR QUÉ SÓLO LOS `Open` (8-oct).
#
# Lo despachado nunca entró: revisar lo que ya salió a la obra llega tarde, igual que en la
# auditoría. Los `Processed` entraban, y el usuario avisó que ésos también llegan tarde.
# Medido sobre las obras con movimiento: de 186 códigos Processed, 86 YA PASARON su fecha
# de despacho proyectada, 88 despachan dentro de siete días y sólo 7 tienen más de una
# semana por delante. Además 165 están confirmados en planta y 77 ya tienen guía, o sea que
# salieron. Revisar eso es encontrar un error cuando el fierro ya está en el camión.
#
# Donde sí hay margen es en los `Open`: de 785, 657 no tienen siquiera fecha de despacho y
# 644 están sin programar en planta.
#
# Se pueden pedir igual —a veces hay que mirar lo que ya se fue, porque es justo donde el
# error costó plata— pero hay que pedirlo, con el chip de la pantalla.
ESTADOS_CON_MARGEN = ("Open",)
ESTADOS_TARDE = ("Processed",)
ESTADOS_VIVOS = ESTADOS_CON_MARGEN + ESTADOS_TARDE
# LO QUE SE FUE HACE POCO TAMBIÉN SE MIRA (3-nov). Un código puede pasar de Open a
# despachado entre una corrida y la siguiente, y entonces no lo revisa nadie: de los 170
# códigos Shipped nacidos desde que esto existe, 160 nunca pasaron por la revisión —539
# toneladas—. Por eso el error de una barra llegó por un correo de producción y no por el
# sistema: su código ya estaba Shipped.
#
# Corregirlo ya no se puede; saberlo sí, y es lo que evita que el mismo error vuelva. La
# ventana es corta a propósito: pasadas tres semanas el dato ya no cambia nada, y revisar
# los 4.700 despachados del año serían horas de aSa.
ESTADOS_RECIEN_IDO = ("Processed", "Shipped")
DIAS_RECIEN_IDO = 21


def _estados(incluir_tarde: bool) -> list:
    return list(ESTADOS_VIVOS if incluir_tarde else ESTADOS_CON_MARGEN)
# Los estados en que una señal está esperando a alguien.
ABIERTAS = ("abierta", "corregir")
# LO QUE SE CIERRA SOLO CUANDO aSa YA NO LO MARCA (3-nov). «Declarada» es quien dijo «ya la
# corregí»: si al volver a leer el código el problema no aparece, está corregida igual que
# si hubiera estado abierta. Antes quedaba fuera, así que al cerrar se le decía «sigue como
# estaba» a una barra ya arreglada y había que forzar el cierre: de 63 barras cerradas, 48
# se cerraron a la fuerza y sólo 15 quedaron confirmadas por aSa.
SE_CIERRAN_SOLAS = ABIERTAS + ("declarada",)
# OBRA EN PRODUCCIÓN = TUVO MOVIMIENTO EN LOS ÚLTIMOS N MESES. Es el mismo criterio que usa
# el tab de Stock Cubicaciones (`programacion.asa_cubicador`), y se reusa a propósito: dos
# definiciones distintas de «obra activa» conviviendo terminan diciendo cosas distintas.
#
# HACE FALTA. Sin él la lista trae 296 obras y 2.992 códigos, y adentro hay obras cuyo
# último pedido es de 2021 —códigos que nadie cerró en aSa, no trabajo vivo—. Con tres
# meses quedan 62 obras y 917 códigos, que es lo que de verdad se está cubicando. El filtro
# se ve y se puede soltar: una obra se mira igual aunque esté quieta, pero que uno lo pida.
MESES_MOVIMIENTO = 3


def _filtro_movimiento(meses: int):
    """El trozo de SQL y su argumento. `meses = 0` es «todas»."""
    if not meses:
        return "", ()
    return (""" AND p.asa_job_id IN (SELECT asa_job_id FROM asa_pedidos
                                      WHERE order_date >= CURRENT_DATE - make_interval(months => %s)
                                      GROUP BY asa_job_id)""", (meses,))


@router.get("/chequeos/reglas")
def listar_reglas(user=Depends(get_current_user)):
    """Qué se revisa y por qué. La pantalla lo muestra tal cual: una regla que nadie
    entiende es una regla que se ignora."""
    _puede_ver(user)
    # CON SU DIBUJO Y SU ALCANCE (10-nov): el ejemplo va trazado desde acá, con el mismo
    # motor que las barras reales, para que la pantalla sólo lo dibuje.
    return {"reglas": [{"codigo": r["codigo"], "nombre": r["nombre"],
                        "corto": r.get("corto") or r["nombre"], "porque": r["porque"],
                        "alcance": r.get("alcance") or "", "ejemplo": ejemplo_dibujado(r),
                        "excepcion_de": r.get("excepcion_de")}
                       for r in REGLAS + EXCEPCIONES]}


@router.get("/chequeos/obras")
def obras(meses: int = MESES_MOVIMIENTO, tarde: bool = False,
          user=Depends(get_current_user)):
    """Las obras con códigos vivos, con lo que ya se sabe de cada una: cuántos códigos
    tiene, cuántos se revisaron, cuándo fue la última revisión y cuántas señales esperan.

    `meses` es la ventana de movimiento (0 = todas). Ver MESES_MOVIMIENTO."""
    _puede_ver(user)
    meses = max(0, min(int(MESES_MOVIMIENTO if meses is None else meses), 120))
    mov, arg = _filtro_movimiento(meses)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT p.asa_job_id, MAX(p.job_name), COUNT(*),
                          MAX(p.order_date), SUM(p.kg),
                          STRING_AGG(DISTINCT NULLIF(TRIM(p.detail_person),''), ', ')
                     FROM asa_pedidos p
                    WHERE COALESCE(p.estado,'') = ANY(%s)
                      AND p.job_name !~* %s AND p.asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)""" + mov + """
                    GROUP BY p.asa_job_id
                    ORDER BY MAX(p.order_date) DESC NULLS LAST""",
                (_estados(tarde), PATRON_OBRAS_FUERA) + arg)
            filas = cur.fetchall()
            cur.execute(
                """SELECT id_proyecto,
                          COUNT(*) FILTER (WHERE estado = ANY(%s)),
                          COUNT(*) FILTER (WHERE estado = 'corregir'),
                          COUNT(DISTINCT cc)
                     FROM chequeo_senales GROUP BY id_proyecto""", (list(ABIERTAS),))
            senales = {r[0]: {"abiertas": r[1], "corregir": r[2], "ccs": r[3]}
                       for r in cur.fetchall()}
            cur.execute(
                """SELECT DISTINCT ON (id_proyecto) id_proyecto, arrancada, lanzada_por, ccs
                     FROM chequeo_revisiones ORDER BY id_proyecto, arrancada DESC""")
            ultima = {r[0]: {"el": r[1].isoformat(), "por": r[2], "ccs": r[3]}
                      for r in cur.fetchall()}
    return {"obras": [
        {"job": r[0], "obra": r[1], "ccs": r[2],
         "ultimo_pedido": r[3].isoformat() if r[3] else None, "kg": float(r[4] or 0),
         "cubico": r[5],
         "senales": senales.get(r[0]) or {"abiertas": 0, "corregir": 0, "ccs": 0},
         "ultima_revision": ultima.get(r[0])}
        for r in filas],
        "meses": meses, "tarde": tarde}


@router.get("/chequeos/codigos")
def codigos(job: str, tarde: bool = False, user=Depends(get_current_user)):
    """Los códigos de una obra que vale la pena revisar, con si ya se revisaron y qué salió.

    Por defecto sólo los `Open`, que son los que tienen margen. Ver ESTADOS_CON_MARGEN."""
    _puede_ver(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT control_code, COALESCE(descr,''), kg, order_date,
                          COALESCE(estado,''), COALESCE(detail_person,'')
                     FROM asa_pedidos
                    WHERE asa_job_id = %s AND COALESCE(estado,'') = ANY(%s)
                      AND job_name !~* %s AND asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)
                    ORDER BY order_date DESC NULLS LAST, control_code""",
                (job, _estados(tarde), PATRON_OBRAS_FUERA))
            ccs = [{"cc": r[0], "descr": r[1], "kg": float(r[2] or 0),
                    "fecha": r[3].isoformat() if r[3] else None,
                    "estado": r[4], "persona": r[5]} for r in cur.fetchall()]
            cur.execute(
                """SELECT cc, COUNT(*) FILTER (WHERE estado = ANY(%s)), COUNT(*)
                     FROM chequeo_senales WHERE id_proyecto = %s GROUP BY cc""",
                (list(ABIERTAS), job))
            vis = {r[0]: {"abiertas": r[1], "total": r[2]} for r in cur.fetchall()}
            # Cuándo se revisó cada código, y si lo que hay en aSa cambió desde entonces.
            cur.execute(
                """SELECT c.cc, c.revisado_el, c.revisado_por, c.barras, c.error,
                          -- La misma regla que la cola de pendientes: o la marca avanzó,
                          -- o aSa lo marcó el mismo día en que se revisó (ver `pendientes`).
                          (p.ultima_mod IS NOT NULL AND c.ultima_mod IS NOT NULL
                           AND (p.ultima_mod > c.ultima_mod
                                OR p.ultima_mod::date >= c.revisado_el::date)) AS cambio
                     FROM chequeo_codigos c
                     LEFT JOIN asa_pedidos p ON p.control_code = c.cc
                    WHERE c.id_proyecto = %s""", (job,))
            rev = {r[0]: {"revisado": r[1].isoformat(), "revisado_por": r[2],
                          "barras_vistas": r[3], "error": r[4], "cambio": bool(r[5])}
                   for r in cur.fetchall()}
            cur.execute("SELECT MAX(job_name) FROM asa_pedidos WHERE asa_job_id = %s", (job,))
            obra = (cur.fetchone() or [None])[0]
    for c in ccs:
        c.update(vis.get(c["cc"]) or {"abiertas": 0, "total": 0})
        c.update(rev.get(c["cc"]) or {"revisado": None, "revisado_por": None,
                                      "barras_vistas": 0, "error": None, "cambio": False})
    return {"job": job, "obra": obra, "ccs": ccs, "total": len(ccs)}


class RevisionNueva(BaseModel):
    job: str
    ccs: Optional[List[str]] = None
    tarde: bool = False


@router.post("/chequeos/revision")
def abrir_revision(body: RevisionNueva, user=Depends(get_current_user)):
    """Abre el registro de una revisión y devuelve los códigos a recorrer. La pantalla los
    pide uno por uno: acá no se revisa nada todavía."""
    _puede_auditar(user)
    email = user.get("email", "?")
    datos = codigos(body.job, body.tarde, user)
    pedidos = [c["cc"] for c in datos["ccs"]]
    if body.ccs:
        elegidos = [c for c in pedidos if c in set(body.ccs)]
    else:
        elegidos = pedidos
    if not elegidos:
        raise HTTPException(status_code=400, detail="Esa obra no tiene códigos abiertos o en proceso.")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO chequeo_revisiones (id_proyecto, obra, lanzada_por)
                   VALUES (%s,%s,%s) RETURNING id""",
                (body.job, datos["obra"], email))
            rid = cur.fetchone()[0]
    audit(email, "chequeo_revision", "%s · %d codigos" % (datos["obra"] or body.job, len(elegidos)),
          "chequeo", str(rid))
    return {"revision": rid, "job": body.job, "obra": datos["obra"], "ccs": elegidos}


class RevisarCc(BaseModel):
    job: str
    cc: str
    revision: Optional[int] = None


@router.post("/chequeos/revisar")
def revisar_cc(body: RevisarCc, user=Depends(get_current_user)):
    """REVISA UN CÓDIGO. Es el paso que la pantalla repite: un código por llamada, para que
    se vea avanzar y para que ninguna petición dure minutos."""
    # El reloj llama a esta misma función sin pasar por la API. No se le inventa un permiso:
    # se reconoce que no viene de una petición y se salta el control, que es lo único que
    # sobra ahí (no hay nadie a quien negarle nada).
    if user.get("rol_interno") != "reloj":
        _puede_auditar(user)
    email = user.get("email", "?")
    try:
        items = [it for it in _items_de(body.cc) if _es_barra(it)]
    except (AsaError, HTTPException) as e:
        # Un código que falla no bota la revisión: se cuenta y se sigue con el siguiente.
        # `_items_de` ya envuelve el error de aSa en un 502 (4-nov): atrapar sólo AsaError
        # dejaba esta rama muerta, ccs_error siempre en cero y un código caído tumbaba
        # el cierre entero del lote.
        porque = str(getattr(e, "detail", None) or e)
        _sumar_revision(body.revision, ccs=1, errores=1)
        _marcar_codigo(body.job, body.cc, email, 0, 0, porque)
        return {"cc": body.cc, "error": porque, "barras": 0,
                "nuevas": 0, "vistas": 0, "corregidas": 0, "senales": []}
    # LA MISMA REFERENCIA QUE USA LA AUDITORÍA, con la misma función: así una señal y un
    # hallazgo sobre la misma barra se pueden cruzar y se puede medir si la regla acierta.
    refs = refs_de_barras([{"marca": it.get("BarMark")} for it in items])
    barras = []
    for it, ref in zip(items, refs):
        b = normalizar_asa(it, ref)
        if b:
            barras.append(b)
    senales = correr(barras)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT MAX(job_name) FROM asa_pedidos WHERE asa_job_id = %s", (body.job,))
            obra = (cur.fetchone() or [None])[0]
            # QUIÉN CUBICÓ ESTE CÓDIGO. Se guarda EN la señal y no se resuelve por join al
            # mirarla: si la obra pasa de manos, un reporte viejo se reescribiría solo y le
            # atribuiría a otro algo que no hizo. Es para saber a quién preguntarle.
            cur.execute("""SELECT NULLIF(TRIM(detail_person),'') FROM asa_pedidos
                            WHERE control_code = %s LIMIT 1""", (body.cc,))
            cubico = (cur.fetchone() or [None])[0]
            nuevas, vistas = _guardar_las_senales_del_codigo(cur, body, senales, obra, cubico)
            corregidas = _cerrar_las_que_ya_no_aparecen(cur, body, senales)

    # QUE UN CÓDIGO ESTÉ LIMPIO TAMBIÉN ES UN RESULTADO. Si sólo se guardaran las señales,
    # un código sin problemas se vería igual que uno que nadie miró nunca.
    _marcar_codigo(body.job, body.cc, email, len(barras), len(senales), None)
    _sumar_revision(body.revision, ccs=1, barras=len(barras), nuevas=nuevas,
                    vistas=vistas, corregidas=corregidas)
    # EL PASO DE ELEMENTOS (4-nov), con los mismos ítems ya leídos: el código contra el
    # mismo ciclo del piso anterior. Si falla, la revisión de barras ya quedó guardada.
    try:
        elementos = revisar_elementos_cc(body.job, body.cc, body.revision, items, email, cubico, obra)
    except Exception as e:  # noqa: BLE001 — se informa, no se tumba la revisión de barras
        log.exception("Revisión de elementos: %s falló", body.cc)
        elementos = {"senales": 0, "error": str(e)[:160]}
    return {"cc": body.cc, "barras": len(barras), "nuevas": nuevas, "vistas": vistas,
            "corregidas": corregidas, "elementos": elementos,
            "senales": [{"regla": s["regla"], "ref": s["ref"], "texto": s["detalle"]["texto"]}
                        for s in senales]}


def _guardar_las_senales_del_codigo(cur, body: RevisarCc, senales: list, obra, cubico) -> tuple:
    """Guarda cada señal (o suma una vista si ya existía). Devuelve (nuevas, vistas)."""
    # LO QUE YA SE ACEPTÓ NO VUELVE A MOLESTAR. Si alguien dijo que ese patrón está
    # bien en esta obra, la señal nueva nace aceptada con el mismo motivo: queda el
    # registro de que se vio, pero no vuelve a la lista de pendientes.
    cur.execute(
        """SELECT DISTINCT ON (regla, firma_patron) regla, firma_patron, resuelto_por, nota
             FROM chequeo_senales
            WHERE id_proyecto = %s AND estado = 'aceptada'
            ORDER BY regla, firma_patron, resuelto_el DESC""", (body.job,))
    aceptados = {(r[0], r[1]): (r[2], r[3]) for r in cur.fetchall()}
    nuevas = vistas = 0
    for s in senales:
        acep = aceptados.get((s["regla"], s["firma_patron"]))
        if _guardar_una_senal(cur, body, s, obra, cubico, acep):
            nuevas += 1
        else:
            vistas += 1
    return nuevas, vistas


def _guardar_una_senal(cur, body: RevisarCc, s: dict, obra, cubico, acep) -> bool:
    """Inserta la señal; si ya estaba, suma una vez. True si era nueva."""
    cur.execute(
        """INSERT INTO chequeo_senales
               (regla, origen, id_proyecto, obra, cc, elemento, ref, marca, figura,
                diam_mm, cubico, detalle, firma, firma_patron, estado, resuelto_por,
                nota, resuelto_el, revision_id)
           VALUES (%s,'asa',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                   CASE WHEN %s THEN now() END, %s)
           ON CONFLICT (firma) DO UPDATE
              SET veces = chequeo_senales.veces + 1, visto_ultimo = now(),
                  detalle = EXCLUDED.detalle, cubico = EXCLUDED.cubico
           RETURNING (xmax = 0) AS insertada""",
        (s["regla"], body.job, obra, s["cc"], s["elemento"], s["ref"], s["marca"],
         s["figura"], s["diam"], cubico, _json(s["detalle"]), s["firma"],
         s["firma_patron"],
         "aceptada" if acep else "abierta",
         acep[0] if acep else None,
         ("Aceptado antes en esta obra: " + (acep[1] or "sin motivo")) if acep else None,
         bool(acep),
         # DE QUÉ REVISIÓN ES. Sólo al INSERTAR: una señal que ya existía sigue
         # siendo de la corrida que la encontró, aunque se vuelva a ver.
         body.revision))
    return bool(cur.fetchone()[0])


def _cerrar_las_que_ya_no_aparecen(cur, body: RevisarCc, senales: list) -> int:
    """EL SISTEMA COMPRUEBA QUE SE CORRIGIÓ. Lo que estaba esperando y ya no aparece en este
    código es porque alguien lo arregló en aSa. Se cierra solo."""
    vivas = [s["firma"] for s in senales]
    cur.execute(
        """UPDATE chequeo_senales
              SET estado = 'corregida', resuelto_el = now(),
                  nota = COALESCE(nota || ' · ', '') ||
                         'Ya no aparece al revisar de nuevo el código.'
            WHERE id_proyecto = %s AND cc = %s AND estado = ANY(%s)
              AND nivel = 'barra' AND NOT (firma = ANY(%s))
        RETURNING id""",
        (body.job, body.cc, list(SE_CIERRAN_SOLAS), vivas))
    return len(cur.fetchall())


# Los ítems de los códigos con que se compara, leídos una vez por corrida: el piso anterior
# de un código es el actual del siguiente, y treinta lecturas repetidas a aSa son minutos.
_ITEMS_CACHE: dict = {"rev": None, "items": {}}


def _items_cacheados(cc: str, revision_id=None) -> list:
    """Dura UNA corrida: al cambiar de revisión se vacía. Si durara más, mañana el piso
    anterior se compararía contra la lectura de hoy y no contra lo que hay en aSa."""
    if _ITEMS_CACHE["rev"] != revision_id or len(_ITEMS_CACHE["items"]) > 400:
        _ITEMS_CACHE["rev"] = revision_id
        _ITEMS_CACHE["items"] = {}
    c = _ITEMS_CACHE["items"]
    if cc not in c:
        c[cc] = [it for it in _items_de(cc) if _es_barra(it)]
    return c[cc]


def revisar_elementos_cc(job: str, cc: str, revision_id, items: list, email: str,
                         cubico=None, obra=None, dry: bool = False) -> dict:
    """EL CÓDIGO CONTRA EL MISMO CICLO DEL PISO ANTERIOR (4-nov). Ver chequeos_elementos.

    Las reglas de piso y ciclo sólo entran con nombre de edificación (sector + piso +
    ciclo); la del mismo pedido con otro nombre entra siempre, porque mira el contenido y
    no el nombre. Con `dry` corre las reglas y no guarda nada: es como se mide una regla
    antes de encenderla."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT control_code, MAX(descr), MAX(COALESCE(kg, 0)), MIN(order_date)
                             FROM asa_pedidos WHERE asa_job_id = %s
                              AND COALESCE(estado, '') <> 'Cancelled'
                            GROUP BY control_code""", (job,))
            pedidos = cur.fetchall()
    por_cc = {p[0]: p for p in pedidos}
    if cc not in por_cc:
        return {"senales": 0, "motivo": "el código no está en los pedidos de la obra"}
    pares = pares_de_obra([(c, d, k) for c, d, k, _ in pedidos])
    r = pares.get(cc)
    senales, gemelos = _senales_de_elementos(job, cc, revision_id, items, pedidos, por_cc[cc], r)
    if dry:
        return {"senales": len(senales), "detalle": senales, "p": r["p"] if r else None,
                "anterior": r["anterior"] if r else None,
                "duplicados": [d[0] for d in r["duplicados"]] if r else [],
                "gemelos": [g["cc"] for g in gemelos], "ultimo": bool(r and r["ultimo"])}
    return _guardar_senales_de_elementos(job, cc, revision_id, senales, cubico, obra)


def _senales_de_elementos(job: str, cc: str, revision_id, items: list, pedidos: list, pedido, r) -> tuple:
    """Corre las reglas de elemento sobre el código, con su piso anterior, los duplicados y
    los gemelos ya resumidos. Devuelve (señales, gemelos)."""
    act = resumir(cc, items, pedido[2], pedido[1])
    anterior = None
    duplicados = []
    if r and r["anterior"]:
        a_cc, a_descr, a_kg = r["anterior"]
        anterior = resumir(a_cc, _items_cacheados(a_cc, revision_id), a_kg, a_descr)
    if r:
        duplicados = [resumir(d_cc, _items_cacheados(d_cc, revision_id), d_kg, d_descr)
                      for d_cc, d_descr, d_kg in r["duplicados"][:3]]
    # Los gemelos por kilos salen de la tabla, sin ir a aSa; sólo a esos se les leen las barras.
    gemelos = [resumir(g_cc, _items_cacheados(g_cc, revision_id), g_kg, g_descr)
               for g_cc, g_descr, g_kg in gemelos_de(pedidos, cc)[:3]]
    senales = correr_elemento(act, r["p"] if r else None, anterior, duplicados, gemelos=gemelos)
    for s in senales:
        s["firma"] = firma_elemento(s["regla"], job, cc, s["contra"])
        # El último piso conocido suele ser distinto: la señal se marca, no se calla.
        if r and r["ultimo"] and s["regla"] != "mismo_pedido":
            s["detalle"]["posible_ultimo_piso"] = True
    return senales, gemelos


def _guardar_senales_de_elementos(job: str, cc: str, revision_id, senales: list, cubico, obra) -> dict:
    nuevas = 0
    with get_conn() as conn:
        with conn.cursor() as cur:
            for s in senales:
                cur.execute(
                    """INSERT INTO chequeo_senales
                           (regla, origen, id_proyecto, obra, cc, elemento, ref, cubico, detalle,
                            firma, firma_patron, estado, revision_id, nivel)
                       VALUES (%s,'asa',%s,%s,%s,NULL,%s,%s,%s,%s,%s,'abierta',%s,'elemento')
                       ON CONFLICT (firma) DO UPDATE
                          SET veces = chequeo_senales.veces + 1, visto_ultimo = now(),
                              detalle = EXCLUDED.detalle, cubico = EXCLUDED.cubico
                       RETURNING (xmax = 0) AS insertada""",
                    (s["regla"], job, obra, cc, cc, cubico, _json(s["detalle"]), s["firma"], s["firma"],
                     revision_id))
                if cur.fetchone()[0]:
                    nuevas += 1
            # Lo que ya no salta se cierra solo, igual que en barras: el muro apareció, el
            # código ya no está duplicado.
            cur.execute(
                """UPDATE chequeo_senales
                      SET estado = 'corregida', resuelto_el = now(),
                          nota = COALESCE(nota || ' · ', '') || 'Ya no aparece al revisar de nuevo el código.'
                    WHERE id_proyecto = %s AND cc = %s AND nivel = 'elemento'
                      AND estado = ANY(%s) AND NOT (firma = ANY(%s))
                RETURNING id""",
                (job, cc, list(SE_CIERRAN_SOLAS), [s["firma"] for s in senales]))
            corregidas = len(cur.fetchall())
    return {"senales": len(senales), "nuevas": nuevas, "corregidas": corregidas}


@router.get("/chequeos/reglas-elemento")
def reglas_elemento(user=Depends(get_current_user)):
    """Los criterios del tab de elementos, en sus dos grupos: lo que vale para todas las
    obras y lo que sólo tiene sentido en edificación."""
    _puede_ver(user)
    return {"reglas": [{k: r[k] for k in ("codigo", "grupo", "corto", "nombre", "porque", "umbral")}
                       for r in REGLAS_ELEMENTO]}


def _marcar_codigo(job: str, cc: str, por: str, barras: int, senales: int,
                   error) -> None:
    """Deja escrito que este código se revisó, con la marca de tiempo que tenía en aSa.

    Esa marca es lo que después deja al reloj saltarse lo que no cambió: si el código no se
    tocó desde la última revisión, volver a pedirle los ítems a aSa son segundos tirados."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO chequeo_codigos
                       (id_proyecto, cc, revisado_el, revisado_por, barras, senales,
                        ultima_mod, error)
                   SELECT %s, %s, now(), %s, %s, %s, p.ultima_mod, %s
                     FROM asa_pedidos p WHERE p.control_code = %s LIMIT 1
                   ON CONFLICT (id_proyecto, cc) DO UPDATE
                      SET revisado_el = now(), revisado_por = EXCLUDED.revisado_por,
                          barras = EXCLUDED.barras, senales = EXCLUDED.senales,
                          ultima_mod = EXCLUDED.ultima_mod, error = EXCLUDED.error""",
                (job, cc, por, barras, senales, error, cc))


def _json(d):
    import json
    return json.dumps(d, ensure_ascii=False)


def _sumar_revision(rid, ccs=0, errores=0, barras=0, nuevas=0, vistas=0, corregidas=0) -> None:
    """Va sumando en el registro de la revisión, código a código. Si no hay registro (se
    revisó un código suelto) no pasa nada: la señal igual queda guardada."""
    if not rid:
        return
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE chequeo_revisiones
                      SET ccs = ccs + %s, ccs_error = ccs_error + %s, barras = barras + %s,
                          senales_nuevas = senales_nuevas + %s,
                          senales_vistas = senales_vistas + %s,
                          corregidas = corregidas + %s
                    WHERE id = %s""",
                (ccs, errores, barras, nuevas, vistas, corregidas, rid))


class CierreRevision(BaseModel):
    """Cómo terminó: vacío si recorrió toda su cola; si no, por qué se cortó."""
    nota: Optional[str] = None


@router.put("/chequeos/revision/{revision_id}/cerrar")
def cerrar_revision(revision_id: int, body: Optional[CierreRevision] = None,
                    user=Depends(get_current_user)):
    """Cierra el registro. La pantalla lo llama al terminar de recorrer los códigos.

    CON NOTA SI NO LLEGÓ AL FINAL (15-oct). El barrido del reloj ya escribía «se cortó por
    el tope de 15 minutos: quedaban N»; el de la pantalla no escribía nada, ni cuando el
    usuario lo detenía ni cuando la cola venía recortada al tope de códigos. Así dos
    corridas que eran una sola pasada partida al medio parecían completas, y el usuario
    tuvo que preguntar por qué una tenía 350 hallazgos y la otra 132."""
    _puede_auditar(user)
    nota = ((body.nota if body else None) or "").strip() or None
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE chequeo_revisiones
                              SET terminada = now(), nota = COALESCE(%s, nota)
                            WHERE id = %s RETURNING id""", (nota, revision_id))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Esa revisión no existe.")
    return {"ok": True}


class CerrarResueltasBody(BaseModel):
    """Lo que el cubicador marcó «Resuelto» y quiere dar por cerrado. Sin ids, todo lo suyo."""
    ids: List[int] = []
    confirmar: bool = False


@router.post("/chequeos/cerrar-resueltas")
def cerrar_resueltas(body: CerrarResueltasBody, user=Depends(get_current_user)):
    """EL CUBICADOR CIERRA LO QUE MARCÓ RESUELTO, y ahí se comprueba contra aSa (20-oct).

    El mismo flujo que la auditoría, porque el usuario pidió armonizarlos: «Resuelto» lo
    marca quien lo hizo, para trazar su avance sin esperar a nadie; y al CERRAR se le
    pregunta a aSa en vivo por cada barra. La que aSa confirma pasa a `corregida`. La que
    sigue como estaba se AVISA Y NO SE BLOQUEA: «se le da un warning al cubicador… en ese
    warning igual el cubicador puede confirmar y queda trazabilidad». Si confirma, la
    señal queda con su firma y la fecha en `cierre_confirmado_*`, y sigue diciendo
    «Resuelto» porque eso es lo que él declaró.

    La lectura es la de siempre (`revisar_cc` → aSa en vivo), sin pasar por nuestra copia.
    Comprobar cuesta una lectura por código, así que se comprueba todo de una vez acá y no
    en cada clic."""
    _puede_ver(user)
    email = user.get("email", "?")
    with get_conn() as conn:
        with conn.cursor() as cur:
            filas = _senales_resueltas_a_cerrar(cur, body, user, email)
            if not filas:
                raise HTTPException(status_code=400,
                                    detail="No hay nada marcado como resuelto que cerrar.")
            # Cerrar lo ajeno también se puede (21-oct); al dueño le llega aviso al final.
            ajenas = _ajenas_por_dueno(filas, set(alias_cubicador(cur, email)))
            ids = [f[0] for f in filas]
    # A aSa, código por código. SIN TOPE DE VERDAD (4-nov: decía sin tope y pasaba 30):
    # cerrar es una vez, y lo que se cierra tiene que quedar comprobado entero o dicho que
    # no se pudo. Lo que aSa no dejó leer NO se confirma: no pasó por el cierre.
    r = comprobar_lote(ComprobarLoteBody(ids=ids, tope_ccs=0), user)
    no_leidos = {e["cc"] for e in r.get("errores", [])}
    with get_conn() as conn:
        with conn.cursor() as cur:
            cumplen, siguen, sin_leer = _que_dice_asa_tras_comprobar(cur, ids, r, no_leidos)
            if siguen and not body.confirmar:
                raise HTTPException(
                    status_code=409,
                    detail={"motivo": "sigue_igual",
                            "mensaje": "En aSa %d barra(s) siguen como estaban. Revísalo en aSa: "
                                       "si ya lo cambiaste y acá no se ve, puedes cerrar igual y "
                                       "queda registrado." % len(siguen),
                            "barras": siguen, "cumplen": len(cumplen), "sin_leer": sin_leer})
            if siguen:
                cur.execute("""UPDATE chequeo_senales
                                  SET cierre_confirmado_por = %s, cierre_confirmado_el = now()
                                WHERE id = ANY(%s)""", (email, [s["id"] for s in siguen]))
    for q, k in ajenas.items():
        _avisar(q, "Revisión de barras: %s cerró %d barra(s) tuyas marcadas resueltas "
                   "(aSa confirmó %d; %d seguían igual)."
                   % (email.split("@")[0], k, len(cumplen), len(siguen)))
    audit(email, "chequeo_cerrar_resueltas",
          "%d barra(s): aSa confirmó %d, %d siguen igual%s, %d código(s) sin leer"
          % (len(ids), len(cumplen), len(siguen), " (cerradas igual, confirmadas)" if siguen else "",
             len(sin_leer)),
          "chequeo", "lote")
    return {"cumplen": cumplen, "siguen_igual": siguen, "sin_leer": sin_leer,
            "confirmado": bool(siguen)}


def _senales_resueltas_a_cerrar(cur, body: CerrarResueltasBody, user: dict, email: str) -> list:
    """Las señales marcadas resueltas que se van a cerrar: las que vinieron por id o, sin
    ids, todas las de quien pregunta (todas, si es administración)."""
    if body.ids:
        cur.execute("""SELECT id, cubico FROM chequeo_senales
                        WHERE id = ANY(%s) AND estado IN ('declarada', 'corregir')""",
                    (list(dict.fromkeys(body.ids)),))
    else:
        mios = alias_cubicador(cur, email)
        cur.execute("""SELECT id, cubico FROM chequeo_senales
                        WHERE estado IN ('declarada', 'corregir')
                          AND (%s OR TRIM(COALESCE(cubico, '')) = ANY(%s))""",
                    (user.get("role") in ROLES_ADMINISTRAN, mios))
    return cur.fetchall()


def _que_dice_asa_tras_comprobar(cur, ids: list, r: dict, no_leidos: set) -> tuple:
    """(las que aSa confirmó, las que siguen como estaban, los códigos que no se pudieron leer)."""
    cur.execute("""SELECT id, ref, cc, estado FROM chequeo_senales WHERE id = ANY(%s)
                    ORDER BY cc, ref""", (ids,))
    despues = cur.fetchall()
    cumplen = [{"id": s[0], "ref": s[1], "cc": s[2]} for s in despues if s[3] == "corregida"]
    siguen = [{"id": s[0], "ref": s[1], "cc": s[2]} for s in despues
              if s[3] in ("declarada", "corregir") and s[2] not in no_leidos]
    sin_leer = [{"cc": e["cc"], "porque": e.get("error") or ""} for e in r.get("errores", [])]
    return cumplen, siguen, sin_leer


def _fila_senal(r) -> dict:
    """UNA SEÑAL, como la devuelven /chequeos y /chequeos/mios: la misma función para las
    dos, así la pantalla trata igual una señal venga de donde venga. `r` trae las columnas
    de `_COLS_SENAL`, en ese orden; `cubico` es el dato guardado en la señal (quién cubicó
    cuando se detectó), no un join de hoy."""
    return {"id": r[0], "regla": r[1], "job": r[2], "obra": r[3], "cc": r[4], "elemento": r[5],
            "ref": r[6], "marca": r[7], "figura": r[8], "diam": float(r[9] or 0),
            "detalle": r[10], "veces": r[11],
            "visto_primero": r[12].isoformat() if r[12] else None,
            "visto_ultimo": r[13].isoformat() if r[13] else None,
            "estado": r[14], "resuelto_por": r[15],
            "resuelto_el": r[16].isoformat() if r[16] else None,
            "nota": r[17], "patron": r[18], "cubico": r[19]}


_COLS_SENAL = ("s.id, s.regla, s.id_proyecto, s.obra, s.cc, s.elemento, s.ref, s.marca,"
               " s.figura, s.diam_mm, s.detalle, s.veces, s.visto_primero, s.visto_ultimo,"
               " s.estado, s.resuelto_por, s.resuelto_el, s.nota, s.firma_patron, s.cubico")


@router.get("/chequeos")
def senales(job: str = "", estado: str = "", regla: str = "", cubico: str = "",
            revision: int = 0, busca: str = "",
            user=Depends(get_current_user)):
    """Las señales, con o sin obra. Por defecto, las que esperan a alguien.

    SIRVE A LA BANDEJA (9-oct). Hasta acá sólo se podía mirar por obra, y el usuario lo
    dijo con todas sus letras: «luego de revisar no entiendo cómo avanzo, debiera tener un
    menú para administrar los hallazgos». Medido ese día: 540 señales en 32 obras, TODAS
    abiertas, ninguna resuelta — porque para verlas había que clickear obra por obra.

    `revision` filtra las que APARECIERON en esa corrida (visto_primero desde que arrancó):
    es lo que responde «¿y las 15 nuevas de recién, dónde están?»."""
    _puede_ver(user)
    where, args = _filtro_de_senales(job, estado, regla, cubico, revision, busca)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cond = " AND ".join(where)
            cur.execute(
                "SELECT " + _COLS_SENAL + " FROM chequeo_senales s WHERE " + cond +
                " ORDER BY s.visto_primero DESC, s.obra, s.cc, s.ref LIMIT 2000", tuple(args))
            filas = cur.fetchall()
            cur.execute(
                """SELECT regla, estado, COUNT(*) FROM chequeo_senales
                    WHERE id_proyecto = %s OR %s = '' GROUP BY regla, estado""", (job, job))
            resumen = {}
            for r, e, n in cur.fetchall():
                resumen.setdefault(r, {})[e] = n
            # LOS CONTEOS DE LA BANDEJA, sobre el MISMO filtro que la lista: cuántas por
            # cubicador y por obra. Es lo que responde «a quién le pido qué».
            cur.execute("SELECT s.cubico, COUNT(*) FROM chequeo_senales s WHERE " + cond +
                        " GROUP BY 1 ORDER BY 2 DESC", tuple(args))
            por_cubicador = [{"cubico": r[0] or "(sin dato)", "n": r[1]} for r in cur.fetchall()]
            cur.execute("SELECT s.id_proyecto, MAX(s.obra), COUNT(*) FROM chequeo_senales s WHERE " +
                        cond + " GROUP BY 1 ORDER BY 3 DESC", tuple(args))
            por_obra = [{"job": r[0], "obra": r[1], "n": r[2]} for r in cur.fetchall()]
            # Y los totales por estado sin filtro, para las pastillas de arriba.
            cur.execute("SELECT estado, COUNT(*) FROM chequeo_senales GROUP BY 1")
            totales = {r[0]: r[1] for r in cur.fetchall()}
    return {"senales": [_fila_senal(f) for f in filas],
            "resumen": resumen, "por_cubicador": por_cubicador, "por_obra": por_obra,
            "totales": totales, "total": len(filas),
            "reglas": {r["codigo"]: {"nombre": r["nombre"], "porque": r["porque"]} for r in REGLAS}}


def _filtro_de_senales(job: str, estado: str, regla: str, cubico: str, revision: int, busca: str) -> tuple:
    """El WHERE de la bandeja y sus argumentos."""
    where, args = ["s.estado IS NOT NULL"], []
    if job:
        where.append("s.id_proyecto = %s"); args.append(job)
    if regla:
        where.append("s.regla = %s"); args.append(regla)
    if cubico:
        where.append("s.cubico = %s"); args.append(cubico)
    if revision:
        where.append("s.visto_primero >= (SELECT arrancada FROM chequeo_revisiones WHERE id = %s)")
        args.append(revision)
    if busca:
        where.append("(s.cc ILIKE %s OR s.ref ILIKE %s OR s.obra ILIKE %s)")
        args += ["%" + busca + "%"] * 3
    if estado == "todas":
        pass
    elif estado:
        where.append("s.estado = %s"); args.append(estado)
    else:
        where.append("s.estado = ANY(%s)"); args.append(list(ABIERTAS))
    return where, args


class ResolverBody(BaseModel):
    estado: str
    nota: Optional[str] = None
    patron: bool = False


class ResolverVariasBody(BaseModel):
    """Varias señales de un golpe, elegidas a mano en la bandeja."""
    ids: List[int]
    estado: str
    nota: Optional[str] = None


def _avisar_por_corregir(cur, ids: list) -> int:
    """Le avisa a cada cubicador cuántas barras suyas quedaron POR CORREGIR, y dónde.

    ERA EL HUECO DEL FLUJO: marcar «hay que corregirla» no le llegaba a nadie. La señal
    quedaba en `corregir` esperando a que el cubicador la arreglara en aSa, y el cubicador
    no tenía cómo saberlo. Un aviso por persona, con la lista de códigos, no uno por barra."""
    if not ids:
        return 0
    cur.execute(
        """SELECT cubico, MAX(obra), STRING_AGG(DISTINCT cc, ', '), COUNT(*)
             FROM chequeo_senales WHERE id = ANY(%s) AND estado = 'corregir'
            GROUP BY cubico""", (ids,))
    avisados = 0
    for login, obra, ccs, n in cur.fetchall():
        email = correo_de_login(cur, login)
        if not email:
            continue
        _avisar(email, "Chequeo · %s: %d barra(s) tuyas por corregir en %s. Se comprueba solo "
                       "al volver a revisar el código." % (obra or "?", n, ccs[:120]))
        avisados += 1
    return avisados


def _resolver_ids(cur, ids: list, estado: str, nota, email: str) -> list:
    """La escritura, una sola para los tres caminos (una, patrón, varias). Lo ya corregido
    por el sistema no se pisa: eso lo comprobó aSa, no una persona."""
    cur.execute(
        """UPDATE chequeo_senales
              SET estado = %s, resuelto_por = %s, resuelto_el = now(), nota = %s
            WHERE id = ANY(%s) AND estado <> 'corregida' RETURNING id""",
        (estado, email, (nota or "").strip() or None, ids))
    return [r[0] for r in cur.fetchall()]


@router.put("/chequeos/senales")
def resolver_varias(body: ResolverVariasBody, user=Depends(get_current_user)):
    """Varias señales elegidas a mano, de un golpe. Con 540 abiertas, de a una no se avanza."""
    _puede_auditar(user)
    email = user.get("email", "?")
    if body.estado not in ("aceptada", "corregir", "abierta"):
        raise HTTPException(status_code=422, detail="Estado no válido: aceptada / corregir / abierta.")
    if body.estado == "aceptada" and not (body.nota or "").strip():
        raise HTTPException(status_code=400, detail="Di por qué están bien: queda en cada señal.")
    if not body.ids:
        raise HTTPException(status_code=400, detail="No elegiste ninguna señal.")
    with get_conn() as conn:
        with conn.cursor() as cur:
            hechas = _resolver_ids(cur, list(body.ids), body.estado, body.nota, email)
            avisados = _avisar_por_corregir(cur, hechas) if body.estado == "corregir" else 0
    audit(email, "chequeo_senales", "%d señal(es) -> %s" % (len(hechas), body.estado), "chequeo", "varias")
    return {"ok": True, "afectadas": len(hechas), "avisados": avisados}


@router.put("/chequeos/senal/{senal_id}")
def resolver(senal_id: int, body: ResolverBody, user=Depends(get_current_user)):
    """LA ÚNICA FIRMA HUMANA: alguien dice que la señal está bien o que hay que corregirla.

    Con `patron` se aplica a todas las iguales de la obra: con cuatro formas distintas
    repetidas en decenas de códigos, resolverlas de a una es lo que haría que nadie use
    esto a la semana. Marcar CORREGIDA a mano no se puede: eso lo comprueba el sistema
    volviendo a revisar el código."""
    _puede_auditar(user)
    email = user.get("email", "?")
    if body.estado not in ("aceptada", "corregir", "abierta"):
        raise HTTPException(status_code=422,
                            detail="Estado no válido: aceptada / corregir / abierta.")
    if body.estado == "aceptada" and not (body.nota or "").strip():
        raise HTTPException(status_code=400,
                            detail="Di por qué está bien: una señal aceptada sin motivo no se "
                                   "puede revisar después.")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id_proyecto, regla, firma_patron, cc, ref FROM chequeo_senales WHERE id = %s",
                        (senal_id,))
            fila = cur.fetchone()
            if not fila:
                raise HTTPException(status_code=404, detail="Esa señal no existe.")
            job, regla, patron, cc, ref = fila
            if body.patron:
                cur.execute(
                    """SELECT id FROM chequeo_senales
                        WHERE id_proyecto = %s AND regla = %s AND firma_patron = %s""",
                    (job, regla, patron))
                ids = [r[0] for r in cur.fetchall()]
            else:
                ids = [senal_id]
            hechas = _resolver_ids(cur, ids, body.estado, body.nota, email)
            n = len(hechas)
            avisados = _avisar_por_corregir(cur, hechas) if body.estado == "corregir" else 0
    audit(email, "chequeo_senal", "%s · %s · %s -> %s%s" % (cc, ref, regla, body.estado,
                                                            " (patrón, %d)" % n if body.patron else ""),
          "chequeo", str(senal_id))
    return {"ok": True, "afectadas": n, "avisados": avisados}


# ─────────────────────────────────────────────────────────────────────────────
# LA REVISIÓN QUE CORRE SOLA
# ─────────────────────────────────────────────────────────────────────────────
# Cuelga del reloj de aSa (ver asa_scheduler), una vez al día después de sincronizar. Lo
# que la hace viable es que NO barre todo: mira sólo los códigos que nunca se revisaron y
# los que CAMBIARON en aSa desde la última revisión. La primera pasada es larga; después,
# un día normal son decenas de códigos.
#
# Y TIENE PRESUPUESTO. Corre dentro del proceso web, así que no puede quedarse horas: se
# detiene al llegar al tope de códigos o al de minutos, lo que pase primero, y deja escrito
# que se cortó y cuántos quedaban. Una revisión a medias que se ve completa es peor que no
# tenerla.
TOPE_AUTO = int(os.getenv("CHEQUEO_TOPE_CODIGOS", "300") or 300)
MINUTOS_AUTO = float(os.getenv("CHEQUEO_MINUTOS", "15") or 15)


def pendientes(limite: int = 0, meses: int = MESES_MOVIMIENTO, tarde: bool = False) -> list:
    """Los códigos que vale la pena revisar, los más nuevos primero. Función aparte para
    poder preguntarle a la pantalla «cuánto falta» sin revisar nada.

    EL RELOJ TAMPOCO BARRE OBRAS MUERTAS. Sin la ventana de movimiento la cola son 2.992
    códigos, y más de la mitad son de obras cuyo último pedido es de hace años: gastar
    segundos de aSa en cada uno para marcar barras que nadie va a corregir."""
    mov, arg = _filtro_movimiento(meses)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT p.asa_job_id, p.control_code, MAX(p.job_name)
                     FROM asa_pedidos p
                     LEFT JOIN chequeo_codigos c
                            ON c.id_proyecto = p.asa_job_id AND c.cc = p.control_code
                    WHERE (COALESCE(p.estado,'') = ANY(%s)
                           -- Lo despachado hace poco entra igual: tarde para corregirlo,
                           -- a tiempo para saberlo. Ver ESTADOS_RECIEN_IDO.
                           OR (COALESCE(p.estado,'') = ANY(%s)
                               AND COALESCE(p.proj_ship_date, p.ultima_mod::date, p.order_date)
                                   >= CURRENT_DATE - %s))
                      AND p.job_name !~* %s AND p.asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)
                      AND (c.cc IS NULL
                           OR (p.ultima_mod IS NOT NULL AND c.ultima_mod IS NOT NULL
                               -- O LA MARCA AVANZÓ, O aSa LO MARCÓ EL MISMO DÍA EN QUE SE
                               -- REVISÓ (29-oct). `LastModified` de aSa trae sólo la fecha
                               -- —medido: todas las horas son 00:00—, así que un código
                               -- revisado a las 06:00 y retocado esa tarde conserva la
                               -- misma marca y con un `>` pelado no volvía a mirarse NUNCA.
                               -- Con esto entra una vez más al día siguiente, cuando ya
                               -- nadie lo toca, y después sale solo: al re-revisarlo,
                               -- `revisado_el` queda más nuevo que `ultima_mod`.
                               AND (p.ultima_mod > c.ultima_mod
                                    OR p.ultima_mod::date >= c.revisado_el::date)))""" + mov + """
                    GROUP BY p.asa_job_id, p.control_code
                    ORDER BY MAX(p.order_date) DESC NULLS LAST
                    """ + ("LIMIT %s" if limite else ""),
                (_estados(tarde), list(ESTADOS_RECIEN_IDO), DIAS_RECIEN_IDO,
                 PATRON_OBRAS_FUERA) + arg + ((limite,) if limite else ()))
            return [{"job": r[0], "cc": r[1], "obra": r[2]} for r in cur.fetchall()]


def barrido_automatico(lanzado_por: str = "reloj") -> dict:
    """Revisa lo que haya cambiado, con tope de códigos y de minutos. La llama el reloj."""
    inicio = time.time()
    cola = pendientes(TOPE_AUTO)
    if not cola:
        return {"ccs": 0, "senales": 0, "motivo": "nada pendiente"}
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO chequeo_revisiones (id_proyecto, obra, lanzada_por)
                   VALUES (%s,%s,%s) RETURNING id""",
                ("(varias)" if len({c["job"] for c in cola}) > 1 else cola[0]["job"],
                 "Revisión automática", lanzado_por))
            rid = cur.fetchone()[0]
    hechos = nuevas = 0
    cortada = None
    for i, c in enumerate(cola):
        if (time.time() - inicio) / 60.0 >= MINUTOS_AUTO:
            cortada = "Se cortó por el tope de %g minutos: quedaban %d códigos." % (
                MINUTOS_AUTO, len(cola) - i)
            break
        try:
            r = revisar_cc(RevisarCc(job=c["job"], cc=c["cc"], revision=rid),
                           {"email": lanzado_por, "rol_interno": "reloj"})
            hechos += 1
            nuevas += r.get("nuevas", 0)
        except Exception as e:          # noqa: BLE001 — un código no puede botar el barrido
            log.warning("Revisión automática: %s falló (%s)", c["cc"], e, exc_info=True)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE chequeo_revisiones SET terminada = now(), nota = %s WHERE id = %s",
                        (cortada, rid))
    return {"revision": rid, "ccs": hechos, "senales": nuevas,
            "motivo": cortada or "terminó la cola"}


@router.get("/chequeos/pendientes")
def cuantos_pendientes(limite: int = 0, tarde: bool = False,
                       user=Depends(get_current_user)):
    """Qué códigos esperan revisión: los que nunca se miraron y los que cambiaron en aSa.

    Devuelve la CUENTA y, si se pide un límite, la cola. Con eso la pantalla puede ofrecer
    «revisar lo pendiente» y recorrerlo de a uno, igual que cuando se elige una obra. NO
    hay un endpoint que haga el barrido entero de una: serían quince minutos colgado de un
    request, y el navegador —o Render— lo cortan antes. El barrido largo corre en el reloj,
    que no tiene a nadie esperando del otro lado."""
    _puede_ver(user)
    cola = pendientes(limite or 0, tarde=tarde)
    total = len(cola) if not limite else len(pendientes(0, tarde=tarde))
    return {"pendientes": total, "obras": len({c["job"] for c in cola}),
            "cola": cola if limite else [], "tope": TOPE_AUTO, "minutos": MINUTOS_AUTO}


class RevisionPendientes(BaseModel):
    limite: int = TOPE_AUTO
    tarde: bool = False


@router.post("/chequeos/revision-pendientes")
def abrir_revision_pendientes(body: RevisionPendientes, user=Depends(get_current_user)):
    """Abre el registro de una revisión de lo pendiente, y devuelve la cola. La pantalla la
    recorre de a uno, como la de una obra."""
    _puede_auditar(user)
    email = user.get("email", "?")
    cola = pendientes(max(1, min(body.limite or TOPE_AUTO, 2000)), tarde=body.tarde)
    if not cola:
        raise HTTPException(status_code=400, detail="No hay códigos pendientes de revisar.")
    # CUÁNTOS HAY EN TOTAL, aparte de cuántos se llevan. Si la cola se recortó al tope, la
    # pantalla tiene que saberlo para dejarlo escrito: una revisión que se cortó y parece
    # completa es peor que no tenerla. El usuario lo vio en carne propia: su «tanda de
    # inicio oficial» quedó partida en dos sin que nada lo dijera.
    total = len(pendientes(0, tarde=body.tarde))
    jobs = {c["job"] for c in cola}
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO chequeo_revisiones (id_proyecto, obra, lanzada_por)
                   VALUES (%s,%s,%s) RETURNING id""",
                ("(varias)" if len(jobs) > 1 else cola[0]["job"],
                 "Pendientes · %d obra(s)" % len(jobs), email))
            rid = cur.fetchone()[0]
    audit(email, "chequeo_revision", "pendientes · %d codigos · %d obras" % (len(cola), len(jobs)),
          "chequeo", str(rid))
    return {"revision": rid, "ccs": cola, "obras": len(jobs), "total": total}


# ══════ LA TAREA DEL CUBICADOR (13-oct) ══════
#
# «Hay que corregirla» le llegaba al cubicador como un aviso en la campana, y nada más: no
# tenía dónde ver sus barras ni cómo cerrarlas. El usuario lo dijo: «debiera enviarse
# como tarea al cubicador y que tenga una forma de hacerle seguimiento y modificar; por
# último se hace el check automático que valide esa modificación». Son estos dos
# endpoints: lo mío, y comprobar.

@router.get("/chequeos/mios")
def mios(user=Depends(get_current_user)):
    """Las señales que ME marcaron para corregir: las de los códigos que yo cubiqué. El
    `cubico` de la señal es el login de aSa; se resuelve con la misma regla que las
    auditorías (`alias_cubicador`), así que llega a quien corresponde aunque el login no
    se parezca al correo.

    LO MÍO ES LO QUE ESTÁ ABIERTO O DECLARADO, no un estado aparte. Esto filtraba por
    'corregir', que era el paso de ASIGNAR —el usuario lo eliminó: la señal nace con dueño—
    y desde la migración 146 ya no existe ninguna fila así, con lo que la caja salía
    siempre vacía."""
    _puede_ver(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            quien = alias_cubicador(cur, user.get("email", "?"))
            cur.execute(
                "SELECT " + _COLS_SENAL + """ FROM chequeo_senales s
                  WHERE s.estado IN ('abierta', 'declarada')
                    AND TRIM(COALESCE(s.cubico, '')) = ANY(%s)
                  ORDER BY s.visto_primero DESC, s.obra, s.cc, s.ref""", (quien,))
            filas = [_fila_senal(r) for r in cur.fetchall()]
    return {"senales": filas, "n": len(filas),
            "reglas": {r["codigo"]: {"nombre": r["nombre"], "porque": r["porque"]} for r in REGLAS}}


@router.post("/chequeos/senal/{senal_id}/comprobar")
def comprobar_senal(senal_id: int, user=Depends(get_current_user)):
    """EL CHECK AUTOMÁTICO, A UN CLIC. Vuelve a leer en aSa el código de esta señal —en
    vivo, no del espejo— y corre las reglas de nuevo. Si la señal ya no salta, `revisar_cc`
    la deja CORREGIDA (es la misma lógica de siempre, no otra); si salta igual, se devuelve
    lo que mide hoy para que el cubicador vea qué falta.

    Lo puede pedir el cubicador desde «mis chequeos» y el auditor desde la bandeja: la
    comprobación es del sistema, no de una persona, así que da lo mismo quién la gatille."""
    _puede_ver(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id_proyecto, cc, estado FROM chequeo_senales WHERE id = %s", (senal_id,))
            fila = cur.fetchone()
    if not fila:
        raise HTTPException(status_code=404, detail="Esa señal no existe.")
    job, cc, estado_antes = fila
    if estado_antes == "corregida":
        return {"id": senal_id, "estado": "corregida", "cc": cc, "ya_estaba": True}
    r = revisar_cc(RevisarCc(job=job, cc=cc), user)
    if r.get("error"):
        raise HTTPException(status_code=502, detail="aSa no respondió por el código %s: %s" % (cc, r["error"]))
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT estado, detalle, nota FROM chequeo_senales WHERE id = %s", (senal_id,))
            estado, detalle, nota = cur.fetchone()
    audit(user.get("email", "?"), "chequeo_comprobar", "%s · señal %s: %s -> %s" % (cc, senal_id, estado_antes, estado),
          "chequeo", str(senal_id))
    return {"id": senal_id, "estado": estado, "cc": cc, "job": job,
            "texto": (detalle or {}).get("texto") if estado != "corregida" else None,
            "barras": r.get("barras", 0), "corregidas_en_el_codigo": r.get("corregidas", 0)}


# ══════ LOS HALLAZGOS SE AGRUPAN POR CUBICADOR (13-oct) ══════
#
# Lo decidió el usuario: «mejor agrupamos de una por cubicador; al presionar se abre un
# modal que resume ordenadamente todas las barras con problemas. Eso me permite generar una
# acción por cubicador, y se envía todo listo».
#
# Y es lo correcto: una señal suelta no es accionable —nadie corrige UNA barra— pero «estas
# 47 barras tuyas, en estos 9 códigos» sí es un encargo. La lista de 540 filas servía para
# mirar; ésta sirve para repartir trabajo.

# ══════ EL CICLO DE UN HALLAZGO ══════
#
#   Abierta ──[declarar]──> Corregida (declarada) ──[verificar en aSa]──> Verificada ✓
#       │                         └──────── sigue igual ────────> vuelve a Abierta
#       └──[no aplica + justificación]──> No aplica –
#
# ISO 9001 §10.2 separa la CORRECCIÓN de la VERIFICACIÓN de su eficacia, y acá son dos
# actos de dos actores: la corrección la declara una persona, la eficacia la comprueba el
# sistema leyendo aSa. Que alguien pudiera marcar «verificada» sería firmar su propia tarea.
#
# TODO LO RESUELTO DICE «RESUELTO» (20-oct), igual que en la auditoría: lo que dijo quien lo
# hizo. Que aSa lo haya confirmado al cerrar es un dato que se agrega, no otro estado.
ESTADO_TXT = {"abierta": "Abierta", "declarada": "Resuelto",
              "corregida": "Resuelto · aSa lo confirmó", "aceptada": "No aplica",
              "corregir": "Resuelto"}
# Los motivos por los que un hallazgo NO aplica. El usuario acotó cuándo es legítimo, y
# categorizarlo permite leer lo que el texto libre esconde: si muchos marcan «la regla no
# aplica a esta figura», el problema está en la REGLA.
MOTIVOS_NO_APLICA = {
    "figura": "La regla no aplica a esta figura",
    "produccion": "Confirmado con producción: debe ir así",
    "cliente": "Lo pide el cliente y no hay otra forma",
    "otro": "Otro (explicar)",
}


class DeclararBody(BaseModel):
    """Lo que declara quien corrigió, o quien deja un hallazgo sin efecto."""
    ids: List[int]
    estado: str                        # declarada | aceptada | abierta
    motivo_tipo: Optional[str] = None  # sólo para 'aceptada'
    nota: Optional[str] = None
    # «Y TODAS LAS IGUALES DE LA OBRA». Sólo para «no aplica», y es lo que hace que esto
    # se siga usando a la semana: una figura que la regla marca siempre sale decenas de
    # veces en la misma obra, y explicar treinta veces lo mismo es como no tenerlo.
    patron: bool = False


@router.put("/chequeos/declarar")
def declarar(body: DeclararBody, user=Depends(get_current_user)):
    """EL RESPONSABLE DECLARA: «ya la corregí» o «esto no aplica, por esto».

    Quién puede: quien cubicó el código, o administración. El resto no: un hallazgo es de
    quien lo hizo, y marcar lo ajeno dejaría el registro sin dueño.

    «No aplica» exige motivo Y explicación, y queda firmado. El usuario fue explícito en
    que sólo se justifica con una confirmación de producción o del cliente, o cuando la
    regla no aplica a esa figura: si se usa mal, el error salta en producción y el registro
    dice quién lo dejó pasar."""
    _puede_ver(user)
    email = user.get("email", "?")
    nota = _nota_de_la_declaracion(body)
    ids = list(dict.fromkeys(body.ids or []))
    if not ids:
        raise HTTPException(status_code=400, detail="No marcaste ninguna barra.")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT id, cubico, cc, ref FROM chequeo_senales
                            WHERE id = ANY(%s) AND estado <> 'corregida'""", (ids,))
            filas = cur.fetchall()
            if not filas:
                raise HTTPException(status_code=400,
                                    detail="Esas barras ya están verificadas: no hay nada que declarar.")
            # CUALQUIER CUBICADOR PUEDE RESOLVER LO AJENO, CON AVISO (21-oct). Antes un 403;
            # el usuario: «a veces un cubicador no está disponible y otro debe resolver…
            # cualquier cubicador puede resolver pero debe dar aviso». Quién lo hizo queda
            # en la señal (`declarada_por` / `resuelto_por`); al dueño se le avisa abajo.
            mios = set(alias_cubicador(cur, email))
            ajenas = _ajenas_por_dueno(filas, mios)
            ids = [f[0] for f in filas]
            if body.patron and body.estado == "aceptada":
                ids = _ids_con_las_del_patron(cur, ids, user, mios)
            _avisar_a_los_duenos(email, body.estado, filas, ajenas, nota)
            _escribir_declaracion(cur, body, ids, email, nota)
    audit(email, "chequeo_declarar", "%d barra(s) -> %s%s"
          % (len(ids), body.estado, (" (%s)" % body.motivo_tipo) if body.motivo_tipo else ""),
          "chequeo", "lote")
    return {"ok": True, "afectadas": len(ids), "estado": body.estado}


def _nota_de_la_declaracion(body: DeclararBody) -> str:
    """Valida lo que llegó y devuelve la nota. «No aplica» exige explicación."""
    if body.estado not in ("declarada", "aceptada", "abierta"):
        raise HTTPException(status_code=422, detail="Estado no válido.")
    nota = (body.nota or "").strip()
    if body.estado == "aceptada":
        # La categoría dejó de pedirse en pantalla (29-oct: «basta el comentario»); si
        # llega, tiene que ser una de las conocidas. Lo que se exige es la explicación.
        if body.motivo_tipo and body.motivo_tipo not in MOTIVOS_NO_APLICA:
            raise HTTPException(status_code=400, detail="Elige por qué no aplica.")
        if len(nota) < 10:
            raise HTTPException(
                status_code=400,
                detail="Explica por qué no aplica: lo va a leer quien audita y queda en el registro.")
    return nota


def _ajenas_por_dueno(filas: list, mios: set) -> dict:
    """Cuántas de las señales son de otro cubicador, por dueño."""
    ajenas = {}
    for f in filas:
        q = (f[1] or "").strip()
        if q and q not in mios:
            ajenas[q] = ajenas.get(q, 0) + 1
    return ajenas


def _ids_con_las_del_patron(cur, ids: list, user: dict, mios: set) -> list:
    """«Y TODAS LAS IGUALES»: se suman las señales de la misma obra con la misma regla y la
    misma firma —la figura que la regla marca siempre— que todavía están abiertas. Las ya
    resueltas no se tocan: cada una tiene su firma y su motivo, y reescribirlas borraría lo
    que alguien decidió antes."""
    cur.execute(
        """SELECT s.id FROM chequeo_senales s
             JOIN chequeo_senales o ON o.id_proyecto = s.id_proyecto
                                   AND o.regla = s.regla
                                   AND o.firma_patron = s.firma_patron
            WHERE o.id = ANY(%s) AND s.estado IN ('abierta', 'declarada')""",
        (ids,))
    del_patron = [r[0] for r in cur.fetchall()]
    if user.get("role") not in ROLES_ADMINISTRAN and del_patron:
        # Las del patrón que cubicó otra persona no entran: un hallazgo es de
        # quien lo hizo, y acá se estaría resolviendo lo ajeno sin pedirlo.
        cur.execute(
            """SELECT id FROM chequeo_senales
                WHERE id = ANY(%s) AND TRIM(COALESCE(cubico, '')) = ANY(%s)""",
            (del_patron, list(mios)))
        del_patron = [r[0] for r in cur.fetchall()]
    return sorted(set(ids) | set(del_patron))


def _avisar_a_los_duenos(email: str, estado: str, filas: list, ajenas: dict, nota: str) -> None:
    """El aviso al dueño: una vez por persona, con cuántas, en qué códigos y qué se hizo."""
    verbo = {"declarada": "marcó resueltas", "aceptada": "dejó sin efecto",
             "abierta": "volvió a abrir"}[estado]
    for q, k in ajenas.items():
        _avisar(q, "Revisión de barras: %s %s %d barra(s) tuyas (%s). %s"
                   % (email.split("@")[0], verbo, k,
                      ", ".join(sorted({(f[2] or "") for f in filas if (f[1] or "").strip() == q})[:4]),
                      nota[:100]))


def _escribir_declaracion(cur, body: DeclararBody, ids: list, email: str, nota: str) -> None:
    if body.estado == "declarada":
        cur.execute(
            """UPDATE chequeo_senales
                  SET estado = 'declarada', declarada_por = %s, declarada_el = now(),
                      nota = NULLIF(%s, ''), motivo_tipo = NULL
                WHERE id = ANY(%s)""", (email, nota, ids))
    elif body.estado == "aceptada":
        cur.execute(
            """UPDATE chequeo_senales
                  SET estado = 'aceptada', resuelto_por = %s, resuelto_el = now(),
                      nota = %s, motivo_tipo = %s
                WHERE id = ANY(%s)""", (email, nota, body.motivo_tipo, ids))
    else:
        cur.execute(
            """UPDATE chequeo_senales
                  SET estado = 'abierta', declarada_por = NULL, declarada_el = NULL,
                      resuelto_por = NULL, resuelto_el = NULL, nota = NULL, motivo_tipo = NULL
                WHERE id = ANY(%s)""", (ids,))


class ConsultaBody(BaseModel):
    ids: List[int]
    en_consulta: bool = True


@router.put("/chequeos/consulta")
def consulta(body: ConsultaBody, user=Depends(get_current_user)):
    """«EN CONSULTA» (23-nov). El usuario: «pintará la línea en rojo y dejará una nota de
    En Consulta. Trazará también la fecha desde que se marcó hasta que se resolvió».

    Es la barra que no se puede resolver todavía porque se preguntó algo. NO es un estado:
    es una marca sobre la ABIERTA, que sigue por resolver y cuenta así en los totales, en
    el pie del código y en el cierre. Se guarda desde cuándo y quién; el fin es la fecha en
    que se resuelve, que ya se guarda (`declarada_el`, o `resuelto_el` en «no aplica» y en
    lo que aSa confirma solo). Por eso la marca NO se borra al resolver, y «Deshacer» la
    devuelve a «en consulta» con su fecha de inicio.

    Quitarla (`en_consulta: false`) es para la marca puesta por error: borra la fecha."""
    _puede_ver(user)
    email = user.get("email", "?")
    ids = list(dict.fromkeys(body.ids or []))
    if not ids:
        raise HTTPException(status_code=400, detail="No marcaste ninguna barra.")
    with get_conn() as conn:
        with conn.cursor() as cur:
            if body.en_consulta:
                cur.execute(
                    """UPDATE chequeo_senales SET consulta_desde = now(), consulta_por = %s
                        WHERE id = ANY(%s) AND estado = 'abierta' AND consulta_desde IS NULL
                    RETURNING id""", (email, ids))
            else:
                cur.execute(
                    """UPDATE chequeo_senales SET consulta_desde = NULL, consulta_por = NULL
                        WHERE id = ANY(%s) AND estado = 'abierta' AND consulta_desde IS NOT NULL
                    RETURNING id""", (ids,))
            hechas = len(cur.fetchall())
    if not hechas:
        raise HTTPException(status_code=400,
                            detail="Sólo una barra abierta se pone en consulta o se saca de ella.")
    audit(email, "chequeo_consulta", "%d barra(s) -> %s"
          % (hechas, "en consulta" if body.en_consulta else "sin consulta"), "chequeo", "lote")
    return {"ok": True, "afectadas": hechas, "en_consulta": body.en_consulta}


# ══════ LAS REVISIONES SON LA UNIDAD ══════

@router.get("/chequeos/revision/{revision_id}")
def detalle_revision(revision_id: int, nivel: str = "barra", user=Depends(get_current_user)):
    """LO QUE ENCONTRÓ UNA REVISIÓN, y en qué va. Todos ven todo acá: el reparto por persona
    es lo que hace falta para saber dónde está parado el trabajo.

    CON `revision_id = 0` SON TODAS. El estado de la pantalla pasó a ser global —se mira
    el total y se filtra eligiendo una revisión—, así que «abrir los hallazgos» sin
    ninguna elegida tiene que poder abrirlos todos. Es la misma consulta sin el filtro."""
    _puede_ver(user)
    todas = revision_id == 0
    with get_conn() as conn:
        with conn.cursor() as cur:
            cab = _cabecera_de_todas(cur) if todas else _cabecera_de_una_revision(cur, revision_id)
            items = _senales_de_la_revision(cur, todas, revision_id, nivel)
            ccs = sorted({(i["job"], i["cc"]) for i in items if i["cc"]})
            _poner_estado_de_los_codigos(cur, items, ccs)
            kg = _kilos_de_los_codigos(cur, ccs)
    por_cub = _avance_por_cubicador(items)
    cab.update({
        "items": len(items),
        # Los mismos nombres que la lista (`revisiones`), para que el bloque de arriba del
        # panel lea igual el total, una revisión o una persona dentro de ella.
        "detectados": len(items),
        "no_aplica": sum(c["no_aplica"] for c in por_cub.values()),
        "viejas": sum(c["viejas"] for c in por_cub.values()),
        "resueltas": sum(c["resueltas"] for c in por_cub.values()),
        "obras": len({i["job"] for i in items}),
        "ccs_con_hallazgo": len(ccs), "kg": kg,
        "por_cubicador": sorted(por_cub.values(), key=lambda c: (c["pct"], -c["n"])),
    })
    return {"revision": cab, "items": items,
            "estados": ESTADO_TXT, "motivos": MOTIVOS_NO_APLICA,
            "reglas": {r["codigo"]: {"nombre": r["nombre"], "porque": r["porque"], "corto": r.get("corto"),
                                     "grupo": r.get("grupo")}
                       for r in (REGLAS_ELEMENTO if _nivel(nivel) == "elemento" else REGLAS)}}


def _cabecera_de_todas(cur) -> dict:
    cur.execute(
        """SELECT COUNT(*), MIN(arrancada), MAX(arrancada),
                  COALESCE(SUM(ccs), 0), COALESCE(SUM(barras), 0)
             FROM chequeo_revisiones""")
    n, desde, hasta, ccs_t, barras_t = cur.fetchone()
    if not n:
        raise HTTPException(status_code=404, detail="Todavía no hay revisiones.")
    return {"id": 0, "job": None, "obra": "%d revisión(es)" % n, "por": None,
            "arrancada": (hasta or desde).isoformat(), "terminada": None,
            "ccs": ccs_t, "ccs_error": 0, "barras": barras_t,
            "nuevas": None, "nota": None, "todas": True}


def _cabecera_de_una_revision(cur, revision_id: int) -> dict:
    cur.execute(
        """SELECT id, id_proyecto, obra, lanzada_por, arrancada, terminada, ccs,
                  ccs_error, barras, senales_nuevas, nota
             FROM chequeo_revisiones WHERE id = %s""", (revision_id,))
    r = cur.fetchone()
    if not r:
        raise HTTPException(status_code=404, detail="Esa revisión no existe.")
    return {"id": r[0], "job": r[1], "obra": r[2], "por": r[3],
            "arrancada": r[4].isoformat(),
            "terminada": r[5].isoformat() if r[5] else None,
            "ccs": r[6], "ccs_error": r[7], "barras": r[8], "nuevas": r[9],
            "nota": r[10], "todas": False}


def _senales_de_la_revision(cur, todas: bool, revision_id: int, nivel: str) -> list:
    cur.execute(
        "SELECT " + _COLS_SENAL + """, s.motivo_tipo, s.declarada_por, s.declarada_el,
                  s.cierre_confirmado_el, s.consulta_desde, s.consulta_por
             FROM chequeo_senales s
            WHERE ((%s AND s.revision_id IS NOT NULL) OR s.revision_id = %s)
              AND s.nivel = %s
            ORDER BY s.obra, s.cc, s.regla, s.ref""", (todas, revision_id, _nivel(nivel)))
    items = []
    for f in cur.fetchall():
        d = _fila_senal(f)
        # `cerrada_el` dice si la barra pasó por el cierre: una «declarada» es
        # alguien diciendo «ya la corregí», y hasta cerrarla nadie lo confirmó.
        d.update({"motivo_tipo": f[20], "declarada_por": f[21],
                  "declarada_el": f[22].isoformat() if f[22] else None,
                  "cerrada_el": f[23].isoformat() if f[23] else None,
                  # «En consulta»: desde cuándo y quién. Sigue ahí al resolverse,
                  # para poder decir cuánto duró (ver /chequeos/consulta).
                  "consulta_desde": f[24].isoformat() if f[24] else None,
                  "consulta_por": f[25]})
        items.append(d)
    return items


def _poner_estado_de_los_codigos(cur, items: list, ccs: list) -> None:
    """SI EL CÓDIGO YA SE FUE, QUE SE VEA (3-nov). Desde que la revisión mira también lo
    despachado hace poco, en la hoja conviven dos cosas distintas: lo que se puede corregir
    y lo que ya salió. Sin decirlo, el cubicador perdería el tiempo buscando en aSa algo que
    ya está en la obra."""
    if not ccs:
        return
    cur.execute(
        """SELECT p.asa_job_id, p.control_code, MAX(COALESCE(p.estado, ''))
             FROM asa_pedidos p
             JOIN unnest(%s::text[], %s::text[]) AS t(job, cc)
               ON t.job = p.asa_job_id AND t.cc = p.control_code
            GROUP BY 1, 2""",
        ([c[0] for c in ccs], [c[1] for c in ccs]))
    est = {(j, c): e for j, c, e in cur.fetchall()}
    for i in items:
        i["cc_estado"] = est.get((i["job"], i["cc"]), "")
        i["cc_ido"] = i["cc_estado"] in ESTADOS_RECIEN_IDO


def _kilos_de_los_codigos(cur, ccs: list) -> float:
    """Los kilos de los códigos tocados: el tamaño de lo que está en juego."""
    if not ccs:
        return 0.0
    # Los pares (job, código) van como dos arrays y se cruzan con `unnest`:
    # psycopg3 no sabe mandar una lista de tuplas a un `IN`.
    cur.execute(
        """SELECT COALESCE(SUM(p.kg), 0)
             FROM asa_pedidos p
             JOIN unnest(%s::text[], %s::text[]) AS t(job, cc)
               ON t.job = p.asa_job_id AND t.cc = p.control_code""",
        ([c[0] for c in ccs], [c[1] for c in ccs]))
    return float(cur.fetchone()[0] or 0)


def _es_vieja(i: dict) -> bool:
    """Abierta hace una semana o más."""
    if i["estado"] != "abierta" or not i.get("visto_primero"):
        return False
    # `visto_primero` es siempre el isoformat() de un timestamp de la base (`_fila_senal`):
    # no hay texto suelto que pueda no leerse.
    vp = datetime.fromisoformat(str(i["visto_primero"]).replace("Z", "+00:00"))
    if vp.tzinfo is None:
        vp = vp.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - vp).days >= 7


def _contar_en_su_cubicador(c: dict, i: dict) -> None:
    """Suma una señal a las cuentas de quien la cubicó."""
    c["n"] += 1
    c["ccs"].add(i["cc"])
    c["obras"].add(i.get("job"))
    if _es_vieja(i):
        c["viejas"] += 1
    if i["estado"] == "corregida":
        c["verificadas"] += 1; c["resueltas"] += 1
    elif i["estado"] == "aceptada":
        # «No aplica» cierra pero NO es resuelto (2-nov): la lista y el total ya lo
        # cuentan aparte; el detalle lo sumaba a las dos y la tarjeta «cerrado» lo
        # contaba dos veces al elegir una revisión (4-nov).
        c["no_aplica"] += 1
    elif i["estado"] in ("declarada", "corregir"):
        # Resuelto es lo que dijo quien lo hizo (20-oct): cuenta como resuelta. Que aSa la
        # haya confirmado es `verificadas`, un dato más, no otro avance.
        c["declaradas"] += 1; c["resueltas"] += 1
    else:
        c["abiertas"] += 1


def _avance_por_cubicador(items: list) -> dict:
    por_cub = {}
    for i in items:
        q = (i["cubico"] or "(sin dato)").strip() or "(sin dato)"
        c = por_cub.setdefault(q, {"cubico": q, "n": 0, "resueltas": 0, "declaradas": 0,
                                   "verificadas": 0, "no_aplica": 0, "abiertas": 0, "ccs": set(),
                                   "obras": set(), "viejas": 0, "cerradas": 0})
        _contar_en_su_cubicador(c, i)
    for c in por_cub.values():
        c["ccs"] = len(c["ccs"])
        c["obras"] = len(c["obras"])
        aplican = c["n"] - c["no_aplica"]
        c["pct"] = round(c["resueltas"] / aplican * 100) if aplican else 0
    return por_cub


@router.get("/chequeos/por-cubicador")
def por_cubicador(user=Depends(get_current_user)):
    """Una fila por cubicador: cuántos hallazgos tiene, en cuántas obras y códigos, cómo se
    reparten por regla y en qué va su corrección.

    El `cubico` es el login de aSa (`Nlopez`, `JHvelasquez`). Se resuelve a correo con la
    misma regla que usan las auditorías para saber a quién se le puede mandar la tarea: los
    que no son usuarios de la plataforma salen igual, marcados, porque sus barras existen y
    alguien las tiene que ver."""
    _puede_ver(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT COALESCE(NULLIF(TRIM(cubico), ''), '(sin dato)') AS quien,
                          COUNT(*) FILTER (WHERE estado = 'abierta'),
                          COUNT(*) FILTER (WHERE estado = 'corregir'),
                          COUNT(*) FILTER (WHERE estado = 'aceptada'),
                          COUNT(*) FILTER (WHERE estado = 'corregida'),
                          COUNT(DISTINCT id_proyecto) FILTER (WHERE estado = ANY(%s)),
                          COUNT(DISTINCT cc) FILTER (WHERE estado = ANY(%s)),
                          MAX(visto_ultimo)
                     FROM chequeo_senales
                    GROUP BY 1""", (list(ABIERTAS), list(ABIERTAS)))
            filas = {r[0]: {"cubico": r[0], "abiertas": r[1], "corregir": r[2], "aceptadas": r[3],
                            "corregidas": r[4], "obras": r[5], "ccs": r[6],
                            "visto_ultimo": r[7].isoformat() if r[7] else None,
                            "por_regla": {}, "email": None}
                     for r in cur.fetchall()}
            cur.execute(
                """SELECT COALESCE(NULLIF(TRIM(cubico), ''), '(sin dato)'), regla, COUNT(*)
                     FROM chequeo_senales WHERE estado = ANY(%s)
                    GROUP BY 1, 2""", (list(ABIERTAS),))
            for quien, regla, n in cur.fetchall():
                if quien in filas:
                    filas[quien]["por_regla"][regla] = n
            for quien, f in filas.items():
                f["email"] = correo_de_login(cur, quien) if quien != "(sin dato)" else None
    lista = sorted(filas.values(), key=lambda f: (-(f["abiertas"] + f["corregir"]), f["cubico"]))
    return {"cubicadores": lista,
            "reglas": {r["codigo"]: r.get("corto") or r["nombre"] for r in REGLAS},
            "total": {"abiertas": sum(f["abiertas"] for f in lista),
                      "corregir": sum(f["corregir"] for f in lista),
                      "corregidas": sum(f["corregidas"] for f in lista),
                      "aceptadas": sum(f["aceptadas"] for f in lista),
                      "cubicadores": len(lista)}}


@router.get("/chequeos/cubicador/{quien}")
def hoja_cubicador(quien: str, estado: str = "", user=Depends(get_current_user)):
    """LA HOJA DE TRABAJO de un cubicador: todas sus barras con problema, ordenadas por obra
    y código, que es como se corrigen —abriendo un código en aSa y arreglando lo de ahí—.
    Se imprime tal cual."""
    _puede_ver(user)
    where, args = ["COALESCE(NULLIF(TRIM(s.cubico), ''), '(sin dato)') = %s"], [quien]
    if estado == "todas":
        pass
    elif estado:
        where.append("s.estado = %s"); args.append(estado)
    else:
        where.append("s.estado = ANY(%s)"); args.append(list(ABIERTAS) + ["corregida"])
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT " + _COLS_SENAL + """ FROM chequeo_senales s
                  WHERE """ + " AND ".join(where) + """
                  ORDER BY s.obra, s.cc, s.regla, s.ref""", tuple(args))
            filas = [_fila_senal(r) for r in cur.fetchall()]
            email = correo_de_login(cur, quien) if quien != "(sin dato)" else None
    # Agrupado por código: es la unidad en la que se trabaja y en la que se comprueba (una
    # llamada a aSa por código, no por barra).
    por_cc, orden = {}, []
    for f in filas:
        k = (f["job"], f["cc"] or "")
        if k not in por_cc:
            por_cc[k] = {"job": f["job"], "cc": f["cc"], "obra": f["obra"], "senales": []}
            orden.append(k)
        por_cc[k]["senales"].append(f)
    grupos = [por_cc[k] for k in orden]
    for g in grupos:
        g["n"] = len(g["senales"])
        g["corregidas"] = sum(1 for s in g["senales"] if s["estado"] == "corregida")
    return {"cubico": quien, "email": email, "grupos": grupos, "senales": filas,
            "n": len(filas), "ccs": len(grupos),
            "corregidas": sum(1 for f in filas if f["estado"] == "corregida"),
            "reglas": {r["codigo"]: {"nombre": r["nombre"], "porque": r["porque"]} for r in REGLAS}}


class ComprobarLoteBody(BaseModel):
    """Las señales marcadas por el cubicador: «éstas ya las corregí, revísalas»."""
    ids: List[int]
    # Tope de CÓDIGOS por llamada. Comprobar cuesta una lectura de aSa por código, no por
    # barra: 47 barras en 9 códigos son 9 lecturas. El tope existe para que una hoja con
    # treinta códigos no deje la pantalla colgada; lo que sobra vuelve en la siguiente.
    # Cero es sin tope: lo usa el cierre, que tiene que leerlo todo o decir que no pudo.
    tope_ccs: int = 12


@router.post("/chequeos/comprobar-lote")
def comprobar_lote(body: ComprobarLoteBody, user=Depends(get_current_user)):
    """COMPRUEBA SÓLO LO MARCADO. Vuelve a leer en aSa los códigos de esas señales y corre
    las reglas con la misma lógica de siempre (`revisar_cc`): la que ya no salta queda
    corregida. Devuelve el estado final de cada id, para pintar verde lo que ya cumple."""
    _puede_ver(user)
    ids = list(dict.fromkeys(body.ids or []))
    if not ids:
        raise HTTPException(status_code=400, detail="No marcaste ninguna barra.")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT DISTINCT id_proyecto, cc FROM chequeo_senales
                    WHERE id = ANY(%s) AND estado <> 'corregida' AND cc IS NOT NULL
                    ORDER BY 1, 2""", (ids,))
            ccs = cur.fetchall()
    tope = len(ccs) if body.tope_ccs == 0 else max(1, min(int(body.tope_ccs), 30))
    hechos, errores = [], []
    for job, cc in ccs[:tope]:
        r = revisar_cc(RevisarCc(job=job, cc=cc), user)
        (errores if r.get("error") else hechos).append(
            {"cc": cc, "error": r.get("error"), "barras": r.get("barras", 0),
             "corregidas": r.get("corregidas", 0)})
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, estado FROM chequeo_senales WHERE id = ANY(%s)", (ids,))
            estados = {r[0]: r[1] for r in cur.fetchall()}
    audit(user.get("email", "?"), "chequeo_comprobar_lote",
          "%d barra(s) en %d código(s): %d corregida(s)"
          % (len(ids), len(hechos), sum(1 for e in estados.values() if e == "corregida")),
          "chequeo", "lote")
    return {"estados": estados, "ccs_revisados": hechos, "errores": errores,
            "faltan_ccs": max(0, len(ccs) - tope),
            "corregidas": sum(1 for i in ids if estados.get(i) == "corregida")}


@router.get("/chequeos/reporte")
def reporte(meses: int = MESES_MOVIMIENTO, tarde: bool = False,
            user=Depends(get_current_user)):
    """EL REPORTE MASIVO, UNA FILA POR OBRA.

    La pantalla de una obra responde «qué arreglo acá». Esto responde otra cosa: dónde está
    concentrado el problema y a quién hay que preguntarle. Por eso va por obra y no por
    barra, trae quién cubicó, y separa lo revisado de lo que falta mirar — una obra con
    cero señales y cero códigos revisados no está limpia, está sin revisar, y leerlas igual
    sería el peor error que puede cometer un reporte así.

    NO ES UN RANKING DE PERSONAS. Las señales las levanta una máquina y buena parte van a
    ser correctas; sumarlas por cubicador sería medir las reglas, no a la gente. El nombre
    está para saber a quién preguntarle."""
    _puede_ver(user)
    meses = max(0, min(int(MESES_MOVIMIENTO if meses is None else meses), 120))
    mov, arg = _filtro_movimiento(meses)
    with get_conn() as conn:
        with conn.cursor() as cur:
            base = _obras_del_reporte(cur, mov, arg, tarde)
            _sumar_los_revisados(cur, base, mov, arg, tarde)
            # CUÁNDO SON ESTOS DATOS: la última carga de aSa que terminó bien. Lo pidió el
            # usuario para el reporte, y es la respuesta a «¿esto está al día?».
            cur.execute("SELECT MAX(fin) FROM asa_sync WHERE ok")
            ultima_carga = cur.fetchone()[0]
            _sumar_las_senales(cur, base)
    filas = sorted(base.values(), key=lambda o: (-o["abiertas"], -(o["ccs"] - o["revisados"])))
    return {"obras": filas, "meses": meses, "tarde": tarde,
            "ultima_carga": ultima_carga.isoformat() if ultima_carga else None,
            "reglas": {r["codigo"]: r.get("corto") or r["nombre"] for r in REGLAS},
            "total": {"obras": len(filas),
                      "ccs": sum(o["ccs"] for o in filas),
                      "revisados": sum(o["revisados"] for o in filas),
                      "barras": sum(o["barras"] for o in filas),
                      "abiertas": sum(o["abiertas"] for o in filas),
                      "corregir": sum(o["corregir"] for o in filas),
                      "corregidas": sum(o["corregidas"] for o in filas)}}


def _obras_del_reporte(cur, mov: str, arg: tuple, tarde: bool) -> dict:
    """Una fila por obra con lo que hay en los pedidos; lo revisado y las señales se suman
    después."""
    cur.execute(
        """SELECT p.asa_job_id, MAX(p.job_name), COUNT(*), SUM(p.kg),
                  STRING_AGG(DISTINCT NULLIF(TRIM(p.detail_person),''), ', '),
                  MAX(p.order_date)
             FROM asa_pedidos p
            WHERE COALESCE(p.estado,'') = ANY(%s)
              AND p.job_name !~* %s AND p.asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)""" + mov + """
            GROUP BY p.asa_job_id""",
        (_estados(tarde), PATRON_OBRAS_FUERA) + arg)
    return {r[0]: {"job": r[0], "obra": r[1], "ccs": r[2], "kg": float(r[3] or 0),
                   "cubico": r[4], "ultimo_pedido": r[5].isoformat() if r[5] else None,
                   "revisados": 0, "barras": 0, "abiertas": 0, "corregir": 0,
                   "aceptadas": 0, "corregidas": 0, "por_regla": {}, "quienes": [],
                   "ultima_revision": None}
            for r in cur.fetchall()}


def _sumar_los_revisados(cur, base: dict, mov: str, arg: tuple, tarde: bool) -> None:
    # «REVISADOS» SE CUENTA SOBRE LOS MISMOS CÓDIGOS QUE «CÓDIGOS» (13-oct). Antes
    # contaba todo lo que alguna vez se revisó de la obra, y un código revisado
    # cuando estaba Open que después pasó a Processed seguía sumando: por eso el
    # reporte decía «16 revisados de 9 (faltan -7)». Un revisado de más no es un
    # error chico: hacía ver completa una obra que no lo estaba.
    cur.execute(
        """SELECT c.id_proyecto, COUNT(*), SUM(c.barras), MAX(c.revisado_el)
             FROM chequeo_codigos c
             JOIN asa_pedidos p ON p.asa_job_id = c.id_proyecto AND p.control_code = c.cc
            WHERE COALESCE(p.estado,'') = ANY(%s)
              AND p.job_name !~* %s AND p.asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)""" + mov + """
            GROUP BY c.id_proyecto""",
        (_estados(tarde), PATRON_OBRAS_FUERA) + arg)
    for job, n, barras, ult in cur.fetchall():
        if job in base:
            base[job].update({"revisados": min(n, base[job]["ccs"]), "barras": int(barras or 0),
                              "ultima_revision": ult.isoformat() if ult else None})


def _sumar_una_senal(o: dict, regla: str, estado: str, n: int, quienes) -> None:
    """Suma a la obra las señales de una regla en un estado."""
    if estado in ABIERTAS:
        o["abiertas"] += n
        o["por_regla"][regla] = o["por_regla"].get(regla, 0) + n
        for q in (quienes or "").split(", "):
            if q and q not in o["quienes"]:
                o["quienes"].append(q)
    if estado == "corregir":
        o["corregir"] += n
    if estado == "aceptada":
        o["aceptadas"] += n
    if estado == "corregida":
        o["corregidas"] += n


def _sumar_las_senales(cur, base: dict) -> None:
    cur.execute(
        """SELECT id_proyecto, regla, estado, COUNT(*),
                  STRING_AGG(DISTINCT cubico, ', ')
             FROM chequeo_senales GROUP BY id_proyecto, regla, estado""")
    for job, regla, estado, n, quienes in cur.fetchall():
        o = base.get(job)
        if o:
            _sumar_una_senal(o, regla, estado, n, quienes)


def _nivel(n) -> str:
    # Dos niveles y nada más: cualquier otra cosa es barra, que es lo que siempre fue.
    return "elemento" if n == "elemento" else "barra"


@router.get("/chequeos/revisiones")
def revisiones(job: str = "", nivel: str = "barra", user=Depends(get_current_user)):
    """El registro de las revisiones: quién, cuándo y qué salió. Se escribe solo."""
    _puede_ver(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            # EL AVANCE DE CADA REVISIÓN, contado sobre SUS señales: una revisión sin
            # resolver no se arrastra a la siguiente —lo pidió el usuario— así que la suya
            # tiene que mostrar que sigue abierta.
            #
            # SE LISTAN LAS QUE ENCONTRARON ALGO (13-nov). El reloj corre todas las noches y
            # casi siempre no encuentra nada: en «Revisión de elementos» 19 de 25 filas eran
            # «sin hallazgos» y tapaban las seis con trabajo. El usuario: «limpia esas
            # revisiones que no tienen nada». NO SE BORRAN: la misma corrida puede tener
            # hallazgos en el otro nivel, y que se revisó y no salió nada también es un
            # dato; se cuentan aparte, abajo, y la pantalla lo dice en el encabezado. El
            # filtro va ANTES del tope de 60: si no, las vacías sacarían de la lista a las
            # que sí tienen algo. Es por lo que la corrida encontró en ESTE nivel, nunca
            # por el filtro de cubicador: con el filtro puesto la fila sigue ahí, en gris.
            cur.execute(
                """SELECT r.id, r.id_proyecto, r.obra, r.lanzada_por, r.arrancada, r.terminada,
                          r.ccs, r.ccs_error, r.barras, r.senales_nuevas, r.senales_vistas,
                          COUNT(s.id),
                          -- RESUELTO ES LO QUE DIJO QUIEN LO HIZO (20-oct), igual que en la
                          -- auditoría: la declarada cuenta como resuelta; que aSa la
                          -- confirme (corregida) es un dato más, no otro estado de avance.
                          COUNT(s.id) FILTER (WHERE s.estado IN ('corregida', 'declarada', 'corregir')),
                          COUNT(s.id) FILTER (WHERE s.estado IN ('declarada', 'corregir')),
                          COUNT(DISTINCT s.cubico) FILTER (WHERE s.cubico IS NOT NULL),
                          -- LO QUE NO APLICA SALE DEL DENOMINADOR (14-oct). El avance se
                          -- medía contra todo lo DETECTADO, incluido lo que alguien ya
                          -- descartó: una revisión no llegaba nunca al cien por ciento
                          -- aunque no quedara nada que hacer. Son dos cosas distintas y
                          -- se dicen las dos: lo que la máquina marcó y lo que aplica.
                          COUNT(s.id) FILTER (WHERE s.estado = 'aceptada'),
                          -- LO QUE ENVEJECE SIN QUE NADIE LO VEA (29-oct): abiertas hace
                          -- más de una semana. Es la tarjeta que reemplaza a «barras
                          -- miradas», que era un dato de la máquina y no del usuario.
                          COUNT(s.id) FILTER (WHERE s.estado = 'abierta'
                                                AND s.visto_primero < now() - interval '7 days'),
                          EXTRACT(YEAR FROM r.arrancada)::int
                     FROM chequeo_revisiones r
                     LEFT JOIN chequeo_senales s ON s.revision_id = r.id AND s.nivel = %s
                    WHERE (%s = '' OR r.id_proyecto = %s)
                    GROUP BY r.id
                   HAVING COUNT(s.id) > 0
                    ORDER BY r.arrancada DESC LIMIT 60""", (_nivel(nivel), job, job))
            filas = cur.fetchall()
            # Las corridas que no encontraron nada en este nivel, por año —la lista se
            # filtra por año y la cuenta tiene que seguirla—, con la fecha de la última:
            # es la prueba de que el reloj sigue corriendo.
            cur.execute(
                """SELECT EXTRACT(YEAR FROM r.arrancada)::int, COUNT(*), MAX(r.arrancada)
                     FROM chequeo_revisiones r
                    WHERE (%s = '' OR r.id_proyecto = %s)
                      AND NOT EXISTS (SELECT 1 FROM chequeo_senales s
                                       WHERE s.revision_id = r.id AND s.nivel = %s)
                    GROUP BY 1 ORDER BY 1 DESC""", (job, job, _nivel(nivel)))
            vacias = [{"anio": a, "n": n, "ultima": u.isoformat() if u else None}
                      for a, n, u in cur.fetchall()]
            porcub = _desglose_de_revisiones_por_cubicador(cur, nivel)
            total = _total_de_las_revisiones(cur, nivel)
    revs = [_fila_de_revision(f, porcub) for f in filas]
    # «Corridas» son TODAS las que se hicieron, hayan encontrado algo o no.
    total["barras"] = sum(r["barras"] or 0 for r in revs)
    total["ccs"] = sum(r["ccs"] or 0 for r in revs)
    total["revisiones"] = len(revs) + sum(v["n"] for v in vacias)
    total["sin_hallazgos"] = vacias
    total["por_cubicador"] = _cubicadores_de_todas(revs)
    return {"revisiones": revs, "total": total}


def _desglose_de_revisiones_por_cubicador(cur, nivel: str) -> dict:
    """EL DESGLOSE POR CUBICADOR, para la matriz: una columna por persona, y las personas
    salen del dato, no de una lista. Si mañana aparece alguien nuevo, su columna aparece
    sola; si un año no tiene hallazgos de alguien, su columna no se dibuja y no mete ruido."""
    cur.execute(
        """SELECT s.revision_id, NULLIF(TRIM(s.cubico), ''),
                  COUNT(*), COUNT(*) FILTER (WHERE s.estado = 'aceptada'),
                  COUNT(*) FILTER (WHERE s.estado IN ('corregida', 'declarada', 'corregir')),
                  COUNT(*) FILTER (WHERE s.estado = 'abierta'
                                     AND s.visto_primero < now() - interval '7 days'),
                  COUNT(DISTINCT s.cc), COUNT(DISTINCT s.id_proyecto),
                  -- CERRADA ES LA QUE PASÓ POR EL CIERRE (2-nov). «Declarada» es
                  -- alguien diciendo «ya lo corregí»: hasta que no se cierra, aSa
                  -- no lo ha confirmado y nadie lo firmó.
                  COUNT(*) FILTER (WHERE (s.estado = 'aceptada' OR s.estado = 'corregida'
                          OR (s.estado IN ('declarada', 'corregir')
                              AND s.cierre_confirmado_el IS NOT NULL)))
             FROM chequeo_senales s
            WHERE s.revision_id IS NOT NULL AND s.nivel = %s
            GROUP BY 1, 2""", (_nivel(nivel),))
    porcub = {}
    for rid, quien, n, nap, res, viejas, ccs_q, obras_q, cerr in cur.fetchall():
        porcub.setdefault(rid, {})[quien or "(sin dato)"] = {
            "n": n, "no_aplica": nap, "resueltos": res, "viejas": viejas,
            "ccs": ccs_q, "obras": obras_q, "cerrados": cerr}
    return porcub


def _total_de_las_revisiones(cur, nivel: str) -> dict:
    """EL TOTAL DE TODAS LAS REVISIONES, calculado acá y no sumando las filas: una
    obra que aparece en dos revisiones es UNA obra, y sumarlas la contaría dos veces. Lo
    mismo el código. Es el bloque de arriba de la pantalla, que mira todo hasta que se
    elige una revisión."""
    cur.execute(
        """SELECT COUNT(*), COUNT(*) FILTER (WHERE s.estado = 'aceptada'),
                  COUNT(*) FILTER (WHERE s.estado IN ('corregida', 'declarada', 'corregir')),
                  COUNT(*) FILTER (WHERE s.estado IN ('declarada', 'corregir')),
                  COUNT(DISTINCT s.id_proyecto), COUNT(DISTINCT (s.id_proyecto, s.cc)),
                  COUNT(*) FILTER (WHERE s.estado = 'abierta'
                                     AND s.visto_primero < now() - interval '7 days'),
                  COUNT(*) FILTER (WHERE (s.estado = 'aceptada' OR s.estado = 'corregida'
                          OR (s.estado IN ('declarada', 'corregir')
                              AND s.cierre_confirmado_el IS NOT NULL)))
             FROM chequeo_senales s
            WHERE s.revision_id IS NOT NULL AND s.nivel = %s""", (_nivel(nivel),))
    t = cur.fetchone() or (0, 0, 0, 0, 0, 0, 0, 0)
    # Los kilos de los códigos que tienen algún hallazgo: es «cuánto acero está en
    # juego», no la suma de las barras marcadas.
    cur.execute(
        """SELECT COALESCE(SUM(p.kg), 0) FROM asa_pedidos p
            WHERE (p.asa_job_id, p.control_code) IN
                  (SELECT DISTINCT s.id_proyecto, s.cc FROM chequeo_senales s
                    WHERE s.revision_id IS NOT NULL AND s.cc <> '' AND s.nivel = %s)""",
        (_nivel(nivel),))
    kg_total = float((cur.fetchone() or [0])[0] or 0)
    return {"detectados": t[0], "no_aplica": t[1], "aplican": t[0] - t[1],
            "resueltas": t[2], "declaradas": t[3],
            "obras": t[4], "ccs_con_hallazgo": t[5], "kg": kg_total, "viejas": t[6],
            "cerradas": t[7],
            "pct": round(t[2] / (t[0] - t[1]) * 100) if (t[0] - t[1]) else None}


def _fila_de_revision(f, porcub: dict) -> dict:
    detectados, resueltos, no_aplica, viejas = f[11], f[12], f[15], f[16]
    cerradas = sum(c.get("cerrados", 0) for c in porcub.get(f[0], {}).values())
    aplican = detectados - no_aplica
    return {"id": f[0], "job": f[1], "obra": f[2], "por": f[3],
            "arrancada": f[4].isoformat(), "terminada": f[5].isoformat() if f[5] else None,
            "ccs": f[6], "ccs_error": f[7], "barras": f[8], "nuevas": f[9],
            "vistas": f[10],
            # `items` se mantiene por lo que ya lo lee; `detectados` es su nombre real.
            "items": detectados, "detectados": detectados, "aplican": aplican,
            "no_aplica": no_aplica,
            "resueltas": resueltos, "declaradas": f[13], "cubicadores": f[14],
            "viejas": viejas, "cerradas": cerradas,
            "anio": f[17], "por_cubicador": porcub.get(f[0], {}),
            "pct": round(resueltos / aplican * 100) if aplican else None}


def _cubicadores_de_todas(revs: list) -> dict:
    """El desglose por persona de TODO, para que los chips de cubicador del bloque de arriba
    valgan sobre todas las revisiones y no sólo sobre la que esté abierta."""
    cubs = {}
    for r in revs:
        for q, c in (r["por_cubicador"] or {}).items():
            a = cubs.setdefault(q, {"n": 0, "no_aplica": 0, "resueltos": 0, "viejas": 0,
                                    "ccs": 0, "obras": 0, "cerrados": 0})
            a["n"] += c["n"]; a["no_aplica"] += c["no_aplica"]; a["resueltos"] += c["resueltos"]
            a["cerrados"] += c.get("cerrados", 0)
            # Códigos y obras se SUMAN entre revisiones: un código que salió en dos
            # revisiones cuenta dos veces acá. Es una aproximación y se dice: el total
            # exacto por persona está en la hoja; arriba sirve para comparar.
            a["viejas"] += c.get("viejas", 0); a["ccs"] += c.get("ccs", 0); a["obras"] += c.get("obras", 0)
    return cubs


# ---------------------------------------------------------------------------
# CC CONFIRMADOS MODIFICADOS (24-nov) — Auditorías › «CC Confirmados Modificados». La
# lógica vive en cc_confirmados.py (sin rutas); acá sólo lo que pide la pantalla.
# ---------------------------------------------------------------------------
class CcResueltoBody(BaseModel):
    resuelto: bool = True


@router.get("/cc-confirmados")
def cc_confirmados_lista(dias: int = 30, user=Depends(get_current_user)):
    """Los códigos confirmados en planta que se editaron después. `dias` = 0 trae todo."""
    _puede_ver(user)
    d = cc_confirmados.listar(max(0, min(int(dias), 3650)))
    d["puede_revisar"] = user.get("role") in ROLES_ADMINISTRAN
    return d


@router.post("/cc-confirmados/{fila_id}/resuelto")
def cc_confirmados_resuelto(fila_id: int, body: CcResueltoBody, user=Depends(get_current_user)):
    """Lo da por resuelto (o lo reabre) quien mira, con un clic. Queda quién y cuándo."""
    _puede_auditar(user)
    email = user.get("email", "")
    r = cc_confirmados.marcar_resuelto(fila_id, body.resuelto, email)
    if r is None:
        raise HTTPException(status_code=404, detail="Ese cambio no existe.")
    audit(email, "cc_confirmado_resuelto" if body.resuelto else "cc_confirmado_reabierto",
          r["cc"], "cc_modificados", str(fila_id))
    return r


def _revisar_cc_confirmados(email: str):
    try:
        cc_confirmados.revisar(lanzado_por=email)
    except Exception as e:
        log.error("CC confirmados: falló la revisión pedida por %s (%s)", email, e)


@router.post("/cc-confirmados/revisar")
def cc_confirmados_revisar(user=Depends(get_current_user)):
    """La revisión ahora, sin esperar el turno del reloj. En segundo plano: con fotos
    pendientes tarda minutos, y la pantalla pregunta hasta que termina."""
    if user.get("role") not in ROLES_ADMINISTRAN:
        raise HTTPException(status_code=403, detail="Sólo administración puede correr la revisión.")
    if cc_confirmados.corriendo():
        return {"lanzada": False, "motivo": "Ya hay una revisión corriendo."}
    threading.Thread(target=_revisar_cc_confirmados, args=(user.get("email", ""),),
                     daemon=True).start()
    return {"lanzada": True}


# ---------------------------------------------------------------------------
# DEEP AUDIT (26-nov, SPECS §16): la auditoría a fondo de una obra. La lógica vive en
# deep_audit.py (sin rutas); acá sólo lo que pide la pantalla.
# ---------------------------------------------------------------------------
class DeepAuditarBody(BaseModel):
    job: str


class DeepValidarBody(BaseModel):
    estado: str
    nota: Optional[str] = None


class DeepUbicarBody(BaseModel):
    job: str
    piso: Optional[str] = None
    ciclo: Optional[str] = None


@router.get("/deep-audit/obras")
def deep_audit_obras(user=Depends(get_current_user)):
    """Las obras de aSa para el campo desplegable."""
    _puede_ver(user)
    from .material import obras
    with get_conn() as conn:
        with conn.cursor() as cur:
            return {"obras": obras(cur), "corriendo": deep_audit.corriendo()}


@router.get("/deep-audit/corridas")
def deep_audit_corridas(job: Optional[str] = None, user=Depends(get_current_user)):
    """Todas las corridas (la lista de entrada) o las de una obra."""
    _puede_ver(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            return {"corridas": deep_audit.corridas(cur, job), "corriendo": deep_audit.corriendo()}


@router.get("/deep-audit/corridas/{audit_id}")
def deep_audit_corrida(audit_id: int, user=Depends(get_current_user)):
    _puede_ver(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            c = deep_audit.corrida(cur, audit_id)
    if not c:
        raise HTTPException(status_code=404, detail="Esa corrida no existe.")
    return c


def _corrida_completa(audit_id: int) -> dict:
    with get_conn() as conn:
        with conn.cursor() as cur:
            c = deep_audit.corrida_completa(cur, audit_id)
    if not c:
        raise HTTPException(status_code=404, detail="Esa corrida no existe.")
    return c


def _descarga(contenido: bytes, tipo: str, nombre: str, adjunto: bool) -> Response:
    """El nombre en ASCII (la cabecera es Latin-1) y, completo, en filename* (RFC 5987)."""
    from urllib.parse import quote
    plano = nombre.encode("ascii", "replace").decode("ascii").replace('"', "'")
    return Response(content=contenido, media_type=tipo, headers={"Content-Disposition": '%s; filename="%s"; filename*=UTF-8\'\'%s'
                                                                 % ("attachment" if adjunto else "inline", plano, quote(nombre))})


@router.get("/deep-audit/corridas/{audit_id}/excel")
def deep_audit_excel_corrida(audit_id: int, user=Depends(get_current_user)):
    """El Excel de la corrida (el mismo libro del script), con la validación de cada hallazgo."""
    import io
    from . import deep_audit_excel
    _puede_ver(user)
    c = _corrida_completa(audit_id)
    buf = io.BytesIO()
    deep_audit_excel.libro(c).save(buf)
    return _descarga(buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                     deep_audit_excel.nombre_archivo(c["obra"], c["creado_el"][:10], c["id"]), True)


@router.get("/deep-audit/corridas/{audit_id}/pdf")
def deep_audit_pdf_corrida(audit_id: int, user=Depends(get_current_user)):
    """El informe de cierre: los hallazgos confirmados de la corrida (fase 3)."""
    from .deep_audit_pdf import InformeCierre
    _puede_ver(user)
    c = _corrida_completa(audit_id)
    audit(user.get("email", "?"), "deep_audit_pdf", c["obra"], "deep_audit", str(audit_id))
    return _descarga(InformeCierre(c).build(), "application/pdf", "Informe de cierre DA-%s.pdf" % audit_id, False)


@router.post("/deep-audit/auditar")
def deep_audit_auditar(body: DeepAuditarBody, user=Depends(get_current_user)):
    """Una corrida nueva, en segundo plano: son decenas de consultas a aSa (uno o dos minutos).
    La pantalla pregunta hasta que aparece."""
    _puede_auditar(user)
    if deep_audit.corriendo():
        return {"lanzada": False, "motivo": "Ya hay una auditoría corriendo."}
    email = user.get("email", "")
    threading.Thread(target=deep_audit.correr, args=(body.job.strip(), email), daemon=True).start()
    audit(email, "deep_audit_lanzada", body.job, "deep_audit", body.job)
    return {"lanzada": True}


@router.post("/deep-audit/hallazgos/{hallazgo_id}")
def deep_audit_validar(hallazgo_id: int, body: DeepValidarBody, user=Depends(get_current_user)):
    """Confirmar o descartar un hallazgo (o volverlo a pendiente). Queda quién y cuándo."""
    _puede_auditar(user)
    email = user.get("email", "")
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                r = deep_audit.validar(cur, hallazgo_id, body.estado, body.nota, email)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not r:
        raise HTTPException(status_code=404, detail="Ese hallazgo no existe.")
    audit(email, "deep_audit_" + body.estado, "", "deep_audit_hallazgo", str(hallazgo_id))
    return r


@router.post("/deep-audit/cc/{cc}/ubicacion")
def deep_audit_ubicar(cc: str, body: DeepUbicarBody, user=Depends(get_current_user)):
    """Reubicar un CC a mano en el edificio (§16.5); sin piso ni ciclo vuelve a lo que dice su nombre."""
    _puede_auditar(user)
    email = user.get("email", "")
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                r = deep_audit.reubicar(cur, cc.strip(), body.job.strip(), body.piso, body.ciclo, email)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    audit(email, "deep_audit_reubicar", "%s → %s %s" % (cc, body.piso or "su nombre", body.ciclo or ""), "deep_audit_cc", cc)
    return r


@router.get("/deep-audit/cc/{cc}/barras")
def deep_audit_barras(cc: str, user=Depends(get_current_user)):
    """Las barras de un CC (aSa en vivo) con su marca contra el modelo de A Detailer."""
    _puede_ver(user)
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                return {"barras": deep_audit.barras_de_cc(cur, cc)}
    except AsaError as e:
        raise HTTPException(status_code=502, detail="aSa no respondió: %s" % e)
