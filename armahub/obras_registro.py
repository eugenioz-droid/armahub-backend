# -*- coding: utf-8 -*-
"""
OBRAS (caluga Obras, 4-dic-2026, SPECS §5) — la lógica, sin HTTP (las rutas: obras_registro_api.py).

La obra se agrega desde aSa y recién ahí se ve su ESTADO GLOBAL: cuánto se cubicó con cada herramienta de
ArmaHub, cuánto hay en aSa y cuánto se ingresó directo en aSa. [Usuario 4-dic: «visualizar el estado global de
la obra. Si tiene cubicación con armascanner, armadetailer, despieces o despieces 3d, y su total subido a aSa
(con la diferencia de lo subido solamente a aSa). Solo vemos lo que vamos agregando»]

QUÉ ES CADA NÚMERO (usuario 4-dic):
  - Por herramienta, las barras de ArmaHub de la obra (todas las obras de ArmaHub que cuelgan de su trabajo de
    aSa), sin borradores:
        ArmaScanner    origen 'csv' subido por ArmaScanner (imports.herramienta)
        A Detailer     origen 'csv' del resto (la importación de siempre)
        Despieces      origen 'manual' (Agregar cubicación)
        Despieces 3D   origen 'enfierrador' (el editor 3D) o 'template'
        Otros          cualquier otro origen (hoy ninguno); suma al total y se muestra si aparece
  - Total en aSa: lo cubicado en aSa, sin cancelados ni eliminados y SIN el gemelo «- BARRAS».
  - Barras: el gemelo «- BARRAS» (código con B al final), al lado del total, nunca dentro.
  - Solo aSa: Total en aSa menos lo de ArmaHub = lo que se ingresó directo en aSa. aSa no guarda de dónde vino
    cada pedido, así que es una resta por obra. Si ArmaHub tiene más que aSa, la diferencia es lo que está en
    ArmaHub y todavía no pasa a aSa («Por pasar a aSa»); Solo aSa queda en 0.

PRODUCCIÓN (usuario 4-dic: «quiero los estados de asa tal cual»): los kg del trabajo en cada estado de aSa (Open,
Processed, Shipped, Incomplete), sin el gemelo «- BARRAS», que va sólo en la ficha. En la ficha, además, la próxima
entrega (la fecha prometida más cercana de lo que no se despachó) y el último despacho.
"""

import threading
import time

FUENTES = (
    ("armascanner", "ArmaScanner"),
    ("armadetailer", "A Detailer"),
    ("despieces", "Despieces"),
    ("despieces_3d", "Despieces 3D"),
)
ESTADOS_ASA = ("Open", "Processed", "Shipped", "Incomplete")   # Cancelled no cuenta


def gemelo_barras(job: str) -> str:
    """El trabajo «- BARRAS» de aSa: el mismo código con B al final (PL - EDIFICIO OPERA → 2013218B)."""
    return (job or "") + "B"


def es_gemelo_barras(job: str) -> bool:
    return bool(job) and job.endswith("B")


def fuente_de(origen, herramienta) -> str:
    """De qué herramienta salió una barra de ArmaHub."""
    if origen in (None, "csv"):
        return "armascanner" if herramienta == "ArmaScanner" else "armadetailer"
    if origen == "manual":
        return "despieces"
    if origen in ("enfierrador", "template"):
        return "despieces_3d"
    return "otros"


def kg_por_fuente(filas) -> dict:
    """[(origen, herramienta, kg)] → {fuente: kg}, con todas las fuentes (0 si no hay)."""
    out = {k: 0.0 for k, _ in FUENTES}
    out["otros"] = 0.0
    for origen, herramienta, kg in filas:
        out[fuente_de(origen, herramienta)] += float(kg or 0)
    return out


def resumen(fuentes: dict, asa: float, barras: float) -> dict:
    """El estado global de una obra: lo de ArmaHub por herramienta contra lo que hay en aSa."""
    armahub = sum(fuentes.values())
    asa = float(asa or 0)
    return {
        "fuentes": {k: round(v, 1) for k, v in fuentes.items()},
        "armahub": round(armahub, 1),
        "asa": round(asa, 1),
        "solo_asa": round(max(asa - armahub, 0.0), 1),
        "por_pasar": round(max(armahub - asa, 0.0), 1),
        "barras": round(float(barras or 0), 1),
        # Qué parte de lo que hay en aSa pasó por ArmaHub (None sin nada en aSa).
        "pct_armahub": round(100.0 * min(armahub, asa) / asa, 1) if asa > 0 else None,
    }


# ══════ Lecturas (con cursor; sin HTTP) ══════

