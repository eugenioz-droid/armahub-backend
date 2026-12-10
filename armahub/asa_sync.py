"""
SINCRONIZACIÓN DE aSa AL ESPEJO (29-sep).

QUÉ HACE. Trae de aSa las obras y los pedidos y los guarda en `asa_obras` y `asa_pedidos`.
Nada más: no expone endpoints ni sabe de usuarios. Existe como módulo aparte justamente
para eso — lo llaman DOS clientes muy distintos y ninguno debería depender del otro:

  · los endpoints de `programacion.py`, cuando el usuario aprieta «Traer de aSa»;
  · el reloj de `asa_scheduler.py`, tres veces al día, sin nadie mirando.

LA REGLA QUE ORDENA TODO: la primera carga es grande, las siguientes son minúsculas.
`sincronizar_pedidos(anio)` trae un año completo — se usa una vez por año, al poblar.
`sincronizar_incremental()` trae sólo lo que cambió desde la última corrida buena, que en
un día normal son decenas de filas. Es lo que hace viable refrescar tres veces al día sin
molestar a aSa.

Catálogo de campos y endpoints de aSa: docs/asa_campos.md
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from . import asa
from .db import get_conn

log = logging.getLogger("armahub.asa_sync")

# ── Obras ─────────────────────────────────────────────────────────────────────
# Nombres posibles de cada dato. aSa no siempre llama igual al mismo campo entre
# endpoints, así que se acepta el primero que aparezca en vez de adivinar uno solo.
CAMPOS_OBRA = {
    "asa_job_id": ("JobID", "JobId", "Job", "ID", "Id"),
    "job_key":    ("JobKey", "JobKeyID"),
    "nombre":     ("JobName", "Name", "Descr", "Description"),
    "cliente":    ("CustomerName", "Customer", "BusPartnerName"),
    "descripcion": ("DetailingLocName", "Descr", "Description", "JobDescr"),
    "estado":     ("JobStatusDescr", "JobStatusID", "Status", "JobStatus", "StatusID"),
}

# Los ÚNICOS campos que se le piden a aSa para las obras. No es una optimización:
# getJobData devuelve 131 columnas, y entre ellas van PrimaryContactFirstName,
# PrimaryPhoneDetail, PrimaryEmailDetail y nueve líneas de dirección. Con el $select esos
# datos NUNCA SALEN DE aSa — no es que los protejamos después, es que no los pedimos.
SELECT_OBRAS = ["JobID", "JobKey", "JobName", "CustomerName",
                "JobStatusID", "JobStatusDescr", "DetailingLocName", "LastModified"]

# Se traen TODAS las obras (677: 376 abiertas, 278 finalizadas, 23 inactivas). Filtrar por
# abiertas impediría programar sobre una obra que aSa ya dio por terminada, y 677 filas no
# le hacen nada a Postgres. Este filtro queda por si conviene una corrida corta.
FILTRO_SOLO_ABIERTAS = "JobStatusID eq 'O'"

# ── Pedidos ───────────────────────────────────────────────────────────────────
# Las dimensiones por las que aSa agrupa. Todo lo que el reporte muestra o filtra tiene que
# estar acá, porque `$apply` sólo devuelve lo que se le pide agrupar.
# `LastModified` es lo más cercano que tiene aSa a «cuándo se dejó de cubicar»: no existe
# una fecha de cubicación terminada en ninguno de sus endpoints. Agregarlo al groupby NO
# parte los códigos (medido: 1.138 filas antes y después), porque es del pedido.
DIMS_PEDIDOS = ["ControlCode", "JobID", "JobName", "Descr", "DetailPerson",
                "OrderDate", "PromisedDeliveryDate", "Status", "LastModified"]

# Cuántos días hacia atrás mira el incremental si nunca hubo una corrida buena, y cuánto se
# solapa con la anterior.
#
# EL SOLAPE ES DE DÍAS Y NO DE MINUTOS, Y ESO NO ES UN DETALLE (28-oct). `LastModified` de
# aSa trae SÓLO LA FECHA: todo lo modificado hoy llega marcado «hoy a las 00:00». Con un
# corte a la hora exacta —«el fin de la corrida anterior menos 30 minutos»— pasaba esto:
#
#   · las corridas de las 14:00 y las 17:00 pedían «LastModified ≥ hoy 08:30» y traían CERO
#     filas siempre, porque todo lo de hoy está marcado a las 00:00;
#   · pero igual avanzaban la marca de agua, así que la corrida del día siguiente pedía
#     «≥ ayer 16:30» y lo modificado ayer (marca ayer 00:00) ya no entraba NUNCA.
#
# Resultado medido el 28-oct: 404 códigos de control de 2026 que nunca llegaron, 2.513.959
# kg. Lo Aguirre mostraba 396.921 kg contra 853.982 en aSa, y así toda la planta.
#
# Con el corte a la MEDIANOCHE de hace SOLAPE_DIAS, cada corrida pide los últimos tres días
# completos. Son decenas de filas y aSa las devuelve en un segundo: repetir lo de ayer sale
# gratis y es lo único que garantiza que no se pierda nada.
DIAS_SIN_HISTORIA = 7
SOLAPE_DIAS = 2


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def _primer(fila: dict, nombres):
    """El primer campo presente y no vacío."""
    for n in nombres:
        v = fila.get(n)
        if v not in (None, ""):
            return v
    return None


def _fecha(valor):
    """aSa manda fechas ISO con hora y zona. Aquí sólo importa el día."""
    if not valor:
        return None
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError:
        return None


def _abrir_bitacora(cur, endpoint: str, lanzado_por: str) -> int:
    cur.execute("INSERT INTO asa_sync (endpoint, lanzado_por) VALUES (%s,%s) RETURNING id",
                (endpoint, lanzado_por))
    return cur.fetchone()[0]


def _cerrar_bitacora(sync_id: int, ok: bool, filas: int = 0, nuevas: int = 0,
                     detalle: Optional[str] = None):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE asa_sync SET fin=now(), ok=%s, filas=%s, nuevas=%s, detalle=%s WHERE id=%s",
                (ok, filas, nuevas, (detalle or "")[:400] or None, sync_id))
        conn.commit()


# ---------------------------------------------------------------------------
# OBRAS
# ---------------------------------------------------------------------------
def sincronizar_obras(lanzado_por: str = "sistema", solo_abiertas: bool = False,
                      endpoint: str = "getJobData") -> dict:
    """Trae las obras al espejo. Devuelve {filas, nuevas}. Lanza asa.AsaError si aSa falla."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            sync_id = _abrir_bitacora(cur, endpoint, lanzado_por)
        conn.commit()

    filas = _consultar_obras(sync_id, endpoint, solo_abiertas)
    valores = [v for v in (_valor_obra(fila, sync_id) for fila in filas) if v is not None]

    # Un solo viaje a la base, no uno por obra: con `execute` en bucle serían 677 idas y
    # vueltas a Supabase. `executemany` de psycopg >=3.1 los manda en modo pipeline.
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM asa_obras")
            antes = cur.fetchone()[0]
            cur.executemany(
                """
                INSERT INTO asa_obras (asa_job_id, job_key, nombre, cliente, descripcion,
                                       estado, visto_el, sync_id)
                VALUES (%s, %s, %s, %s, %s, %s, now(), %s)
                ON CONFLICT (asa_job_id) DO UPDATE
                   SET job_key = EXCLUDED.job_key, nombre = EXCLUDED.nombre,
                       cliente = EXCLUDED.cliente, descripcion = EXCLUDED.descripcion,
                       estado = EXCLUDED.estado, visto_el = now(),
                       sync_id = EXCLUDED.sync_id
                """,
                valores,
            )
            cur.execute("SELECT COUNT(*) FROM asa_obras")
            nuevas = cur.fetchone()[0] - antes
            # El nombre de la obra lo pone aSa: si allá le cambiaron el nombre, acá cambia
            # solo. Va en la misma transacción que el espejo del que sale.
            from armahub.programacion import refrescar_nombres
            renombradas = refrescar_nombres(cur)
        conn.commit()
    _cerrar_bitacora(sync_id, True, len(valores), nuevas)
    return {"filas": len(valores), "nuevas": nuevas, "renombradas": renombradas,
            "endpoint": endpoint}


def _consultar_obras(sync_id, endpoint, solo_abiertas):
    """Las filas del endpoint de obras. Si aSa falla, cierra la bitácora con el error y
    deja pasar el asa.AsaError."""
    es_obras = (endpoint == "getJobData")
    try:
        return asa.consultar_todo(
            endpoint,
            select=SELECT_OBRAS if es_obras else None,
            filtro=(FILTRO_SOLO_ABIERTAS if (solo_abiertas and es_obras) else None),
            maximo=3000 if es_obras else asa.MAX_TOP,
        )
    except asa.AsaError as e:
        _cerrar_bitacora(sync_id, False, detalle=str(e))
        raise


def _valor_obra(fila, sync_id):
    """Los parámetros del INSERT de una obra, o None si la fila no es una obra (no es un
    dict o no trae job)."""
    if not isinstance(fila, dict):
        return None
    job_id = _primer(fila, CAMPOS_OBRA["asa_job_id"])
    if not job_id:
        return None
    return (
        str(job_id)[:120], _job_key(_primer(fila, CAMPOS_OBRA["job_key"])),
        str(_primer(fila, CAMPOS_OBRA["nombre"]) or "")[:250],
        _texto_o_nada(_primer(fila, CAMPOS_OBRA["cliente"])),
        _texto_o_nada(_primer(fila, CAMPOS_OBRA["descripcion"])),
        _texto_o_nada(_primer(fila, CAMPOS_OBRA["estado"])),
        sync_id)