def _obras_agregadas(cur, job=None) -> list:
    cur.execute("""
        SELECT r.asa_job_id, r.id_proyecto, COALESCE(ao.nombre, p.nombre_proyecto, r.asa_job_id),
               COALESCE(ao.cliente, ''), COALESCE(ao.estado, ''), r.agregada_por, r.agregada_el
          FROM obras_registro r
          LEFT JOIN asa_obras ao ON ao.asa_job_id = r.asa_job_id
          LEFT JOIN proyectos p ON p.id_proyecto = r.id_proyecto
         WHERE %s::text IS NULL OR r.asa_job_id = %s
         ORDER BY 3""", (job, job))
    return [{"asa": r[0], "id": r[1], "nombre": r[2], "cliente": r[3], "estado_asa": r[4],
             "agregada_por": r[5], "agregada_el": r[6]} for r in cur.fetchall()]


def _kg_armahub(cur, jobs) -> dict:
    """{job: [(origen, herramienta, kg)]}: las barras de todas las obras de ArmaHub de cada trabajo."""
    cur.execute("""
        SELECT r.asa_job_id, b.origen, i.herramienta, SUM(b.peso_total)
          FROM obras_registro r
          JOIN proyectos p ON p.asa_job_id = r.asa_job_id OR p.id_proyecto IN (r.asa_job_id, r.id_proyecto)
          JOIN barras b ON b.id_proyecto = p.id_proyecto
          LEFT JOIN imports i ON i.id = b.import_id
         WHERE r.asa_job_id = ANY(%s) AND b.estado IS DISTINCT FROM 'borrador'
         GROUP BY 1, 2, 3""", (list(jobs),))
    out = {}
    for job, origen, herramienta, kg in cur.fetchall():
        out.setdefault(job, []).append((origen, herramienta, kg))
    return out


def _kg_asa(cur, jobs) -> dict:
    """{job: {estado: (kg, pedidos)}} de aSa para cada trabajo y su gemelo «- BARRAS». `asa_pedidos` es la
    vista sin los pedidos eliminados de aSa (asa_sync._marcar_eliminados)."""
    todos = sorted(set(jobs) | {gemelo_barras(j) for j in jobs})
    cur.execute("""SELECT asa_job_id, estado, SUM(kg), COUNT(*) FROM asa_pedidos
                    WHERE asa_job_id = ANY(%s) AND estado = ANY(%s) GROUP BY 1, 2""",
                (todos, list(ESTADOS_ASA)))
    out = {}
    for job, estado, kg, n in cur.fetchall():
        out.setdefault(job, {})[estado] = (float(kg or 0), n)
    return out


def _total(por_estado) -> float:
    return sum(kg for kg, _ in (por_estado or {}).values())


def lista(cur) -> list:
    """Las obras agregadas, cada una con su estado global."""
    obras = _obras_agregadas(cur)
    jobs = [o["asa"] for o in obras]
    ah = _kg_armahub(cur, jobs) if jobs else {}
    asa = _kg_asa(cur, jobs) if jobs else {}
    for o in obras:
        o["resumen"] = resumen(kg_por_fuente(ah.get(o["asa"], [])), _total(asa.get(o["asa"])),
                               _total(asa.get(gemelo_barras(o["asa"]))))
        o["asa_estados"] = {e: round(kg, 1) for e, (kg, _) in (asa.get(o["asa"]) or {}).items()}
    return obras


def _por_estado(por_estado) -> list:
    return [{"estado": e, "kg": round(por_estado[e][0], 1), "pedidos": por_estado[e][1]}
            for e in ESTADOS_ASA if e in (por_estado or {})]


def _obras_armahub(cur, job: str, id_proyecto: str) -> list:
    """Las obras de ArmaHub que componen el trabajo (San Pablo son tres), con sus kg."""
    cur.execute("""
        SELECT p.id_proyecto, COALESCE(NULLIF(p.nombre_armahub, ''), p.nombre_proyecto, p.id_proyecto),
               COALESCE(SUM(b.peso_total) FILTER (WHERE b.estado IS DISTINCT FROM 'borrador'), 0)
          FROM proyectos p LEFT JOIN barras b ON b.id_proyecto = p.id_proyecto
         WHERE p.asa_job_id = %s OR p.id_proyecto IN (%s, %s)
         GROUP BY 1, 2 ORDER BY 1""", (job, job, id_proyecto))
    return [{"id": r[0], "nombre": r[1], "kg": round(float(r[2] or 0), 1)} for r in cur.fetchall()]