def _job_key(key):
    """El JobKey como entero, o None si no viene o no es un número."""
    try:
        return int(key) if key is not None else None
    except (TypeError, ValueError):
        return None


def _texto_o_nada(valor):
    """El valor como texto; vacío → None."""
    return str(valor or "") or None


# ---------------------------------------------------------------------------
# PEDIDOS
# ---------------------------------------------------------------------------
def _guardar_pedidos(filas, sync_id: int, anio_por_defecto: int) -> dict:
    valores = [v for v in (_valor_pedido(f, sync_id, anio_por_defecto) for f in filas) if v is not None]

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM asa_pedidos")
            antes = cur.fetchone()[0]
            if valores:
                cur.executemany(
                    """
                    -- A LA TABLA, NO A LA VISTA: `asa_pedidos` es la vista de lo vivo y
                    -- Postgres no acepta ON CONFLICT sobre una vista. Acá se escribe todo;
                    -- la vista decide qué se ve (migración 161).
                    INSERT INTO asa_pedidos_todos (control_code, asa_job_id, job_name, descr,
                                             detail_person, order_date, promised_date,
                                             estado, kg, anio, ultima_mod, items, visto_el, sync_id)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, now(), %s)
                    ON CONFLICT (control_code) DO UPDATE
                       SET asa_job_id=EXCLUDED.asa_job_id, job_name=EXCLUDED.job_name,
                           descr=EXCLUDED.descr, detail_person=EXCLUDED.detail_person,
                           order_date=EXCLUDED.order_date, promised_date=EXCLUDED.promised_date,
                           estado=EXCLUDED.estado, kg=EXCLUDED.kg, anio=EXCLUDED.anio,
                           ultima_mod=EXCLUDED.ultima_mod, items=EXCLUDED.items,
                           visto_el=now(), sync_id=EXCLUDED.sync_id,
                           -- SI VUELVE A APARECER, REVIVE. Pasa cuando lo que se dio por
                           -- borrado era en realidad un cambio de fecha o de obra: el dato
                           -- vuelve y se corrige solo, sin que nadie toque nada.
                           eliminado_el = NULL
                    """,
                    valores,
                )
            cur.execute("SELECT COUNT(*) FROM asa_pedidos")
            nuevas = cur.fetchone()[0] - antes
        conn.commit()
    return {"filas": len(valores), "nuevas": nuevas}


def _valor_pedido(f, sync_id, anio_por_defecto):
    """Los parámetros del INSERT de un pedido, o None si no trae código de control (hay
    pedidos sin código de control; no son del reporte)."""
    cc = (f.get("ControlCode") or "").strip()
    if not cc:
        return None
    orden = _fecha(f.get("OrderDate"))
    return (
        cc[:60], _o_nada(f.get("JobID")), str(f.get("JobName") or "")[:250],
        _o_nada(f.get("Descr")), _o_nada(f.get("DetailPerson")),
        orden, _fecha(f.get("PromisedDeliveryDate")),
        _o_nada(f.get("Status")), round(float(f.get("Kgs") or 0), 2),
        orden.year if orden else anio_por_defecto,
        _o_nada(f.get("LastModified")), _items(f.get("Items")), sync_id)


def _items(valor):
    """Los ítems del código (TotalItems sumado por aSa), o None si aSa no los trae."""
    return None if valor is None else int(round(float(valor)))


def _o_nada(valor):
    """El valor tal cual, o None si viene vacío."""
    return valor or None


# Los trozos en que se parte un año cuando aSa no puede con él entero: los cuatro
# trimestres. No es una precaución teórica — medido el 6-oct: pedir 2023, 2024 y 2025
# enteros devuelve «HTTP 500 · An error has occurred» de forma intermitente (la MISMA
# consulta que falla dos veces seguidas funciona a la tercera), mientras que 2021, 2022 y
# 2026 pasan siempre. Es el propio consejo del error de aSa: «hay que acotarla con un
# filtro». Un año en cuatro pedazos es más lento pero termina; medio año no alcanzaba.
TROZOS_ANIO = [("01-01", "03-31"), ("04-01", "06-30"), ("07-01", "09-30"), ("10-01", "12-31")]


# Lo que se suma además de los kilos: los ítems del código (subpestaña «Ítems», 10-dic).
SUMAS_PEDIDOS = [("TotalItems", "Items")]


def _pedir_pedidos(anio: int, desde: str, hasta: str):
    return asa.consultar_agregado(
        "getOrderSummary", DIMS_PEDIDOS, "TotalKgs", alias="Kgs", carga=True,
        extra=SUMAS_PEDIDOS,
        filtro="OrderDate ge %d-%s and OrderDate le %d-%s" % (anio, desde, anio, hasta))


def _marcar_eliminados(anio: int, sync_id: int) -> int:
    """Los códigos del año que esta corrida COMPLETA ya no trajo: los borraron en aSa.

    No se borran acá —aSa no guarda que existieron y nosotros sí podemos—: quedan con
    `eliminado_el` y salen de la vista `asa_pedidos`, así que dejan de sumar kilos en todo
    el sistema sin que ninguna consulta tenga que acordarse de nada.

    SÓLO DESPUÉS DE UNA CARGA COMPLETA DEL AÑO, nunca del incremental: el incremental trae
    lo que cambió, así que «no vino» ahí no significa nada. Y si un código cambió de año o
    de obra en vez de borrarse, la carga del año que le corresponde lo revive sola
    (`eliminado_el = NULL` en el ON CONFLICT)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE asa_pedidos_todos SET eliminado_el = now()
                    WHERE anio = %s AND eliminado_el IS NULL
                      AND sync_id IS DISTINCT FROM %s
                 RETURNING control_code, kg""", (anio, sync_id))
            idos = cur.fetchall()
        conn.commit()
    if idos:
        log.warning("aSa %d: %d código(s) ya no están en aSa (%s kg); quedan como eliminados: %s",
                    anio, len(idos), round(sum(float(r[1] or 0) for r in idos)),
                    ", ".join(r[0] for r in idos[:10]))
    return len(idos)