def _entregas(cur, job: str) -> dict:
    """La próxima entrega (la fecha prometida más cercana, desde hoy, de lo que no se despachó) y el último despacho
    (la fecha de despacho más reciente de lo despachado) del trabajo de aSa."""
    cur.execute("""
        SELECT MIN(promised_date) FILTER (WHERE estado <> 'Shipped' AND promised_date >= CURRENT_DATE),
               MAX(proj_ship_date) FILTER (WHERE estado = 'Shipped')
          FROM asa_pedidos WHERE asa_job_id = %s AND estado = ANY(%s)""", (job, list(ESTADOS_ASA)))
    fila = cur.fetchone() or (None, None)
    return {"proxima": fila[0], "ultimo_despacho": fila[1]}


def ficha(cur, job: str):
    """Una obra agregada: su estado global, aSa por estado (también el gemelo «- BARRAS»), sus obras de ArmaHub y
    sus entregas. None si no está agregada."""
    obras = _obras_agregadas(cur, job)
    if not obras:
        return None
    o = obras[0]
    asa = _kg_asa(cur, [job])
    o["resumen"] = resumen(kg_por_fuente(_kg_armahub(cur, [job]).get(job, [])), _total(asa.get(job)),
                           _total(asa.get(gemelo_barras(job))))
    o["asa_por_estado"] = _por_estado(asa.get(job))
    o["barras_por_estado"] = _por_estado(asa.get(gemelo_barras(job)))
    o["gemelo_barras"] = gemelo_barras(job)
    o["obras_armahub"] = _obras_armahub(cur, job, o["id"])
    o["entregas"] = _entregas(cur, job)
    return o


def esta_agregada(cur, job: str) -> bool:
    cur.execute("SELECT 1 FROM obras_registro WHERE asa_job_id = %s", (job,))
    return cur.fetchone() is not None


# EL EDIFICIO DEL ESTADO DE OBRA, GUARDADO UNOS MINUTOS (7-dic). Volver a abrir la obra no le pide de nuevo a aSa: son
# hasta 4 consultas por obra y aSa da 1.000 por hora a toda ArmaHub. Lo reubicado a mano se lee siempre de la base.
SEGUNDOS_EDIFICIO = 300
_leidos = {}
_leidos_cerrojo = threading.Lock()


def leer_edificio(jobs: list, leer) -> tuple:
    """(leído, guardado): lo que devuelve leer(jobs) (deep_audit.leer_ccs), o lo leído hace menos de
    SEGUNDOS_EDIFICIO para las mismas obras. Un error de aSa no se guarda."""
    clave, ahora = tuple(jobs), time.monotonic()
    with _leidos_cerrojo:
        hace = _leidos.get(clave)
    if hace and ahora - hace[0] < SEGUNDOS_EDIFICIO:
        return hace[1], True
    leido = leer(jobs)
    with _leidos_cerrojo:
        for k in [k for k, (cuando, _) in _leidos.items() if ahora - cuando >= SEGUNDOS_EDIFICIO]:
            del _leidos[k]
        _leidos[clave] = (time.monotonic(), leido)
    return leido, False


def obras_asa(cur) -> list:
    """«Agregar obra»: las obras de aSa (el espejo), sin las marcadas no válidas ni los gemelos «- BARRAS»
    (van con su obra); `agregada` si ya está en Obras. Las abiertas y con movimiento, primero."""
    cur.execute("""
        SELECT a.asa_job_id, a.nombre, COALESCE(a.cliente, ''), COALESCE(a.estado, ''),
               r.asa_job_id IS NOT NULL
          FROM asa_obras a LEFT JOIN obras_registro r ON r.asa_job_id = a.asa_job_id
         WHERE NOT a.excluida AND a.asa_job_id !~ 'B$'
         ORDER BY (COALESCE(a.estado, '') = 'Open') DESC, a.ultima_actividad DESC NULLS LAST, a.nombre""")
    return [{"asa": r[0], "nombre": r[1], "cliente": r[2], "estado": r[3], "agregada": r[4]}
            for r in cur.fetchall()]


def agregar(cur, job: str, id_proyecto: str, email: str) -> bool:
    """La obra queda en Obras. True si no estaba."""
    cur.execute("""INSERT INTO obras_registro (asa_job_id, id_proyecto, agregada_por) VALUES (%s, %s, %s)
                   ON CONFLICT (asa_job_id) DO NOTHING""", (job, id_proyecto, email))
    return cur.rowcount == 1


def quitar(cur, job: str) -> bool:
    """La obra sale de Obras. No borra nada más: su protocolo y sus barras quedan (si se vuelve a agregar,
    vuelve con todo)."""
    cur.execute("DELETE FROM obras_registro WHERE asa_job_id = %s", (job,))
    return cur.rowcount == 1