def sincronizar_pedidos(anio: int, lanzado_por: str = "sistema") -> dict:
    """Trae UN AÑO completo de pedidos, agregados por código de control.

    Un año por llamada, a propósito: `$apply` no pagina —devuelve todo el resultado en una
    respuesta— así que el año es lo único que acota el tamaño. Pedir varios años de una
    sería justo la consulta que atora a aSa.

    Si el año entero no pasa, se pide por TRIMESTRES (ver TROZOS_ANIO) antes de darlo por
    perdido: aSa devuelve 500 de forma intermitente en los años grandes, y el usuario no
    tiene por qué quedarse sin su año porque el servidor de allá tuvo un mal momento."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            sync_id = _abrir_bitacora(cur, "getOrderSummary/%d" % anio, lanzado_por)
        conn.commit()
    partido = False
    try:
        filas = _pedir_pedidos(anio, "01-01", "12-31")
    except asa.AsaError as entero:
        log.warning("aSa no pudo con %d entero (%s); se pide por trimestres.", anio, entero)
        partido = True
        filas, fallos = [], []
        for desde, hasta in TROZOS_ANIO:
            try:
                filas.extend(_pedir_pedidos(anio, desde, hasta))
            except asa.AsaError as trozo:
                fallos.append("%s a %s: %s" % (desde, hasta, trozo))
        if not filas:
            _cerrar_bitacora(sync_id, False, detalle=str(entero))
            raise
        if fallos:
            # Lo que sí vino se guarda igual, pero el año queda marcado como incompleto:
            # un año a medias que se vea como bueno es peor que uno que falló entero.
            r = _guardar_pedidos(filas, sync_id, anio)
            _cerrar_bitacora(sync_id, False, r["filas"], r["nuevas"],
                             detalle="Año incompleto, faltan trozos — " + " · ".join(fallos))
            r["anio"] = anio
            r["incompleto"] = fallos
            return r
    r = _guardar_pedidos(filas, sync_id, anio)
    # El año vino entero: lo que no apareció es que ya no está en aSa.
    r["eliminados"] = _marcar_eliminados(anio, sync_id)
    _cerrar_bitacora(sync_id, True, r["filas"], r["nuevas"],
                     detalle="Pedido por trimestres: aSa no pudo con el año entero." if partido else None)
    r["anio"] = anio
    return r


# ---------------------------------------------------------------------------
# PROGRAMACIÓN DE PLANTA (getScheduling)
# ---------------------------------------------------------------------------
# Lo que de verdad dice cuándo sale un pedido. `PromisedDeliveryDate` es del pedido y no
# siempre se llena; esto es lo que la planta tiene agendado. Viene al mismo grano de
# código de control, así que se guarda en las mismas filas de `asa_pedidos`.
DIMS_PLANTA = ["CtrlCode", "SchedStatusDescr", "ProjFabDate", "ProjShipDate", "ShipID"]


def sincronizar_planta(lanzado_por: str = "sistema") -> dict:
    """Trae la programación de planta ENTERA y la pega sobre los pedidos ya espejados.

    SIN FILTRO DE AÑO, y la razón importa: al filtrar por `ProjShipDate` no venían
    justamente los que no tienen esa fecha —los 3.027 `Unscheduled`—, que son los que hay
    que reconocer como stock. Completo son 26.800 filas en 5,5 s y 4,3 MB: barato.

    Sólo ACTUALIZA: si un código de control no está en `asa_pedidos`, no se inventa una
    fila. La programación describe pedidos, y uno que no vino en getOrderSummary no tiene
    obra, descripción ni kilos — una fila con sólo una fecha no le sirve a nadie."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            sync_id = _abrir_bitacora(cur, "getScheduling", lanzado_por)
        conn.commit()
    try:
        # Agregado por CC igual que los pedidos: un CC puede venir repetido por carga.
        filas = asa.consultar_agregado("getScheduling", DIMS_PLANTA, "TotalWeight",
                                       alias="Kgs")
    except asa.AsaError as e:
        _cerrar_bitacora(sync_id, False, detalle=str(e))
        raise

    valores = []
    for f in filas:
        cc = (f.get("CtrlCode") or "").strip()
        if not cc:
            continue
        valores.append((_fecha(f.get("ProjShipDate")), _fecha(f.get("ProjFabDate")),
                        (f.get("ShipID") or None), (f.get("SchedStatusDescr") or None),
                        cc[:60]))

    with get_conn() as conn:
        with conn.cursor() as cur:
            if valores:
                cur.executemany(
                    """UPDATE asa_pedidos
                          SET proj_ship_date = %s, proj_fab_date = %s, ship_id = %s,
                              sched_estado = %s, planta_vista_el = now()
                        WHERE control_code = %s""",
                    valores,
                )
            cur.execute("SELECT COUNT(*) FROM asa_pedidos WHERE sched_estado IS NOT NULL")
            con_planta = cur.fetchone()[0]
        conn.commit()
    _cerrar_bitacora(sync_id, True, len(valores), 0)
    log.info("aSa planta: %d filas leídas, %d pedidos con programación", len(valores), con_planta)
    return {"filas": len(valores), "con_planta": con_planta}


def _desde_cuando() -> datetime:
    """El corte del incremental: la MEDIANOCHE de hace `SOLAPE_DIAS` desde la última
    sincronización buena.

    A medianoche porque `LastModified` de aSa trae sólo la fecha (ver SOLAPE_DIAS): un
    corte a la hora exacta deja fuera todo lo del propio día, que llega marcado a las
    00:00. Esto se comió 404 códigos de 2026 antes de que alguien lo notara mirando una
    obra que en aSa pesaba el doble."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT MAX(fin) FROM asa_sync
                    WHERE ok AND endpoint LIKE 'getOrderSummary%%' AND fin IS NOT NULL""")
            ultimo = cur.fetchone()[0]
    base = ultimo or (_ahora() - timedelta(days=DIAS_SIN_HISTORIA))
    return (base - timedelta(days=SOLAPE_DIAS)).replace(hour=0, minute=0, second=0, microsecond=0)


def sincronizar_incremental(lanzado_por: str = "sistema") -> dict:
    """Trae SÓLO los pedidos que cambiaron desde la última corrida buena.

    Es lo que hace viable refrescar varias veces al día: en un día normal son decenas de
    filas y tarda segundos, contra los ~10 s por año de la carga completa. El corte sale de
    `LastModified`, que es el campo que aSa actualiza en cada cambio."""
    desde = _desde_cuando()
    corte = desde.strftime("%Y-%m-%dT%H:%M:%SZ")
    with get_conn() as conn:
        with conn.cursor() as cur:
            sync_id = _abrir_bitacora(cur, "getOrderSummary/incremental", lanzado_por)
        conn.commit()
    try:
        filas = asa.consultar_agregado("getOrderSummary", DIMS_PEDIDOS, "TotalKgs",
                                       alias="Kgs", extra=SUMAS_PEDIDOS,
                                       filtro="LastModified ge %s" % corte)
    except asa.AsaError as e:
        _cerrar_bitacora(sync_id, False, detalle=str(e))
        raise
    r = _guardar_pedidos(filas, sync_id, date.today().year)
    _cerrar_bitacora(sync_id, True, r["filas"], r["nuevas"])
    r["desde"] = corte
    log.info("aSa incremental desde %s: %d pedidos, %d nuevos", corte, r["filas"], r["nuevas"])
    # El desglose del consumo, con el MISMO corte. Si falla no tumba lo de arriba: los
    # pedidos ya quedaron guardados y el consumo se pone al día en el turno siguiente.
    try:
        r["consumo"] = sincronizar_consumo_desde(corte, lanzado_por)["filas"]
    except Exception as e:
        log.error("aSa incremental: falló el consumo: %s", e)
    return r


# ---------------------------------------------------------------------------
# CONSUMO: C&D vs BARRAS EN PUNTA (20-nov)
# ---------------------------------------------------------------------------
# getOrderSummary viene al grano código × diámetro × producto, y el producto dice qué es:
# «B HORMIGON 12MM 12M A630-420H» es barra en punta (recta, en largo comercial) y
# «FIERRO A630-420H CYD 12MM» es cortado y doblado. Se espeja ese desglose en
# `asa_consumo` para el sub-tab «Consumo» de aSa Data. Agregado por aSa ($apply): un
# trimestre son ~5.000 filas y llegan en 1-2 s.
DIMS_CONSUMO = ["ControlCode", "Diameter", "ProductDescr"]
_RE_LARGO_BARRA = re.compile(r"MM\s+(\d+(?:[.,]\d+)?)\s*M(?![A-Z])")
_RE_DIAM = re.compile(r"(\d+)")


def clase_producto(descr: str):
    """(clase, largo_m) de un producto de aSa. La barra en punta trae su largo comercial
    en el nombre, después del diámetro: «B HORMIGON 8MM 6M …» → ('barra', 6)."""
    d = (descr or "").upper()
    if d.startswith("B HORMIGON"):
        largos = [m for m in _RE_LARGO_BARRA.findall(d)]
        return "barra", (float(largos[0].replace(",", ".")) if largos else None)
    if "CYD" in d.split():
        return "cyd", None
    return "otro", None


def _guardar_consumo(filas) -> int:
    """Reemplaza el desglose de cada código que vino: se borra lo que tenía y se escribe
    lo nuevo, así un diámetro que se sacó del pedido también se va."""
    por = {}
    for f in filas:
        cc = (f.get("ControlCode") or "").strip()
        if not cc:
            continue
        m = _RE_DIAM.search(str(f.get("Diameter") or ""))
        diam = int(m.group(1)) if m else 0
        prod = (f.get("ProductDescr") or "").strip()[:120]
        clase, largo = clase_producto(prod)
        k = (cc[:60], diam, prod)
        a = por.setdefault(k, [clase, largo, 0.0, 0.0])
        a[2] += float(f.get("Kgs") or 0)
        a[3] += float(f.get("Pcs") or 0)
    if not por:
        return 0
    ccs = sorted({k[0] for k in por})
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM asa_consumo WHERE control_code = ANY(%s)", (ccs,))
            cur.executemany(
                """INSERT INTO asa_consumo (control_code, diametro_mm, producto, clase, largo_m, kg, piezas)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                [(k[0], k[1], k[2], v[0], v[1], round(v[2], 2), round(v[3])) for k, v in por.items()])
        conn.commit()
    return len(por)


def _pedir_consumo(filtro: str):
    return asa.consultar_agregado("getOrderSummary", DIMS_CONSUMO, "TotalKgs", alias="Kgs",
                                  filtro=filtro, carga=True, extra=[("TotalPieces", "Pcs")])


def sincronizar_consumo(anio: int, lanzado_por: str = "sistema") -> dict:
    """El desglose de UN AÑO, siempre por trimestres: cada uno pasa en un par de segundos
    y aSa no se atora (ver TROZOS_ANIO). La bitácora va como «consumo/AAAA», fuera de
    'getOrderSummary%' a propósito: ésa es la que decide el corte del incremental."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            sync_id = _abrir_bitacora(cur, "consumo/%d" % anio, lanzado_por)
        conn.commit()
    n, fallos = 0, []
    for desde, hasta in TROZOS_ANIO:
        try:
            n += _guardar_consumo(_pedir_consumo(
                "OrderDate ge %d-%s and OrderDate le %d-%s" % (anio, desde, anio, hasta)))
        except asa.AsaError as e:
            fallos.append("%s a %s: %s" % (desde, hasta, e))
    _cerrar_bitacora(sync_id, not fallos, n, 0, detalle=" · ".join(fallos) or None)
    if fallos and not n:
        raise asa.AsaError("No se pudo traer el consumo de %d: %s" % (anio, fallos[0]))
    return {"anio": anio, "filas": n, "incompleto": fallos}


def sincronizar_consumo_desde(corte: str, lanzado_por: str = "sistema") -> dict:
    """Lo que cambió desde `corte` (ISO), para el refresco de todos los días."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            sync_id = _abrir_bitacora(cur, "consumo/incremental", lanzado_por)
        conn.commit()
    try:
        n = _guardar_consumo(_pedir_consumo("LastModified ge %s" % corte))
    except asa.AsaError as e:
        _cerrar_bitacora(sync_id, False, detalle=str(e))
        raise
    _cerrar_bitacora(sync_id, True, n, 0)
    return {"filas": n}
