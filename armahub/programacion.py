"""
PROGRAMACIÓN DE CUBICACIONES — backend (28-sep).

Reemplaza la planilla semanal: cinco USC armaban cinco Excel, un cubicador los consolidaba a
mano cada semana y copiaba de aSa lo cubicado. Aquí los cinco escriben en el mismo lugar, así
que no hay nada que consolidar.

VOCABULARIO. Una TAREA es un sector constructivo de una obra — obra · sector · piso · ciclo —,
la misma clave que ya usa `sector_estado`. Por eso las tareas no se teclean: se DERIVAN de los
frentes que ArmaHub ya conoce (`_sincronizar`). Las obras de infraestructura, que no tienen
estos sectores, llevan frentes de nombre propio (sector='LIBRE', el nombre en `ciclo`).

LAS REGLAS DE FECHA VIVEN AQUÍ, no en el front. El USC escribe la fecha de DESPACHO; la de
CUBICACIÓN se calcula 10 días hábiles antes. Si al programar quedan menos de 7 hábiles hasta
la cubicación, la tarea entra igual pero queda marcada (`plazo_corto`): el área atiende, y lo
que se registra es cómo se está planificando. El front sólo muestra lo que el backend decide —
si la regla cambiara, cambia en un solo sitio.
"""
import re
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from psycopg.rows import dict_row

from .auth import get_current_user
from .db import get_conn, audit
from . import obra_asa
from . import asa_items as asa_items_logica

router = APIRouter()

# Días hábiles entre que una tarea debe estar cubicada y su despacho en obra.
DIAS_CUBICACION_A_DESPACHO = 10
# Mínimo de días hábiles que el área necesita para tomar una tarea. Por debajo no se bloquea:
# se marca. Un USC que programa el mes sólo lo ve en la primera; al que se queda sin programa
# le aparece en todas, que es justo lo que se quiere poder ver.
DIAS_MINIMOS = 7

_ESTADOS = ("disponible", "programada", "cubicada")
# Roles que pueden programar. Los USC todavía no existen como usuarios (se crearán); mientras
# tanto programa quien administra. El rol 'usc' ya está contemplado para cuando existan.
_ROLES_PROGRAMAN = ("admin", "admin_calidad", "usc")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _es_habil(d: date) -> bool:
    return d.weekday() < 5          # lunes..viernes; sin feriados por ahora


def _suma_habiles(desde: date, n: int) -> date:
    """Corre `n` días hábiles desde `desde` (n negativo va hacia atrás)."""
    paso = 1 if n >= 0 else -1
    quedan, d = abs(n), desde
    while quedan > 0:
        d += timedelta(days=paso)
        if _es_habil(d):
            quedan -= 1
    return d


def _habiles_entre(a: date, b: date) -> int:
    """Días hábiles de `a` a `b`. Negativo si `b` quedó atrás."""
    if a == b:
        return 0
    paso = 1 if b > a else -1
    n, d = 0, a
    while (paso > 0 and d < b) or (paso < 0 and d > b):
        d += timedelta(days=paso)
        if _es_habil(d):
            n += paso
    return n


def _derivar_fechas(despacho: date):
    """Del despacho salen las otras dos cosas: cuándo debe estar cubicada y si se pidió con
    menos margen del que el área necesita. `plazo_corto` se congela al programar — mide con
    cuánta anticipación se PIDIÓ, no cuánto falta hoy."""
    cubicacion = _suma_habiles(despacho, -DIAS_CUBICACION_A_DESPACHO)
    corto = _habiles_entre(date.today(), cubicacion) < DIAS_MINIMOS
    return cubicacion, corto


def _puede_programar(user) -> bool:
    return user.get("role") in _ROLES_PROGRAMAN


def _exigir_programar(user):
    if not _puede_programar(user):
        raise HTTPException(status_code=403, detail="Solo USC o administración pueden programar.")


# ---------------------------------------------------------------------------
# SINCRONIZACIÓN: las tareas se derivan de los frentes que ArmaHub ya conoce
# ---------------------------------------------------------------------------
def _sincronizar(cur, id_proyecto: str, email: str) -> int:
    """Crea como 'disponible' toda clave de `sector_estado` que todavía no sea tarea. No borra
    ni toca las que ya existen: una tarea programada no puede perder su fecha porque el frente
    cambió de estado. Devuelve cuántas creó."""
    cur.execute(
        """
        INSERT INTO tareas_programacion
              (id_proyecto, sector, piso, ciclo, estado, creado_por, creado_fecha)
        SELECT se.id_proyecto, se.sector, COALESCE(se.piso,''), COALESCE(se.ciclo,''),
               'disponible', %s, %s
          FROM sector_estado se
         WHERE se.id_proyecto = %s
        ON CONFLICT (id_proyecto, sector, piso, ciclo) DO NOTHING
        """,
        (email, _now_iso(), id_proyecto),
    )
    return cur.rowcount or 0


def _sql_tareas(where: str) -> str:
    """Las tareas con su peso REAL. El peso real no se teclea: son los kilos de las barras de
    ese frente en ArmaHub. Es lo que después permite contrastar la tonelada que estimó el USC
    contra la que de verdad pesó."""
    return f"""
        SELECT t.id, t.id_proyecto, t.sector, t.piso, t.ciclo, t.estado,
               t.fecha_despacho, t.fecha_cubicacion, t.ton_estimadas, t.cubicador_email,
               t.plazo_corto, t.programado_por, t.cubicada_fecha,
               COALESCE(p.nombre_proyecto, t.id_proyecto) AS obra,
               COALESCE(se.estado, 'pendiente') AS estado_armahub,
               COALESCE(k.kg, 0) AS kg_reales,
               u.nombre || ' ' || COALESCE(u.apellido,'') AS cubicador_nombre
          FROM tareas_programacion t
          LEFT JOIN proyectos p ON p.id_proyecto = t.id_proyecto
          LEFT JOIN users u ON u.email = t.cubicador_email
          LEFT JOIN sector_estado se ON se.id_proyecto = t.id_proyecto AND se.sector = t.sector
               AND COALESCE(se.piso,'') = t.piso AND COALESCE(se.ciclo,'') = t.ciclo
          LEFT JOIN (
                SELECT id_proyecto, sector, COALESCE(piso,'') AS piso, COALESCE(ciclo,'') AS ciclo,
                       SUM(peso_total) AS kg
                  FROM barras GROUP BY 1,2,3,4
          ) k ON k.id_proyecto = t.id_proyecto AND k.sector = t.sector
               AND k.piso = t.piso AND k.ciclo = t.ciclo
         {where}
    """


def _fila(r) -> dict:
    libre = (r["sector"] == "LIBRE")
    return {
        "id": r["id"], "id_proyecto": r["id_proyecto"], "obra": r["obra"],
        "sector": r["sector"], "piso": r["piso"], "ciclo": r["ciclo"], "libre": libre,
        "nombre": r["ciclo"] if libre else f'{r["sector"]} {r["piso"] or "—"} {r["ciclo"] or "—"}',
        "estado": r["estado"],
        "fecha_despacho": r["fecha_despacho"].isoformat() if r["fecha_despacho"] else None,
        "fecha_cubicacion": r["fecha_cubicacion"].isoformat() if r["fecha_cubicacion"] else None,
        "ton_estimadas": float(r["ton_estimadas"]) if r["ton_estimadas"] is not None else None,
        "ton_reales": round(float(r["kg_reales"] or 0) / 1000.0, 2),
        "cubicador_email": r["cubicador_email"],
        "cubicador": (r["cubicador_nombre"] or "").strip() or None,
        "plazo_corto": bool(r["plazo_corto"]),
        "programado_por": r["programado_por"],
        "estado_armahub": r["estado_armahub"],
    }


def _auto_cubicadas(cur) -> int:
    """Una tarea programada cuyo frente YA se exportó a aSa y tiene kilos está cubicada: nadie
    tiene que ir a marcarla. Es el «se marca solo» que hoy obliga a un cubicador a copiar
    datos de aSa a mano cada semana. Las obras que no se cubican en ArmaHub se marcan a mano
    (POST .../cubicada), porque de ellas ArmaHub no sabe nada."""
    cur.execute(
        """
        UPDATE tareas_programacion t
           SET estado = 'cubicada', cubicada_fecha = %s, editado_fecha = %s, editado_por = 'sistema'
          FROM sector_estado se
         WHERE t.estado = 'programada'
           AND se.id_proyecto = t.id_proyecto AND se.sector = t.sector
           AND COALESCE(se.piso,'') = t.piso AND COALESCE(se.ciclo,'') = t.ciclo
           AND se.estado IN ('exportado','modificado')
           AND EXISTS (SELECT 1 FROM barras b
                        WHERE b.id_proyecto = t.id_proyecto AND b.sector = t.sector
                          AND COALESCE(b.piso,'') = t.piso AND COALESCE(b.ciclo,'') = t.ciclo)
        """,
        (_now_iso(), _now_iso()),
    )
    return cur.rowcount or 0


# ---------------------------------------------------------------------------
# ENDPOINTS
# ---------------------------------------------------------------------------
@router.get("/programacion/obras")
def listar_obras(user=Depends(get_current_user)):
    """Las obras con su conteo: cuántas tareas quedan por programar, cuántas programadas y
    cuántas cubicadas. Es la caja 1 — se elige la obra y todo lo demás la sigue."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            _auto_cubicadas(cur)
            cur.execute(
                """
                SELECT p.id_proyecto, p.nombre_proyecto,
                       COUNT(t.id) FILTER (WHERE t.estado = 'disponible') AS disponibles,
                       COUNT(t.id) FILTER (WHERE t.estado = 'programada') AS programadas,
                       COUNT(t.id) FILTER (WHERE t.estado = 'cubicada')   AS cubicadas,
                       COUNT(se.id) AS frentes,
                       (SELECT u.nombre || ' ' || COALESCE(u.apellido,'')
                          FROM proyecto_usuarios pu JOIN users u ON u.id = pu.user_id
                         WHERE pu.id_proyecto = p.id_proyecto AND pu.rol = 'cubicador'
                         LIMIT 1) AS cubicador,
                       (SELECT u.email
                          FROM proyecto_usuarios pu JOIN users u ON u.id = pu.user_id
                         WHERE pu.id_proyecto = p.id_proyecto AND pu.rol = 'cubicador'
                         LIMIT 1) AS cubicador_email
                  FROM proyectos p
                  LEFT JOIN tareas_programacion t ON t.id_proyecto = p.id_proyecto
                  LEFT JOIN sector_estado se ON se.id_proyecto = p.id_proyecto
                 GROUP BY p.id_proyecto, p.nombre_proyecto
                HAVING COUNT(se.id) > 0 OR COUNT(t.id) > 0
                 ORDER BY p.nombre_proyecto
                """
            )
            obras = [
                {"id_proyecto": r[0], "obra": r[1] or r[0], "disponibles": r[2],
                 "programadas": r[3], "cubicadas": r[4], "frentes": r[5],
                 "cubicador": (r[6] or "").strip() or None, "cubicador_email": r[7]}
                for r in cur.fetchall()
            ]
    return {"obras": obras, "puede_programar": _puede_programar(user)}


@router.get("/programacion/obras/{id_proyecto}/tareas")
def tareas_de_obra(id_proyecto: str, user=Depends(get_current_user)):
    """Las tareas de una obra, sincronizadas con los frentes que ArmaHub ya conoce. Devuelve
    las tres listas ya separadas: el front no tiene que saber la regla de estados."""
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT 1 FROM proyectos WHERE id_proyecto = %s", (id_proyecto,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Obra no encontrada.")
            nuevas = _sincronizar(cur, id_proyecto, user.get("email", "?"))
            _auto_cubicadas(cur)
            cur.execute(_sql_tareas("WHERE t.id_proyecto = %s") +
                        " ORDER BY t.fecha_cubicacion NULLS LAST, t.sector, t.piso, t.ciclo",
                        (id_proyecto,))
            filas = [_fila(r) for r in cur.fetchall()]
    return {
        "nuevas": nuevas,
        "disponibles": [f for f in filas if f["estado"] == "disponible"],
        "programadas": [f for f in filas if f["estado"] == "programada"],
        "cubicadas": [f for f in filas if f["estado"] == "cubicada"],
    }


class ProgramarBody(BaseModel):
    ids: List[int]
    fecha_despacho: str
    ton_estimadas: Optional[float] = None
    cubicador_email: Optional[str] = None


@router.post("/programacion/programar")
def programar(body: ProgramarBody, user=Depends(get_current_user)):
    """Pone fecha a una o varias tareas de una vez. El USC escribe el DESPACHO; la cubicación y
    la marca de plazo corto las decide el backend."""
    _exigir_programar(user)
    if not body.ids:
        raise HTTPException(status_code=400, detail="No hay tareas que programar.")
    try:
        despacho = date.fromisoformat(body.fecha_despacho)
    except ValueError:
        raise HTTPException(status_code=400, detail="Fecha de despacho inválida.")
    cubicacion, corto = _derivar_fechas(despacho)
    email, ahora = user.get("email", "?"), _now_iso()
    with get_conn() as conn:
        with conn.cursor() as cur:
            # El cubicador por defecto es el responsable de la obra (proyecto_usuarios). El USC
            # no elige persona: elige fecha. Reasignar es decisión de la jefatura.
            cur.execute(
                """
                UPDATE tareas_programacion t
                   SET estado = 'programada', fecha_despacho = %s, fecha_cubicacion = %s,
                       plazo_corto = %s,
                       ton_estimadas = COALESCE(%s, t.ton_estimadas),
                       cubicador_email = COALESCE(%s, t.cubicador_email, (
                            SELECT u.email FROM proyecto_usuarios pu JOIN users u ON u.id = pu.user_id
                             WHERE pu.id_proyecto = t.id_proyecto AND pu.rol = 'cubicador' LIMIT 1)),
                       programado_por = %s, programado_fecha = %s,
                       editado_por = %s, editado_fecha = %s
                 WHERE t.id = ANY(%s) AND t.estado <> 'cubicada'
             RETURNING t.id
                """,
                (despacho, cubicacion, corto, body.ton_estimadas, body.cubicador_email,
                 email, ahora, email, ahora, body.ids),
            )
            n = len(cur.fetchall())
    audit(email, "programar_tareas", f"{n} tarea(s) · despacho {despacho}" + (" · plazo corto" if corto else ""),
          "programacion", "")
    return {"ok": True, "programadas": n, "fecha_cubicacion": cubicacion.isoformat(), "plazo_corto": corto}


class EditarBody(BaseModel):
    fecha_despacho: Optional[str] = None
    ton_estimadas: Optional[float] = None
    cubicador_email: Optional[str] = None


@router.patch("/programacion/tareas/{tarea_id}")
def editar(tarea_id: int, body: EditarBody, user=Depends(get_current_user)):
    """Corrige una tarea ya programada. Sólo toca lo que viene en el cuerpo (mismo criterio que
    el PATCH de reclamos: no borrar lo que el usuario no mandó)."""
    _exigir_programar(user)
    sets, params = [], []
    if body.fecha_despacho is not None:
        try:
            despacho = date.fromisoformat(body.fecha_despacho)
        except ValueError:
            raise HTTPException(status_code=400, detail="Fecha de despacho inválida.")
        cubicacion, corto = _derivar_fechas(despacho)
        sets += ["fecha_despacho = %s", "fecha_cubicacion = %s", "plazo_corto = %s"]
        params += [despacho, cubicacion, corto]
    if "ton_estimadas" in body.__fields_set__:
        sets.append("ton_estimadas = %s"); params.append(body.ton_estimadas)
    if body.cubicador_email is not None:
        sets.append("cubicador_email = %s"); params.append(body.cubicador_email)
    if not sets:
        return {"ok": True, "sin_cambios": True}
    email = user.get("email", "?")
    sets += ["editado_por = %s", "editado_fecha = %s"]
    params += [email, _now_iso(), tarea_id]
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE tareas_programacion SET " + ", ".join(sets) + " WHERE id = %s RETURNING id", params)
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Tarea no encontrada.")
    return {"ok": True}


@router.delete("/programacion/tareas/{tarea_id}/programacion")
def desprogramar(tarea_id: int, user=Depends(get_current_user)):
    """Saca una tarea del programa: vuelve a 'disponible' y pierde sus fechas. No borra la
    tarea — el frente sigue existiendo."""
    _exigir_programar(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE tareas_programacion
                      SET estado='disponible', fecha_despacho=NULL, fecha_cubicacion=NULL,
                          plazo_corto=FALSE, programado_por=NULL, programado_fecha=NULL,
                          editado_por=%s, editado_fecha=%s
                    WHERE id=%s AND estado='programada' RETURNING id""",
                (user.get("email", "?"), _now_iso(), tarea_id),
            )
            if not cur.fetchone():
                raise HTTPException(status_code=409, detail="Sólo se puede desprogramar una tarea programada.")
    return {"ok": True}


@router.post("/programacion/tareas/{tarea_id}/cubicada")
def marcar_cubicada(tarea_id: int, user=Depends(get_current_user)):
    """Marca a mano. Para las obras que SÍ se cubican en ArmaHub esto no hace falta: el sistema
    lo detecta solo (_auto_cubicadas). Existe para las que se cubican fuera."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE tareas_programacion SET estado='cubicada', cubicada_fecha=%s,
                          editado_por=%s, editado_fecha=%s
                    WHERE id=%s RETURNING id""",
                (_now_iso(), user.get("email", "?"), _now_iso(), tarea_id),
            )
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Tarea no encontrada.")
    return {"ok": True}


class LibreBody(BaseModel):
    nombre: str


@router.post("/programacion/obras/{id_proyecto}/tarea-libre")
def crear_libre(id_proyecto: str, body: LibreBody, user=Depends(get_current_user)):
    """Frente con nombre propio, para las obras de infraestructura que no tienen sector · piso ·
    ciclo. Se guarda con sector='LIBRE' y el nombre en `ciclo` para no romper la clave única."""
    _exigir_programar(user)
    nombre = (body.nombre or "").strip()[:80]
    if not nombre:
        raise HTTPException(status_code=400, detail="El frente necesita un nombre.")
    email = user.get("email", "?")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM proyectos WHERE id_proyecto = %s", (id_proyecto,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Obra no encontrada.")
            cur.execute(
                """INSERT INTO tareas_programacion
                          (id_proyecto, sector, piso, ciclo, estado, creado_por, creado_fecha)
                   VALUES (%s, 'LIBRE', '', %s, 'disponible', %s, %s)
                   ON CONFLICT (id_proyecto, sector, piso, ciclo) DO NOTHING
                   RETURNING id""",
                (id_proyecto, nombre, email, _now_iso()),
            )
            fila = cur.fetchone()
            if not fila:
                raise HTTPException(status_code=409, detail="Ya existe un frente con ese nombre en la obra.")
    return {"ok": True, "id": fila[0]}


@router.get("/programacion/semana")
def semana(desde: Optional[str] = None, user=Depends(get_current_user)):
    """Carga por cubicador y día de una semana: cuántas tareas y cuántas toneladas estimadas.
    Es el calendario de números — sirve para ver el choque (varios USC pidiéndole lo mismo al
    mismo cubicador el mismo día) y con cuánto queda cada uno."""
    try:
        base = date.fromisoformat(desde) if desde else date.today()
    except ValueError:
        raise HTTPException(status_code=400, detail="Fecha inválida.")
    lunes = base - timedelta(days=base.weekday())
    viernes = lunes + timedelta(days=4)
    with get_conn() as conn:
        with conn.cursor() as cur:
            _auto_cubicadas(cur)
            cur.execute(
                """
                SELECT COALESCE(u.nombre || ' ' || COALESCE(u.apellido,''), t.cubicador_email, '(sin asignar)') AS cubicador,
                       t.cubicador_email, t.fecha_cubicacion,
                       COUNT(*) AS n, COALESCE(SUM(t.ton_estimadas),0) AS ton,
                       COUNT(*) FILTER (WHERE t.plazo_corto) AS cortas,
                       STRING_AGG(DISTINCT COALESCE(p.nombre_proyecto, t.id_proyecto), ' · ') AS obras,
                       COUNT(DISTINCT t.programado_por) AS n_usc
                  FROM tareas_programacion t
                  LEFT JOIN users u ON u.email = t.cubicador_email
                  LEFT JOIN proyectos p ON p.id_proyecto = t.id_proyecto
                 WHERE t.estado = 'programada'
                   AND t.fecha_cubicacion BETWEEN %s AND %s
                 GROUP BY 1, 2, 3 ORDER BY 1, 3
                """,
                (lunes, viernes),
            )
            celdas = [
                {"cubicador": r[0], "cubicador_email": r[1], "dia": r[2].isoformat(),
                 "n": r[3], "ton": float(r[4] or 0), "cortas": r[5], "obras": r[6], "n_usc": r[7]}
                for r in cur.fetchall()
            ]
            # Los cubicadores que el tablero debe mostrar SIEMPRE, tengan carga o no: sin ellos
            # una semana vacía se vería como si el área no existiera.
            cur.execute(
                """SELECT DISTINCT u.email, u.nombre || ' ' || COALESCE(u.apellido,'') AS nombre
                     FROM proyecto_usuarios pu JOIN users u ON u.id = pu.user_id
                    WHERE pu.rol = 'cubicador' AND COALESCE(u.activo, TRUE) ORDER BY 2"""
            )
            cubicadores = [{"email": r[0], "nombre": (r[1] or "").strip()} for r in cur.fetchall()]
    return {"lunes": lunes.isoformat(), "viernes": viernes.isoformat(),
            "celdas": celdas, "cubicadores": cubicadores}


# Cubicador ACTIVO = cubicó algo en estos meses. Y «sus obras» son en las que cubicó en
# esta otra ventana, más ancha: una obra suya puede llevar un par de meses sin pedidos y
# seguir siendo suya.
VENTANA_ACTIVO_MESES = 3
VENTANA_OBRAS_MESES = 6


@router.get("/programacion/semana-real")
def semana_real(desde: Optional[str] = None, user=Depends(get_current_user)):
    """EL LADO REAL DE LA SEMANA, desde el espejo de aSa: kilos cubicados por cubicador,
    obra y día (fecha de pedido). Nadie copia nada de aSa a mano: el tablero compara esto
    contra lo programado. Trae además las obras activas —para que la semana se arme SÓLO
    con obras que existen en aSa (regla del usuario, 30-sep)— y las personas.

    Flujo semanal (30-sep): 1) se arma la semana por cubicador × obra × toneladas por
    día; 2) el real llega solo de aSa; 3) el tablero muestra programado vs cubicado y el
    cumplimiento por día; 4) el cierre acumula por cubicador. Hoy es MAQUETA: el programa
    vive en el navegador; sólo el lado real es de verdad."""
    _exigir_lectura(user)
    lunes = _lunes_de_la_semana(desde)
    viernes = lunes + timedelta(days=4)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT detail_person, job_name, MAX(asa_job_id), order_date, SUM(kg), COUNT(*)
                     FROM asa_pedidos
                    WHERE order_date BETWEEN %s AND %s
                      AND COALESCE(estado,'') <> %s AND job_name !~* %s AND asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)
                    GROUP BY 1, 2, 4 ORDER BY 1, 2, 4""",
                (lunes, viernes, ESTADO_NUNCA, PATRON_OBRAS_FUERA))
            real = [{"persona": r[0], "obra": r[1], "job": r[2], "dia": r[3].isoformat(),
                     "kg": float(r[4] or 0), "cc": r[5]} for r in cur.fetchall()]
            # Las obras que se pueden programar: las de aSa con movimiento en el último
            # año. Una obra que no está en aSa no se programa.
            cur.execute(
                """SELECT job_name, MAX(asa_job_id), ROUND(SUM(kg))
                     FROM asa_pedidos
                    WHERE COALESCE(estado,'') <> %s AND job_name !~* %s AND asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)
                      AND GREATEST(order_date, proj_ship_date) >= CURRENT_DATE - make_interval(months => 12)
                    GROUP BY 1 ORDER BY 1""",
                (ESTADO_NUNCA, PATRON_OBRAS_FUERA))
            obras = [{"obra": r[0], "job": r[1], "kg": float(r[2] or 0)} for r in cur.fetchall()]
            # QUIÉN ESTÁ ACTIVO lo dice aSa, no una lista que alguien mantenga: cubicó
            # algo en los últimos VENTANA_ACTIVO_MESES. aSa guarda 45 DetailPerson de toda
            # la historia y la mayoría ya no cubica; sin esto el selector es inservible.
            cur.execute(
                """SELECT detail_person,
                          COALESCE(SUM(kg) FILTER (
                              WHERE order_date >= CURRENT_DATE - make_interval(months => %s)), 0),
                          MAX(order_date)
                     FROM asa_pedidos
                    WHERE COALESCE(detail_person,'') <> ''
                      AND COALESCE(estado,'') <> %s AND job_name !~* %s AND asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)
                    GROUP BY 1 ORDER BY 1""",
                (VENTANA_ACTIVO_MESES, ESTADO_NUNCA, PATRON_OBRAS_FUERA))
            personas = [_persona_de_la_semana(r) for r in cur.fetchall()]
            # LAS OBRAS DE CADA UNO: en las que cubicó en los últimos VENTANA_OBRAS_MESES.
            # Es lo que se ofrece al armar su semana —«sus obras actuales»—; para cualquier
            # otra está el buscador con las 319 de aSa.
            cur.execute(
                """SELECT detail_person, job_name, MAX(asa_job_id), SUM(kg), MAX(order_date)
                     FROM asa_pedidos
                    WHERE COALESCE(detail_person,'') <> ''
                      AND COALESCE(estado,'') <> %s AND job_name !~* %s AND asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)
                      AND order_date >= CURRENT_DATE - make_interval(months => %s)
                    GROUP BY 1, 2 ORDER BY 1, 4 DESC""",
                (ESTADO_NUNCA, PATRON_OBRAS_FUERA, VENTANA_OBRAS_MESES))
            suyas = _obras_por_persona(cur.fetchall())
    return {"lunes": lunes.isoformat(), "viernes": viernes.isoformat(),
            "real": real, "obras": obras, "personas": personas, "obras_persona": suyas,
            "meses_activo": VENTANA_ACTIVO_MESES, "meses_obras": VENTANA_OBRAS_MESES}


def _iso_o_nada(fecha):
    """La fecha en ISO, o None si no hay."""
    return fecha.isoformat() if fecha else None


def _lunes_de_la_semana(desde):
    """El lunes de la semana de `desde` (ISO; vacío = hoy). 400 si no es una fecha."""
    try:
        base = date.fromisoformat(desde) if desde else date.today()
    except ValueError:
        raise HTTPException(status_code=400, detail="Fecha inválida.")
    return base - timedelta(days=base.weekday())


def _persona_de_la_semana(r):
    """(detail_person, kg en la ventana de activos, último pedido) → la persona del
    selector, activa si cubicó algo en la ventana."""
    return {"persona": r[0], "kg": float(r[1] or 0), "activo": float(r[1] or 0) > 0,
            "ultimo": _iso_o_nada(r[2])}


def _obras_por_persona(filas):
    """(persona, obra, job, kg, último pedido) → {persona: [obras suyas]}, en el orden
    de la consulta."""
    suyas: dict = {}
    for r in filas:
        suyas.setdefault(r[0], []).append(
            {"obra": r[1], "job": r[2], "kg": float(r[3] or 0),
             "ultimo": _iso_o_nada(r[4])})
    return suyas


# ---------------------------------------------------------------------------
# OBRAS: el espejo de aSa y la asignación de USC
# ---------------------------------------------------------------------------
# Las obras NO se crean a mano acá: se traen de aSa. Pero no se consulta aSa en vivo —el
# usuario reporta que se atora con consultas grandes—, sino que se sincroniza a un espejo
# en Postgres y el buscador lee de ahí. Ver docs/integracion_asa.md.

# Nombres posibles de cada dato en aSa. Todavía no conocemos el esquema de getJobData, así
# que en vez de adivinar UNO y fallar, se acepta cualquiera de los que aparecen en los
# endpoints ya documentados. Cuando se confirme, esto sigue funcionando igual.
def _exigir_admin(user):
    if user.get("role") not in ("admin", "admin_calidad"):
        raise HTTPException(status_code=403, detail="Solo administración puede hacer esto.")


# LEER aSa Data (reportes) hoy es para todos los del módulo: el usuario quiere que los
# cubicadores entren y carguen atributos, y «después lo bloqueamos». Cuando llegue ese
# día, esto pasa a True y los reportes vuelven a ser sólo de administración. Traer data
# de aSa, adoptar obras y asignar USC siguen siendo de admin: mueven datos a escala.
ASA_DATA_SOLO_ADMIN = False


def _exigir_lectura(user):
    if ASA_DATA_SOLO_ADMIN:
        _exigir_admin(user)


@router.get("/programacion/asa/estado")
def asa_estado(user=Depends(get_current_user)):
    """Si aSa está configurado y contesta. Existe para que el tab diga QUÉ falta en vez de
    mostrar una lista vacía sin explicación. Incluye el estado del reloj: si está apagado
    hay que saberlo, o alguien va a creer que la data se refresca sola cuando no."""
    from . import asa, asa_scheduler
    _exigir_lectura(user)
    info = asa.estado()
    info["reloj"] = asa_scheduler.estado()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*), MAX(visto_el) FROM asa_obras")
            n, ultimo = cur.fetchone()
            cur.execute(
                """SELECT endpoint, fin, filas, ok, detalle FROM asa_sync
                    ORDER BY id DESC LIMIT 1"""
            )
            ult = cur.fetchone()
    info["espejo"] = {
        "obras": n or 0,
        "ultima_sync": ultimo.isoformat() if ultimo else None,
        "ultimo_intento": ({"endpoint": ult[0],
                            "fin": ult[1].isoformat() if ult[1] else None,
                            "filas": ult[2], "ok": ult[3], "detalle": ult[4]} if ult else None),
    }
    return info


@router.post("/programacion/asa/sincronizar")
def asa_sincronizar(endpoint: str = "getJobData", solo_abiertas: bool = False,
                    user=Depends(get_current_user)):
    """Trae las obras de aSa al espejo. Es el «Traer de aSa» a mano; el reloj hace lo
    mismo tres veces al día llamando a la MISMA función (asa_sync), para que no existan
    dos versiones de la sincronización que se puedan desincronizar entre sí."""
    from . import asa, asa_sync
    _exigir_admin(user)
    if not asa.configurado():
        raise HTTPException(status_code=503,
                            detail="aSa no está configurado. Faltan las variables ASA_API_URL / ASA_API_KEY.")
    try:
        r = asa_sync.sincronizar_obras(lanzado_por=user.get("email", "?"),
                                       solo_abiertas=solo_abiertas, endpoint=endpoint)
    except asa.AsaError as e:
        raise HTTPException(status_code=502, detail=str(e))
    audit(user.get("email", "?"), "asa_sync", f"{endpoint}: {r['filas']} filas, {r['nuevas']} nuevas")
    return dict(r, ok=True)


@router.get("/programacion/asa/espejo")
def asa_espejo(user=Depends(get_current_user)):
    """TODAS las obras válidas de aSa, para los selectores de obra (13-oct). Es de donde se
    elige una obra en Reclamos: cualquiera de aSa, esté o no adoptada. Las adoptadas traen
    su `id_proyecto`; las demás se adoptan solas al guardar. Las no válidas no salen.

    Primero las abiertas y las que tienen actividad reciente: con 500 obras, el orden es
    lo que hace usable el selector."""
    if user.get("role") == "cliente":
        raise HTTPException(status_code=403, detail="No disponible para clientes.")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT a.asa_job_id, a.nombre, a.cliente, a.estado, a.ultima_actividad,
                          (SELECT MIN(p.id_proyecto) FROM proyectos p WHERE p.asa_job_id = a.asa_job_id),
                          (SELECT BOOL_OR(p.en_cubicacion) FROM proyectos p WHERE p.asa_job_id = a.asa_job_id)
                     FROM asa_obras a
                    WHERE NOT a.excluida
                      AND a.asa_job_id !~ 'B$'                 -- el gemelo «- BARRAS» no es otra obra
                    ORDER BY (COALESCE(a.estado,'') = 'Open') DESC, a.ultima_actividad DESC NULLS LAST, a.nombre""")
            obras = [{"asa_job_id": r[0], "nombre": r[1], "cliente": r[2], "estado": r[3],
                      "ultima_actividad": r[4].isoformat() if r[4] else None,
                      "id_proyecto": r[5], "en_cubicacion": bool(r[6])} for r in cur.fetchall()]
    return {"obras": obras, "n": len(obras)}


@router.get("/programacion/asa/buscar")
def asa_buscar(q: str = "", limite: int = 30, user=Depends(get_current_user)):
    """Busca en el ESPEJO, no en aSa. Por eso es instantáneo y funciona aunque aSa esté
    caído. Marca cuáles ya están adoptadas para no traer dos veces la misma.

    Lo usan los selectores de obra de Cubicaciones y de Reclamos (13-oct): toda obra se
    elige de acá. Las marcadas como no válidas (prueba, cotizaciones) no salen."""
    if user.get("role") == "cliente":
        raise HTTPException(status_code=403, detail="No disponible para clientes.")
    termino = "%" + (q or "").strip().lower() + "%"
    limite = max(1, min(int(limite or 30), 100))
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT a.asa_job_id, a.nombre, a.cliente, a.estado, a.descripcion,
                       p.id_proyecto, COALESCE(p.nombre_proyecto, '')
                  FROM asa_obras a
                  LEFT JOIN proyectos p ON p.asa_job_id = a.asa_job_id
                 WHERE NOT a.excluida
                   AND (lower(a.nombre) LIKE %s
                    OR lower(a.asa_job_id) LIKE %s
                    OR lower(COALESCE(a.cliente,'')) LIKE %s)
                 ORDER BY (p.id_proyecto IS NOT NULL), a.nombre
                 LIMIT %s
                """,
                (termino, termino, termino, limite),
            )
            filas = [
                {"asa_job_id": r[0], "nombre": r[1], "cliente": r[2], "estado": r[3],
                 "descripcion": r[4], "adoptada": r[5] is not None,
                 "id_proyecto": r[5], "nombre_armahub": r[6] or None}
                for r in cur.fetchall()
            ]
    return {"resultados": filas}


def adoptar_obra(cur, job: str, email: str, en_cubicacion: bool = False,
                 nombre: Optional[str] = None) -> str:
    """Trae una obra del espejo de aSa a ArmaHub, o devuelve la que ya existe. Es LA ÚNICA
    puerta por la que entra una obra (13-oct). La lógica vive en obra_asa.adoptar (4-dic, sin HTTP);
    acá sólo se contesta su error como HTTP, para las rutas que ya la llaman así."""
    try:
        return obra_asa.adoptar(cur, job, email, en_cubicacion, nombre)
    except obra_asa.ObraNoAdoptable as e:
        raise HTTPException(status_code=e.codigo, detail=str(e))


def refrescar_nombres(cur) -> int:
    """EL NOMBRE DE LA OBRA LO PONE aSa (15-oct). Lo corre la sincronización del espejo,
    para que un nombre que cambió en aSa cambie también acá y no haya que tocar nada a
    mano.

    El nombre propio de ArmaHub no se pierde —vive en `nombre_armahub`— y vuelve como
    distintivo cuando varias obras de ArmaHub cuelgan del mismo job de aSa: en aSa «EURO -
    EDIFICIO SAN PABLO» es un job y acá son tres despiezes distintos, así que las tres
    tienen que poder llamarse por su parte. Donde el job tiene una sola obra, el nombre
    queda limpio.

    Devuelve cuántos nombres quedaron distintos de como estaban."""
    cur.execute(
        """WITH cuantas AS (
               SELECT asa_job_id, COUNT(*) AS n FROM proyectos
                WHERE asa_job_id IS NOT NULL GROUP BY asa_job_id
           )
           UPDATE proyectos p
              SET nombre_proyecto = LEFT(ao.nombre ||
                      CASE WHEN c.n > 1 AND COALESCE(p.nombre_armahub, '') <> ''
                           THEN ' · ' || p.nombre_armahub ELSE '' END, 250)
             FROM asa_obras ao, cuantas c
            WHERE ao.asa_job_id = p.asa_job_id AND c.asa_job_id = p.asa_job_id
              AND COALESCE(ao.nombre, '') <> ''
              AND p.nombre_proyecto IS DISTINCT FROM LEFT(ao.nombre ||
                      CASE WHEN c.n > 1 AND COALESCE(p.nombre_armahub, '') <> ''
                           THEN ' · ' || p.nombre_armahub ELSE '' END, 250)""")
    return cur.rowcount or 0


class AdoptarBody(BaseModel):
    asa_job_id: str
    id_proyecto: Optional[str] = None     # si viene, ENLAZA a una obra que ya existe
    nombre: Optional[str] = None
    # Si la obra se trae DESDE la caluga de Cubicaciones, aparece ahí. Si la trae un
    # reclamo o una auditoría, existe pero no aparece: existir no es cubicarse acá.
    en_cubicacion: bool = False


@router.post("/programacion/asa/adoptar")
def asa_adoptar(body: AdoptarBody, user=Depends(get_current_user)):
    """Trae una obra del espejo a ArmaHub. Dos caminos, y la diferencia importa:

      - Sin `id_proyecto`: la obra no existe en ArmaHub → se CREA con origen='asa'.
      - Con `id_proyecto`: la obra ya existe con otro nombre → se ENLAZA escribiéndole el
        asa_job_id. Nunca se duplica.
    """
    # ANTES SÓLO ADMIN. Ahora es la única puerta por la que entra una obra —un reclamo
    # sobre una obra nueva de aSa la trae solo— así que la puede usar quien pueda escribir
    # en la plataforma. El cliente no: su lista de endpoints no la incluye (auth.py).
    if user.get("role") == "cliente":
        raise HTTPException(status_code=403, detail="No disponible para clientes.")
    email = user.get("email", "?")
    job = (body.asa_job_id or "").strip()
    if not job:
        raise HTTPException(status_code=400, detail="Falta el identificador de la obra en aSa.")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT nombre, cliente, excluida FROM asa_obras WHERE asa_job_id = %s", (job,))
            fila = cur.fetchone()
            if not fila:
                raise HTTPException(status_code=404, detail="Esa obra no está en el espejo de aSa.")
            if fila[2]:
                raise HTTPException(status_code=400,
                                    detail="Esa obra está marcada como no válida en aSa (prueba, "
                                           "cotizaciones…). No se trae.")
            # UN JOB PUEDE TENER VARIAS OBRAS DE ArmaHub (los frentes de San Pablo son tres
            # obras acá y un job allá), así que ENLAZAR no exige que el job esté libre. Lo
            # que sí: no se CREA una obra nueva para un job que ya tiene la suya.
            cur.execute("SELECT id_proyecto FROM proyectos WHERE asa_job_id = %s ORDER BY 1", (job,))
            ya = [r[0] for r in cur.fetchall()]

            if body.id_proyecto:
                cur.execute("SELECT 1 FROM proyectos WHERE id_proyecto = %s", (body.id_proyecto,))
                if not cur.fetchone():
                    raise HTTPException(status_code=404, detail="La obra de ArmaHub no existe.")
                cur.execute("""UPDATE proyectos SET asa_job_id = %s,
                                      en_cubicacion = en_cubicacion OR %s
                                WHERE id_proyecto = %s""",
                            (job, body.en_cubicacion, body.id_proyecto))
                audit(email, "asa_enlazar", f"{job} -> {body.id_proyecto}")
                return {"ok": True, "id_proyecto": body.id_proyecto, "creada": False}

            if ya:
                # Ya existe como obra: si se pide para cubicación, sólo se enciende la marca.
                cur.execute("UPDATE proyectos SET en_cubicacion = en_cubicacion OR %s WHERE id_proyecto = %s",
                            (body.en_cubicacion, ya[0]))
                if body.en_cubicacion:
                    audit(email, "obra_a_cubicacion", f"{job} -> {ya[0]}")
                return {"ok": True, "id_proyecto": ya[0], "creada": False, "ya_existia": True}

            id_proyecto = adoptar_obra(cur, job, email, body.en_cubicacion, body.nombre)
    return {"ok": True, "id_proyecto": id_proyecto, "creada": True}


# ---------------------------------------------------------------------------
# DASHBOARD: el reporte de aSa que hoy vive en Power BI
# ---------------------------------------------------------------------------
# EL REPORTE. La sincronización con aSa NO vive aquí: está en asa_sync.py, porque la
# llaman dos clientes distintos (estos endpoints y el reloj de asa_scheduler.py) y no
# puede haber dos copias que se desincronicen.
# ---------------------------------------------------------------------------
# LOS ESTADOS DEL PEDIDO EN aSa, y qué significan de verdad (dato del usuario, 29-sep —
# no se deduce de los nombres):
#
#   Open        el pedido está creado y todavía no entra a producción.
#   Processed   LE SACARON TARJETA AL ÍTEM: está en producción o ya producido.
#   Shipped     despachado. En 2026 son 4.297 de 5.191, el 83%.
#   Cancelled   anulado. No es trabajo, no aparece nunca.
#   Incomplete  incompleto (3 casos en 2026).
#
# Cuáles se muestran lo decide el USUARIO con los botones de la caja de programados, no
# este archivo: `Processed` y `Shipped` se encienden y apagan. Por defecto se ve el
# trabajo vivo —Open, Processed e Incomplete— y lo despachado queda fuera, porque si no
# entierra a los que de verdad están por salir.
# Anulado: no es trabajo, no se manda al front y no hay botón que lo encienda.
ESTADO_NUNCA = "Cancelled"

# QUÉ SEPARA LAS DOS CAJAS, y es un estado de aSa, no una fecha inventada por nosotros.
# `getScheduling` clasifica cada código de control en Unscheduled / Scheduled / Confirmed.
# Los dos últimos están agendados en planta: ésos son los PROGRAMADOS. `Unscheduled` es el
# STOCK DISPONIBLE: cubicado, pero sin compromiso de salida.
#
# Se llegó acá corrigiendo dos veces. Primero se usó `PromisedDeliveryDate`, un campo DEL
# PEDIDO que no siempre se llena, y 13 códigos de 2026 aparecían como stock estando en
# producción o despachados. El usuario lo cazó con una frase que es la regla: «nada que
# pase a producción puede no tener fecha de scheduling». La tenía: lo que faltaba era
# mirar la programación de planta en vez del pedido.
ESTADOS_PLANTA_PROGRAMADO = ("Scheduled", "Confirmed")
# LOS ÚNICOS DOS ESTADOS CON BOTÓN, y son los que el usuario pidió: poder sacar de la
# vista lo que ya está en producción y lo que ya se despachó. Generar un botón por cada
# estado presente fue una generalización mía que nadie pidió, y metía botones que no
# significan nada como filtro —`Open` es la base de la caja, no algo que uno quiera
# quitar—. Lo que no tiene botón se ve siempre.
ESTADOS_CON_BOTON = ("Processed", "Shipped")
# El único que arranca apagado. En 2026 son 4.288 de 4.557 con fecha de despacho —el 94%—
# y si se muestran entierran a los 269 que de verdad están por salir. Los demás estados
# arrancan encendidos, y los botones los arma el front con lo que de verdad hay en la caja.
ESTADO_APAGADO_POR_DEFECTO = "Shipped"
# EL BOTÓN LLEVA EL NOMBRE REAL DE aSa, no una traducción. Traducirlos fue un error:
# «Por producir» y «Sin terminar» los inventé yo, y el usuario no podía saber qué campo
# estaba dejando fuera al apagar un botón. El significado va como explicación, que es
# donde corresponde — sobre todo porque de `Processed` nadie lo deduce.
NOMBRES_ESTADO = {
    "Open":       "Open",
    "Processed":  "Processed",
    "Shipped":    "Shipped",
    "Incomplete": "Incomplete",
    "Cancelled":  "Cancelled",
}
# Qué significa cada uno, en el globo del botón.
EXPLICA_ESTADO = {
    "Open":       "Open — el pedido está creado y todavía no entra a producción",
    # Dato del usuario (29-sep): no es «procesado administrativamente».
    "Processed":  "Processed — le sacaron tarjeta al ítem: está en producción o ya producido",
    "Shipped":    "Shipped — despachado, ya salió a la obra",
    "Incomplete": "Incomplete — pedido que quedó a medio cargar en aSa (varios son pruebas)",
    "Cancelled":  "Cancelled — anulado en aSa: se cubicó, pero no es trabajo",
}


def _estado_reloj() -> dict:
    """Si el refresco automático está encendido y cuándo toca. Nunca revienta el reporte:
    es información de apoyo, no el dato."""
    try:
        from . import asa_scheduler
        return asa_scheduler.estado()
    except Exception:
        return {"activo": False, "corriendo": False, "horarios": [], "proxima": None}


@router.post("/programacion/asa/sincronizar-pedidos")
def asa_sincronizar_pedidos(anio: Optional[int] = None, user=Depends(get_current_user)):
    """Trae un AÑO completo de pedidos. Es la carga inicial, que se hace una vez por año;
    el refresco de todos los días lo hace el reloj con `sincronizar_incremental`, que trae
    sólo lo que cambió y tarda segundos."""
    from . import asa, asa_sync
    _exigir_admin(user)
    if not asa.configurado():
        raise HTTPException(status_code=503, detail="aSa no está configurado.")
    anio = int(anio or date.today().year)
    if not (2015 <= anio <= date.today().year + 1):
        raise HTTPException(status_code=400, detail="Año fuera de rango.")
    try:
        r = asa_sync.sincronizar_pedidos(anio, lanzado_por=user.get("email", "?"))
        # La programación de planta va SIEMPRE detrás de los pedidos, nunca sola: sólo
        # actualiza filas que ya existen, así que si corriera antes no encontraría nada.
        p = asa_sync.sincronizar_planta(lanzado_por=user.get("email", "?"))
        r["planta"] = p["filas"]
    except asa.AsaError as e:
        raise HTTPException(status_code=502, detail=str(e))
    # El desglose del consumo del mismo año (sub-tab «Consumo»). Si falla, los pedidos ya
    # quedaron: se avisa en la respuesta y no se tumba la carga.
    try:
        r["consumo"] = asa_sync.sincronizar_consumo(anio, lanzado_por=user.get("email", "?"))["filas"]
    except asa.AsaError as e:
        r["consumo_error"] = str(e)
    audit(user.get("email", "?"), "asa_sync_pedidos",
          f"{anio}: {r['filas']} CC, {r['nuevas']} nuevos, {r['planta']} con planta")
    return dict(r, ok=True)


@router.post("/programacion/asa/sincronizar-ahora")
def asa_sincronizar_ahora(user=Depends(get_current_user)):
    """Dispara a mano el MISMO refresco incremental que corre el reloj. Sirve para dos
    cosas: traer lo de hoy sin esperar al próximo turno, y comprobar que el automático
    funciona sin tener que esperar a las 06:00."""
    from . import asa, asa_sync
    _exigir_admin(user)
    if not asa.configurado():
        raise HTTPException(status_code=503, detail="aSa no está configurado.")
    try:
        r = asa_sync.sincronizar_incremental(lanzado_por=user.get("email", "?"))
    except asa.AsaError as e:
        raise HTTPException(status_code=502, detail=str(e))
    audit(user.get("email", "?"), "asa_sync_incremental", f"{r['filas']} CC, {r['nuevas']} nuevos")
    return dict(r, ok=True)


@router.get("/programacion/asa/reporte")
def asa_reporte(anio: Optional[int] = None, meses: str = "",
                user=Depends(get_current_user)):
    """Los pedidos del período, para que el front arme las dos tablas.

    LAS DOS TABLAS. POR PROGRAMAR son los pedidos SIN fecha de despacho; PROGRAMADOS, los
    que ya la tienen. Eso es todo: no hay un campo «programado» en aSa.

    POR QUÉ SE MANDAN TODAS LAS FILAS Y NO LAS YA FILTRADAS. Los botones de estado tienen
    que mostrar CUÁNTO HAY DETRÁS de cada uno, y ese número depende de la obra y del
    cubicador que el usuario tenga marcados —que se filtran en el navegador—. Si el
    backend filtrara por estado, los conteos serían del año entero y mentirían: con una
    obra seleccionada decían «En producción 148» cuando esa obra tenía cero. Pasó.
    Un año completo son ~5.100 filas y 870 KB; con un mes elegido, la doceava parte.

    Los ANULADOS (Cancelled) sí se mandan, pero sólo para UNA cosa: la barra por estado de
    la lista de obras en «Obras aSa» —el usuario quiere ver cuánto se cubicó y se anuló—.
    El front los separa con `estado_nunca` y ningún otro cuadro los cuenta: no son trabajo.

    El año y el mes filtran por `order_date`, la única fecha que tienen las dos tablas.
    PROGRAMADOS va con la fecha más reciente arriba."""
    _exigir_lectura(user)
    # `anio = 0` significa TODOS LOS AÑOS. Hace falta un valor explícito porque «sin año»
    # ya quería decir «el actual»: el usuario pide que volver a tocar el año encendido lo
    # suelte y muestre la historia completa, y eso no se puede expresar con la ausencia
    # del parámetro sin romper la primera carga.
    todos, anio = _anio_o_todos(anio)
    lista_meses = _lista_meses(meses)
    cond_periodo, params = _periodo_del_reporte(todos, anio, lista_meses)

    with get_conn() as conn:
        with conn.cursor() as cur:
            # promised_date DESC deja arriba la fecha más reciente de PROGRAMADOS; los NULL
            # (POR PROGRAMAR) caen al final ordenados por obra. Un solo ORDER BY sirve a las
            # dos tablas, y el front no reordena nada.
            cur.execute(
                # LA FECHA QUE MANDA es la de PLANTA, y la del pedido es sólo el
                # respaldo. `PromisedDeliveryDate` es un campo del pedido que no siempre
                # se llena: sin esto, 13 códigos de 2026 salían como «stock por programar»
                # estando en producción o ya despachados. Lo cazó el usuario: «nada que
                # pase a producción puede no tener fecha de scheduling».
                "SELECT control_code, job_name, descr, detail_person,"
                "       COALESCE(proj_ship_date, promised_date) AS fecha, estado, kg,"
                "       ship_id, sched_estado, proj_fab_date,"
                # `mes` y `asa_job_id` los pide el dashboard de Obras: el resumen mensual
                # necesita el mes de cada fila, y el listado de códigos muestra el id de
                # la obra. Salen de la misma consulta para no hacer otra.
                "       EXTRACT(MONTH FROM order_date)::int AS mes, p.asa_job_id,"
                # `anio` va en cada fila para el cuadro «Cubicado por mes»: con todos los
                # años elegidos, sus columnas son los años y no los meses.
                "       anio,"
                # Tipo y segmento de la obra (lo que cargan los cubicadores): van en cada
                # fila para que sean filtros de todos los tabs y la base del «Resumen».
                "       t.tipo, t.segmento,"
                # LAS DOS FECHAS DEL CÓDIGO. aSa no tiene una de «cubicación terminada»
                # (no está en getOrderSummary, getOrderItemView ni getScheduling): la del
                # pedido es la que no se mueve y la última modificación es lo más cercano
                # a cuándo se dejó de cubicar, con la salvedad de que fabricar y despachar
                # también la mueven. Viajan las dos y la pantalla dice qué es cada una.
                "       p.order_date, p.ultima_mod"
                "  FROM asa_pedidos p"
                "  LEFT JOIN asa_obra_atributos t ON t.asa_job_id = p.asa_job_id" + cond_periodo +
                # Los ANULADOS sí viajan (antes no): la lista de obras de «Obras aSa» los
                # muestra en su barra por estado. El front los separa (`estado_nunca`) y
                # ningún otro cuadro los cuenta.
                _y_o_donde(cond_periodo) + "job_name !~* %s AND p.asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)"
                " ORDER BY COALESCE(proj_ship_date, promised_date) DESC NULLS LAST,"
                "          job_name, descr, control_code",
                params + [PATRON_OBRAS_FUERA])
            filas = [_fila_del_reporte(r) for r in cur.fetchall()]
            # Los años y las personas salen de TODO el espejo, no del filtro: si salieran
            # del filtro, al elegir un mes desaparecerían los botones de los otros.
            cur.execute("SELECT DISTINCT anio FROM asa_pedidos WHERE anio IS NOT NULL ORDER BY anio")
            anios = [r[0] for r in cur.fetchall()]
            cur.execute("SELECT DISTINCT detail_person FROM asa_pedidos "
                        " WHERE detail_person IS NOT NULL AND detail_person <> '' ORDER BY 1")
            personas = [r[0] for r in cur.fetchall()]
            # EL MISMO FILTRO DE OBRAS QUE LAS FILAS. Este contador se compara contra las
            # filas que viajan marcadas como anuladas, así que si cuenta sobre un universo
            # distinto los dos números no cuadran. Se notó al sacar las obras «- BARRAS»:
            # la lista dejó de traerlas y el contador las seguía sumando.
            cur.execute("SELECT COUNT(*) FROM asa_pedidos" + cond_periodo +
                        _y_o_donde(cond_periodo) +
                        "estado = %s AND job_name !~* %s AND asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)",
                        params + [ESTADO_NUNCA, PATRON_OBRAS_FUERA])
            anulados = cur.fetchone()[0]
            espejo = _espejo_del_reporte(cur, todos, anio)

    return {
        "anio": anio, "meses": lista_meses,
        "anios": anios, "personas": personas,
        "estado_apagado_por_defecto": ESTADO_APAGADO_POR_DEFECTO,
        "estados_con_boton": list(ESTADOS_CON_BOTON),
        "estados_planta_programado": list(ESTADOS_PLANTA_PROGRAMADO),
        "tipos": list(TIPOS_OBRA), "segmentos": list(SEGMENTOS_OBRA),
        "nombres_estado": NOMBRES_ESTADO,
        "explica_estado": EXPLICA_ESTADO,
        "anulados": anulados,
        "estado_nunca": ESTADO_NUNCA,
        "filas": filas,
        # EL RELOJ, en la misma respuesta: sin esto la pantalla no puede explicar por qué
        # el espejo tiene la edad que tiene. El reloj vive en el proceso web y sólo se
        # enciende con ASA_SYNC_ACTIVO=1; apagado, el espejo sólo se mueve con el botón.
        "reloj": _estado_reloj(),
        "espejo": espejo,
    }


def _anio_o_todos(anio):
    """(todos, año) del parámetro `anio`: 0 = todos los años, vacío = el actual."""
    todos = (anio is not None and int(anio) == 0)
    anio = 0 if todos else int(anio or date.today().year)
    return todos, anio


def _lista_meses(meses):
    """«1,2,13,x» → [1, 2]: sólo los meses válidos."""
    return [int(m) for m in meses.split(",") if m.strip().isdigit() and 1 <= int(m) <= 12]


def _periodo_del_reporte(todos, anio, lista_meses):
    """El WHERE del año y los meses (vacío si no se filtra) y sus parámetros."""
    where = [] if todos else ["anio = %s"]
    params: list = [] if todos else [anio]
    if lista_meses:
        where.append("EXTRACT(MONTH FROM order_date) = ANY(%s)")
        params.append(lista_meses)
    cond_periodo = (" WHERE " + " AND ".join(where)) if where else ""
    return cond_periodo, params


def _y_o_donde(cond_periodo):
    """Cómo se pega la siguiente condición: con AND si ya hay WHERE, si no con WHERE."""
    return (" AND " if cond_periodo else " WHERE ")


def _fila_del_reporte(r):
    """Una fila de pedido del reporte.

    `promesa` es la fecha que decide en qué caja cae la fila; `guia` la acompaña porque un
    pedido CON GUÍA salió de verdad aunque no tenga fecha en ninguna de las dos fuentes
    (pasa: 1 caso en 2026). `programado` lo decide el BACKEND y viaja resuelto: es la
    regla de negocio y no puede quedar repartida entre el servidor y el navegador. Un
    pedido CON GUÍA salió de verdad aunque aSa lo tenga sin agendar (pasa: 4 casos en
    2026), así que tampoco es stock."""
    return {"cc": r[0], "obra": r[1], "descr": r[2] or "", "persona": r[3],
            "promesa": _iso_o_nada(r[4]),
            "estado": r[5], "kg": float(r[6] or 0),
            "guia": r[7], "planta": r[8],
            "fab": _iso_o_nada(r[9]),
            "mes": r[10], "job": r[11], "anio": r[12],
            "tipo": r[13], "segmento": r[14],
            "pedido": r[15].isoformat() if r[15] else None,
            "ultima_mod": r[16].isoformat() if r[16] else None,
            "programado": bool(r[8] in ESTADOS_PLANTA_PROGRAMADO or r[7])}


def _espejo_del_reporte(cur, todos, anio):
    """El estado del espejo de pedidos del año (o de todos): cuántas filas, cuándo se
    trajo, cómo fue el último intento y cuántas corridas van fallando."""
    if todos:
        cur.execute("SELECT COUNT(*), MAX(visto_el) FROM asa_pedidos")
    else:
        cur.execute("SELECT COUNT(*), MAX(visto_el) FROM asa_pedidos WHERE anio = %s", (anio,))
    n_anio, ultimo = cur.fetchone()
    # CÓMO FUE EL ÚLTIMO INTENTO DE TRAER ESTE AÑO. `ultima_sync` dice cuándo se
    # trajo la info; esto dice si lo último que se intentó funcionó. Hacían falta
    # los dos: el 6-oct la carga de 2026 se atoró, el espejo se quedó con los
    # datos de una semana antes y en pantalla no se veía nada raro.
    cur.execute("""SELECT endpoint, fin, filas, ok, detalle FROM asa_sync
                     WHERE endpoint = %s ORDER BY id DESC LIMIT 1""",
                ("getOrderSummary/%d" % anio,) if not todos else ("getOrderSummary",))
    intento = cur.fetchone()
    # CUÁNDO SE MIRÓ, QUE NO ES CUÁNDO CAMBIÓ (29-oct). `ultima_sync` sale de la
    # última fila que cambió: si el reloj corre bien y no hay novedades, esa fecha
    # no se mueve y el dato se ve viejo sin estarlo. Esto dice cuándo fue la última
    # corrida BUENA de pedidos —traiga lo que traiga— y cuántas van fallando desde
    # entonces, que es lo único que responde «¿está al día?».
    cur.execute("""SELECT MAX(fin) FROM asa_sync
                    WHERE ok AND endpoint LIKE 'getOrderSummary%' AND fin IS NOT NULL""")
    ultima_ok = cur.fetchone()[0]
    # El %% va doble: con parámetros, psycopg lee «%'» como un marcador y revienta.
    cur.execute("""SELECT COUNT(*), MAX(detalle) FROM asa_sync
                    WHERE endpoint LIKE 'getOrderSummary%%' AND NOT ok
                      AND inicio > COALESCE(%s, '-infinity'::timestamptz)""", (ultima_ok,))
    fallos_desde, ultimo_detalle = cur.fetchone()
    return {"filas_anio": n_anio or 0,
            "ultima_sync": _iso_o_nada(ultimo),
            "ultima_corrida_ok": _iso_o_nada(ultima_ok),
            "fallos_desde": fallos_desde or 0,
            "fallo_detalle": ultimo_detalle,
            "ultimo_intento": ({"fin": _iso_o_nada(intento[1]),
                                "filas": intento[2], "ok": intento[3], "detalle": intento[4]}
                               if intento else None)}


# A partir de cuántos meses un stock deja de ser stock. Medido sobre el espejo: de las
# 10.678 toneladas sin agendar, el 67% se pidió hace más de un año y sólo el 16% en los
# últimos tres meses. Un número grande de stock se lee como salud cuando en realidad es
# bodega, así que la parte añeja se informa aparte en vez de sumarse en silencio.
MESES_STOCK_ANEJO = 12
# «Todo» en la ventana de movimiento: cien años, o sea la historia completa del espejo.
VENTANA_TODO = 1200

# ATRIBUTOS DE OBRA que aSa no tiene y los cubicadores cargan a mano (tab «Atributos»).
# Se guarda el texto tal como se muestra; esto es lo único que se acepta. Antes de crear
# la tabla se miró si aSa ya lo traía: sus custom fields por obra son USC, Correo_USC,
# Calculista, Ton_Proyecto y Tipo_Obra (EDIFICACION/INFRAESTRUCTURA/YPS). Ninguno es esto.
TIPOS_OBRA = ("Cubicación", "Digitación")
# «Otros» volvió a pedido del usuario: el retail (Sodimac) no es 1&2 ni 4&5 ni YPS.
SEGMENTOS_OBRA = ("1 y 2", "4 y 5", "YPS", "Otros")
# Lo que no tiene segmento cargado se muestra como tal y no se esconde: si se dejara
# fuera, los porcentajes del resumen mensual no sumarian cien y nadie sabria por que.
SIN_SEGMENTO = "(sin segmento)"
# QUIÉN ESTÁ VIGENTE. Se mira la actividad y no una lista de nombres: una lista escrita a
# mano se desactualiza sola en cuanto alguien entra o sale, y nadie se acuerda de editarla.
#
# DOS CONDICIONES, y la segunda hace falta. Sólo con «cubicó hace poco» entran once de doce
# personas, incluidas las que hicieron ocho toneladas en el año —un apoyo puntual, no un
# cubicador del equipo— y el gráfico queda con once barras por mes, ilegible. Pidiendo
# además que aporte al menos el 1% del año quedan siete, y son exactamente las siete que
# están en el área de Cubicaciones en la plataforma. El resto sigue en la lista, con su
# tonelaje a la vista, a un clic de entrar.
MESES_VIGENTE = 3
MINIMO_VIGENTE = 0.01
# Lo que el tab manda cuando se filtra por «(sin)» segmento o «(sin)» tipo.
SIN_FILTRO = "(sin)"


def _csv(valor: str) -> list:
    """Un parámetro «a,b,c» como lista. Vacío = sin filtro, que es lo que manda el tab
    cuando no hay nada marcado."""
    return [v for v in (valor or "").split(",") if v.strip()]

# OBRAS QUE NO SON OBRAS. Tres grupos, y los tres quedan fuera de todo reporte:
#   · las de PRUEBA de aSa («Obra de Prueba», «Prueba Moldajes IB») y la que se llama
#     «NO USAR». El usuario pidió sacarlas «lisa y llanamente»;
#   · las «- BARRAS» (8-oct). Son 260 obras y 15,8 millones de kilos: barra dimensionada
#     que se corta y se despacha, sin despiece ni cubicación detrás. Mezcladas con el
#     resto distorsionan todo lo que se mida — en 2025 eran el 20% del tonelaje y en 2026
#     el 17%— y el usuario ya lo había dicho de los reclamos: «las obras de barras no
#     aplican a la data».
# Regex de Postgres con bordes de palabra (\m \M), sin distinguir mayúsculas. El borde
# importa: así entra «SACK - BARRAS DIMENSIONADAS» y no entraría una obra que dijera
# «BARRASCO».
PATRON_OBRAS_FUERA = r"\m(prueba|no usar|barras)\M"


@router.get("/programacion/asa/cubicador")
def asa_cubicador(meses: int = 3, user=Depends(get_current_user)):
    """La foto de HOY: qué obras están activas, quién las lleva y cuál se está quedando
    sin trabajo.

    UNA FILA POR OBRA, no por persona+obra. Agrupar por persona generaba alarmas falsas:
    una obra puede pasar de manos, y el que la llevaba antes aparecía «sin cola» cuando
    ya no la lleva.

    QUIÉN LA LLEVA = quien más kilos aportó DENTRO DE LA VENTANA. Antes era «el último
    que detalló algo», y eso le entregaba la obra a quien hizo un solo código: Dvenegas
    quedaba a cargo de SACYR - HOSPITAL SOTERO DEL RÍO, de 10.393 toneladas, habiendo
    aportado el 6%. Con el peso dentro de la ventana el asignado aporta un 96% en
    promedio, y sólo 2 obras de 148 quedan con alguien por debajo de la mitad. Si en la
    ventana nadie detalló nada —puede pasar si la obra entró por una fecha de despacho—
    se cae al último que detalló alguna vez, para que la fila nunca quede sin dueño.

    OBRA ACTIVA = tuvo movimiento en los últimos `meses`. NO «la que tiene pendiente»:
    ésa fue la primera idea y escondía justo la alarma — una obra que se comió su stock
    y se quedó sin nada que cubicar desaparecía, cuando es la que hay que mirar.

    DOS NIVELES DE AVISO, porque no son lo mismo:
      sin_nada  · ni stock ni agendado. Se quedó sin trabajo.
      sin_stock · tiene cola agendada pero nada esperando detrás. Se le va a acabar.

    Y EL STOCK LLEVA SU EDAD: `st_viejo_*` es la parte pedida hace más de un año, que
    en la práctica ya no va a salir. Sin eso, 1.150 toneladas de stock parecen trabajo
    cuando 968 son de 2024 y 2025 (caso real: CRCC - HOSPITAL COQUIMBO).

    NO usa el filtro de año y mes: lo pendiente es pendiente sin importar cuándo se pidió.
    Y agrega en la base — por obra son cientos de filas; mandar el detalle para que el
    navegador sumara serían 25.000.
    """
    _exigir_lectura(user)
    # `meses = 0` es «Todo». OJO: un `meses or 3` convertía ese 0 en 3, y el chip «Todo»
    # del tab mostraba en silencio la misma ventana de tres meses.
    meses = max(0, min(int(3 if meses is None else meses), 120))
    ventana = meses or VENTANA_TODO
    prog = "(sched_estado IN %s OR ship_id IS NOT NULL)" % (ESTADOS_PLANTA_PROGRAMADO,)
    vivo = "COALESCE(estado,'') <> 'Shipped'"
    stock = f"NOT {prog} AND {vivo}"
    anejo = f"{stock} AND order_date < CURRENT_DATE - make_interval(months => {MESES_STOCK_ANEJO})"
    sql = f"""
        WITH vivos AS (
            SELECT * FROM asa_pedidos WHERE COALESCE(estado,'') <> %s AND job_name !~* %s AND asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)
        ),
        activas AS (
            SELECT DISTINCT job_name FROM asa_pedidos
             WHERE GREATEST(order_date, proj_ship_date) >= CURRENT_DATE - make_interval(months => %s)
        ),
        -- Quién la lleva: el que MÁS kilos aportó dentro de la ventana.
        dominante AS (
            SELECT DISTINCT ON (job_name) job_name, detail_person, kg
              FROM (SELECT job_name, detail_person, SUM(kg) AS kg
                      FROM vivos
                     WHERE COALESCE(detail_person,'') <> ''
                       AND GREATEST(order_date, proj_ship_date) >= CURRENT_DATE - make_interval(months => %s)
                     GROUP BY 1, 2) x
             ORDER BY job_name, kg DESC
        ),
        -- Respaldo: si en la ventana nadie detalló, el último de toda la historia.
        ultimo AS (
            SELECT DISTINCT ON (job_name) job_name, detail_person
              FROM vivos WHERE COALESCE(detail_person,'') <> ''
             ORDER BY job_name, GREATEST(order_date, proj_ship_date) DESC NULLS LAST
        )
        SELECT p.job_name,
               MAX(p.asa_job_id),
               COALESCE(d.detail_person, u.detail_person)                     AS lleva,
               COUNT(*) FILTER (WHERE {stock})                                AS st_cc,
               COALESCE(SUM(p.kg) FILTER (WHERE {stock}), 0)                  AS st_kg,
               COUNT(*) FILTER (WHERE {anejo})                                AS stv_cc,
               COALESCE(SUM(p.kg) FILTER (WHERE {anejo}), 0)                  AS stv_kg,
               COUNT(*) FILTER (WHERE {prog} AND {vivo})                      AS pr_cc,
               COALESCE(SUM(p.kg) FILTER (WHERE {prog} AND {vivo}), 0)        AS pr_kg,
               COUNT(*) FILTER (WHERE NOT {vivo})                             AS de_cc,
               COALESCE(SUM(p.kg) FILTER (WHERE NOT {vivo}), 0)               AS de_kg,
               MAX(GREATEST(p.order_date, p.proj_ship_date))                  AS ultimo,
               STRING_AGG(DISTINCT p.detail_person, ', ')                     AS detallaron,
               MAX(t.tipo), MAX(t.segmento)
          FROM vivos p
          JOIN activas a ON a.job_name = p.job_name
          LEFT JOIN dominante d ON d.job_name = p.job_name
          LEFT JOIN ultimo u ON u.job_name = p.job_name
          LEFT JOIN asa_obra_atributos t ON t.asa_job_id = p.asa_job_id
         GROUP BY p.job_name, COALESCE(d.detail_person, u.detail_person)
         ORDER BY 5 DESC
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (ESTADO_NUNCA, PATRON_OBRAS_FUERA, ventana, ventana))
            filas = []
            for r in cur.fetchall():
                st_cc, pr_cc = r[3], r[7]
                filas.append({
                    "obra": r[0], "job": r[1], "lleva": r[2],
                    "st": st_cc, "stkg": float(r[4]),
                    "stv": r[5], "stvkg": float(r[6]),
                    "pr": pr_cc, "prkg": float(r[8]),
                    "de": r[9], "dekg": float(r[10]),
                    "ultimo": r[11].isoformat() if r[11] else None,
                    "detallaron": r[12],
                    "tipo": r[13], "segmento": r[14],
                    # Ninguno se filtra por tamaño: ordenando por kilos las que importan
                    # quedan arriba solas, y un umbral fijo escondería casos en silencio.
                    "sin_nada": (st_cc == 0 and pr_cc == 0),
                    "sin_stock": (st_cc == 0 and pr_cc > 0),
                })
            cur.execute("SELECT DISTINCT detail_person FROM asa_pedidos "
                        " WHERE detail_person IS NOT NULL AND detail_person <> '' ORDER BY 1")
            personas = [r[0] for r in cur.fetchall()]
    return {"meses": meses, "meses_anejo": MESES_STOCK_ANEJO,
            "filas": filas, "personas": personas}


def _cubicadores(porcub: dict, vigentes: set) -> list:
    """Cada cubicador con su serie mensual, de mayor a menor, y si está vigente.
    Función aparte y pura: la regla de quién entra preseleccionado se prueba sin base."""
    total = sum(sum(v) for v in porcub.values()) or 1.0
    return sorted(
        [{"nombre": p, "meses": v, "total": sum(v),
          "vigente": bool(p in vigentes and sum(v) / total >= MINIMO_VIGENTE)}
         for p, v in porcub.items()],
        key=lambda c: -c["total"])


@router.get("/programacion/asa/mensual")
def asa_mensual(anio: Optional[int] = None, obras: str = "", personas: str = "",
                segmentos: str = "", tipos: str = "", user=Depends(get_current_user)):
    """EL RESUMEN DEL AÑO, MES A MES, Y CONTRA EL AÑO ANTERIOR.

    Los tres cuadros que ya existen —por cubicador, por segmento, por tipo— parten los
    kilos del año elegido. Éste responde otras preguntas, y por eso vive aparte:

      · ¿vamos mejor o peor que el año pasado? Hoy hay que cambiar el chip de año y
        acordarse del número. Acá los dos años van en el mismo gráfico.
      · ¿cuántas OBRAS se cubicaron cada mes? Los kilos no lo dicen: 2026 lleva unos 95
        frentes abiertos por mes, y eso es otra cosa que el tonelaje.
      · ¿el trabajo se está partiendo en códigos más chicos? Los kilos por código lo
        muestran y no se ve en ningún otro cuadro.
      · ¿cómo se mueve la MEZCLA por segmento? El cuadro por segmento muestra kilos
        absolutos, donde un mes flojo baja todas las barras; la participación en por
        ciento muestra si uno está comiéndose al otro.

    SE AGREGA EN LA BASE y no en el navegador: son 5.350 códigos de un año y mandar el
    detalle para que el front los sume es trabajo que la base hace mejor.

    El año de las obras que ya no se mueven no se excluye acá: esto cuenta lo CUBICADO en
    su momento, que pasó igual aunque la obra hoy esté cerrada.
    """
    _exigir_lectura(user)
    hoy = date.today()
    anio = int(anio or hoy.year)
    # LOS FILTROS DEL TAB APLICAN ACÁ TAMBIÉN. El usuario preguntó si estaban activos y no
    # lo estaban: este panel traía su propia data sin mirarlos, así que marcar una obra
    # arriba no cambiaba nada abajo y los números de dos cuadros vecinos no cuadraban.
    #
    # EL AÑO Y EL MES SON LA EXCEPCIÓN, a propósito. El año lo elige este panel —comparar
    # años es justamente lo que hace— y el mes NO se aplica: con un mes marcado quedaría
    # una sola barra y los doce meses son el eje del gráfico. Eso se dice en pantalla.
    cond, args = _filtros_del_mensual(obras, personas, segmentos, tipos)
    filtro = (" AND " + " AND ".join(cond)) if cond else ""
    # El JOIN con los atributos hace falta sólo si se filtra por segmento o tipo, pero
    # ponerlo siempre no cuesta nada y evita armar dos consultas distintas.
    unir = " LEFT JOIN asa_obra_atributos at ON at.asa_job_id = p.asa_job_id"
    with get_conn() as conn:
        with conn.cursor() as cur:
            # Los dos años de una vez: comparar es el punto de este cuadro.
            cur.execute(
                """SELECT EXTRACT(YEAR FROM p.order_date)::int,
                          EXTRACT(MONTH FROM p.order_date)::int,
                          COALESCE(SUM(p.kg), 0), COUNT(*), COUNT(DISTINCT p.asa_job_id),
                          COUNT(DISTINCT NULLIF(TRIM(p.detail_person), ''))
                     FROM asa_pedidos p""" + unir + """
                    WHERE p.order_date IS NOT NULL
                      AND EXTRACT(YEAR FROM p.order_date)::int IN (%s, %s)
                      AND p.job_name !~* %s AND p.asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)""" + filtro + """
                    GROUP BY 1, 2 ORDER BY 1, 2""",
                tuple([anio, anio - 1, PATRON_OBRAS_FUERA] + args))
            meses = _meses_del_mensual(cur.fetchall())
            # La mezcla por segmento. El segmento no está en aSa: lo cargan los cubicadores
            # en el tab de Atributos, así que lo que no tiene va a «(sin segmento)» y se
            # muestra — esconderlo haría que los porcentajes no sumen cien y nadie sepa por qué.
            cur.execute(
                """SELECT EXTRACT(MONTH FROM p.order_date)::int,
                          COALESCE(NULLIF(TRIM(at.segmento), ''), %s),
                          COALESCE(SUM(p.kg), 0)
                     FROM asa_pedidos p""" + unir + """
                    WHERE EXTRACT(YEAR FROM p.order_date)::int = %s
                      AND p.job_name !~* %s AND p.asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)""" + filtro + """
                    GROUP BY 1, 2 ORDER BY 1, 2""",
                tuple([SIN_SEGMENTO, anio, PATRON_OBRAS_FUERA] + args))
            segmentos = _segmentos_del_mensual(cur.fetchall())
            cur.execute(
                """SELECT DISTINCT EXTRACT(YEAR FROM order_date)::int
                     FROM asa_pedidos WHERE order_date IS NOT NULL ORDER BY 1 DESC""")
            anios = [r[0] for r in cur.fetchall()]
            # TODOS LOS AÑOS, MES A MES. El gráfico de dos años contesta «cómo vamos»;
            # éste contesta «cómo se mueve el año», que es otra cosa: la estacionalidad se
            # ve cuando están los cinco años encima, no dos.
            cur.execute(
                """SELECT EXTRACT(YEAR FROM p.order_date)::int,
                          EXTRACT(MONTH FROM p.order_date)::int, COALESCE(SUM(p.kg), 0)
                     FROM asa_pedidos p""" + unir + """
                    WHERE p.order_date IS NOT NULL AND p.job_name !~* %s AND p.asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)""" + filtro + """
                    GROUP BY 1, 2 ORDER BY 1, 2""", tuple([PATRON_OBRAS_FUERA] + args))
            por_anio = _doce_meses_por(cur.fetchall())
            # CADA CUBICADOR, MES A MES, en el año elegido. Y quién sigue VIGENTE: no se
            # escribe a mano una lista de nombres —se desactualiza sola en cuanto alguien
            # entra o sale— sino que se mira quién cubicó en los últimos meses.
            cur.execute(
                """SELECT NULLIF(TRIM(p.detail_person), ''),
                          EXTRACT(MONTH FROM p.order_date)::int, COALESCE(SUM(p.kg), 0)
                     FROM asa_pedidos p""" + unir + """
                    WHERE EXTRACT(YEAR FROM p.order_date)::int = %s
                      AND p.job_name !~* %s AND p.asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)
                      AND NULLIF(TRIM(p.detail_person), '') IS NOT NULL""" + filtro + """
                    GROUP BY 1, 2""", tuple([anio, PATRON_OBRAS_FUERA] + args))
            porcub = _doce_meses_por(cur.fetchall())
            cur.execute(
                """SELECT DISTINCT NULLIF(TRIM(detail_person), '')
                     FROM asa_pedidos
                    WHERE order_date >= CURRENT_DATE - make_interval(months => %s)
                      AND job_name !~* %s AND asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida) AND NULLIF(TRIM(detail_person), '') IS NOT NULL""",
                (MESES_VIGENTE, PATRON_OBRAS_FUERA))
            vigentes = {r[0] for r in cur.fetchall()}

    def fila(a, m):
        d = (meses.get(a) or {}).get(m) or {}
        return {"kg": d.get("kg", 0.0), "codigos": d.get("codigos", 0),
                "obras": d.get("obras", 0), "gente": d.get("gente", 0)}

    # HASTA QUÉ MES SE COMPARA: el último mes CERRADO. Dos recortes, y los dos hacen falta.
    # Comparar doce meses contra nueve diría que vamos peor cuando lo único que pasa es que
    # el año no terminó. Y meter el mes en curso es el mismo error en chico: hoy es 8 de
    # octubre, y octubre lleva 762.883 kg contra los 3.724.953 de octubre del año pasado —
    # no es una caída del 80%, es que faltan tres semanas. El mes en curso se dibuja igual,
    # marcado, pero fuera del acumulado que se compara.
    en_curso = hoy.month if anio == hoy.year else 0
    hasta = (hoy.month - 1) if anio == hoy.year else 12
    datos = [{"mes": m, "actual": fila(anio, m), "previo": fila(anio - 1, m),
              "segmentos": segmentos.get(m) or {}} for m in range(1, 13)]
    def suma(a, campo, tope):
        return sum((meses.get(a) or {}).get(m, {}).get(campo, 0) for m in range(1, tope + 1))
    return {
        "anio": anio, "anios": anios, "hasta": hasta, "en_curso": en_curso,
        # Para el gráfico de todos los años, de más viejo a más nuevo: una serie temporal
        # al revés se lee mal aunque la leyenda lo diga.
        "por_anio": [{"anio": a, "meses": por_anio[a]} for a in sorted(por_anio)],
        # Los cubicadores, de mayor a menor en el año. `vigente` lo decide la actividad
        # reciente y no una lista escrita a mano.
        "cubicadores": _cubicadores(porcub, vigentes),
        "meses_vigente": MESES_VIGENTE,
        "meses": datos,
        "segmentos": sorted({s for v in segmentos.values() for s in v}),
        # El acumulado a la misma altura del año, que es la comparación que de verdad se usa.
        "acumulado": {
            "kg": suma(anio, "kg", hasta), "kg_previo": suma(anio - 1, "kg", hasta),
            "codigos": suma(anio, "codigos", hasta),
            "codigos_previo": suma(anio - 1, "codigos", hasta),
            # Las obras NO se suman por mes: una obra que trabajó en marzo y en abril es
            # una obra, no dos. Se cuenta aparte, sobre el año entero.
            "obras": 0, "obras_previo": 0,
        },
    }


def _filtros_del_mensual(obras, personas, segmentos, tipos):
    """Las condiciones de los filtros del tab (obra, cubicador, segmento, tipo) y sus
    parámetros. Segmento y tipo caen a «(sin)» cuando la obra no los tiene cargados."""
    cond, args = [], []
    for valores, sql in ((_csv(obras), "p.job_name = ANY(%s)"),
                         (_csv(personas), "NULLIF(TRIM(p.detail_person),'') = ANY(%s)"),
                         (_csv(segmentos), "COALESCE(NULLIF(TRIM(at.segmento,''),''), %s) = ANY(%s)"),
                         (_csv(tipos), "COALESCE(NULLIF(TRIM(at.tipo), ''), %s) = ANY(%s)")):
        if not valores:
            continue
        if "%s) = ANY" in sql:          # los que caen a «(sin)» cuando están vacíos
            cond.append(sql.replace("TRIM(at.segmento,'')", "TRIM(at.segmento)"))
            args.extend([SIN_FILTRO, valores])
        else:
            cond.append(sql)
            args.append(valores)
    return cond, args


def _meses_del_mensual(filas):
    """(año, mes, kg, códigos, obras, gente) → {año: {mes: {...}}}."""
    meses = {}
    for a, m, kg, cod, obras, gente in filas:
        meses.setdefault(a, {})[m] = {"kg": float(kg or 0), "codigos": cod,
                                      "obras": obras, "gente": gente}
    return meses


def _segmentos_del_mensual(filas):
    """(mes, segmento, kg) → {mes: {segmento: kg}}."""
    segmentos = {}
    for m, seg, kg in filas:
        segmentos.setdefault(m, {})[seg] = float(kg or 0)
    return segmentos


def _doce_meses_por(filas):
    """(clave, mes, kg) → {clave: [kg de enero … diciembre]} (0 en los meses sin fila)."""
    serie = {}
    for clave, m, kg in filas:
        serie.setdefault(clave, [0.0] * 12)[m - 1] = float(kg or 0)
    return serie


@router.get("/programacion/asa/items")
def asa_items(anio: Optional[int] = None, obras: str = "", personas: Optional[str] = None,
              segmentos: str = "", tipos: str = asa_items_logica.TIPO_POR_DEFECTO,
              copias: str = "contar", user=Depends(get_current_user)):
    """ÍTEMS POR CUBICADOR (10-dic): cuántos ítems cubica cada uno, con sus indicadores y
    el desglose por obra y por segmento. La lógica está en asa_items.py.

    Los filtros son los del Resumen mensual, con tres diferencias que pidió el usuario:
      · `tipos` viene en «Cubicación» si no se manda: las digitaciones no son ítems
        cubicados. Vacío = todos los tipos.
      · `personas` sin mandar = los internos vigentes del año (regla `_cubicadores`). La
        lista de cubicadores sale siempre completa, para los chips.
      · `copias=no` descuenta los códigos copiados (ver asa_items.sql_copias)."""
    _exigir_lectura(user)
    hoy = date.today()
    anio = int(anio or hoy.year)
    cond, args = _filtros_del_mensual(obras, "", segmentos, tipos)
    filtro = (" AND " + " AND ".join(cond)) if cond else ""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(asa_items_logica.sql_items(filtro),
                        tuple([SIN_SEGMENTO, anio, anio - 1, PATRON_OBRAS_FUERA] + args))
            filas = asa_items_logica.filas_items(cur.fetchall(), copias != "no")
            # Los códigos del año que todavía no traen ítems: el año no se ha vuelto a cargar.
            cur.execute("SELECT COUNT(*) FROM asa_pedidos WHERE anio = %s AND items IS NULL", (anio,))
            sin_dato = cur.fetchone()[0]
            cur.execute("SELECT DISTINCT anio FROM asa_pedidos WHERE anio IS NOT NULL ORDER BY 1 DESC")
            anios = [r[0] for r in cur.fetchall()]
    cubs = _cubicadores(asa_items_logica.serie_por_persona(filas, anio),
                        asa_items_logica.activos_al_cierre(filas, anio, hoy, MESES_VIGENTE))
    elegidos = _csv(personas) if personas is not None else [c["nombre"] for c in cubs if c["vigente"]]
    return dict(asa_items_logica.armar(filas, anio, elegidos, hoy),
                anio=anio, anios=anios, sin_dato=sin_dato, cubicadores=cubs, personas=elegidos,
                en_curso=hoy.month if anio == hoy.year else 0)


@router.get("/programacion/asa/atributos")
def asa_atributos(meses: int = 12, user=Depends(get_current_user)):
    """Las obras con movimiento en la ventana y lo que los cubicadores dijeron de cada
    una: tipo (Cubicación/Digitación) y segmento. Una fila por obra, con su job de aSa.

    NO exige admin: este tab existe para que lo llenen los cubicadores. La obra sale de
    los pedidos (agrupando por nombre, como el Cubicador) y no de `asa_obras`, porque una
    obra sin pedidos no tiene nada que catalogar."""
    meses = max(0, min(int(12 if meses is None else meses), 120))
    ventana = meses or VENTANA_TODO
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                WITH activas AS (
                    SELECT job_name, MAX(asa_job_id) AS job, SUM(kg) AS kg,
                           MAX(GREATEST(order_date, proj_ship_date)) AS ultimo
                      FROM asa_pedidos
                     WHERE COALESCE(estado,'') <> %s AND job_name !~* %s AND asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)
                     GROUP BY job_name
                    HAVING MAX(GREATEST(order_date, proj_ship_date))
                           >= CURRENT_DATE - make_interval(months => %s)
                )
                SELECT a.job_name, a.job, a.kg, a.ultimo,
                       t.tipo, t.segmento, t.editado_por, t.editado_el
                  FROM activas a
                  LEFT JOIN asa_obra_atributos t ON t.asa_job_id = a.job
                 ORDER BY a.job_name
                """, (ESTADO_NUNCA, PATRON_OBRAS_FUERA, ventana))
            filas = [{"obra": r[0], "job": r[1], "kg": float(r[2] or 0),
                      "ultimo": r[3].isoformat() if r[3] else None,
                      "tipo": r[4], "segmento": r[5], "editado_por": r[6],
                      "editado_el": r[7].isoformat() if r[7] else None}
                     for r in cur.fetchall()]
    return {"meses": meses, "filas": filas,
            "tipos": list(TIPOS_OBRA), "segmentos": list(SEGMENTOS_OBRA)}


class AtributosBody(BaseModel):
    tipo: Optional[str] = None
    segmento: Optional[str] = None


@router.put("/programacion/asa/atributos/{job}")
def asa_atributos_guardar(job: str, body: AtributosBody, user=Depends(get_current_user)):
    """Guarda el tipo y/o el segmento de una obra. SÓLO toca los campos que vienen en el
    cuerpo: mandar `{"tipo": null}` borra el tipo y deja el segmento como estaba. Sin esa
    regla, un clic en un botón pisaría lo que otro cubicador puso en el otro.

    Cualquier usuario del módulo puede escribir; queda registrado quién y cuándo."""
    job = (job or "").strip()
    if not job:
        raise HTTPException(status_code=400, detail="Falta el job de aSa.")
    enviados = _atributos_enviados(body)
    email = user.get("email", "?")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM asa_pedidos WHERE asa_job_id = %s LIMIT 1", (job,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Ese job no está en el espejo de aSa.")
            # Upsert campo a campo: en el UPDATE cada columna conserva su valor si no vino.
            cur.execute(
                """INSERT INTO asa_obra_atributos (asa_job_id, tipo, segmento, editado_por, editado_el)
                   VALUES (%s, %s, %s, %s, now())
                   ON CONFLICT (asa_job_id) DO UPDATE SET
                       tipo        = CASE WHEN %s THEN EXCLUDED.tipo ELSE asa_obra_atributos.tipo END,
                       segmento    = CASE WHEN %s THEN EXCLUDED.segmento ELSE asa_obra_atributos.segmento END,
                       editado_por = EXCLUDED.editado_por,
                       editado_el  = now()
                   RETURNING tipo, segmento, editado_por, editado_el""",
                (job, body.tipo, body.segmento, email, "tipo" in enviados, "segmento" in enviados))
            r = cur.fetchone()
            audit(email, "asa_atributos", f"{job}: " + ", ".join(
                f"{k}={getattr(body, k)!r}" for k in sorted(enviados)))
    return {"ok": True, "job": job, "tipo": r[0], "segmento": r[1],
            "editado_por": r[2], "editado_el": _iso_o_nada(r[3])}


def _atributos_enviados(body):
    """Los campos que vienen en el cuerpo, validados: 400 si no viene ninguno, 422 si
    el tipo o el segmento no es uno de los aceptados (None = borrarlo, vale)."""
    enviados = body.model_fields_set
    if not enviados:
        raise HTTPException(status_code=400, detail="No viene nada que guardar.")
    if "tipo" in enviados and body.tipo is not None and body.tipo not in TIPOS_OBRA:
        raise HTTPException(status_code=422, detail="Tipo no válido: " + " / ".join(TIPOS_OBRA))
    if "segmento" in enviados and body.segmento is not None and body.segmento not in SEGMENTOS_OBRA:
        raise HTTPException(status_code=422, detail="Segmento no válido: " + " / ".join(SEGMENTOS_OBRA))
    return enviados


@router.get("/programacion/usc")
def listar_usc(user=Depends(get_current_user)):
    """Los usuarios que pueden ser USC, y las obras asignadas a cada uno.

    Devuelve también `hay_usc`: hoy todavía no existen usuarios con rol 'usc' (el usuario
    los va a crear). Sin ese dato el tab se vería vacío y parecería roto."""
    _exigir_admin(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                # OJO con los dos nombres de la misma idea: en `users` la columna es `role`
                # (inglés) y en `proyecto_usuarios` es `rol` (español). Escribir `u.rol` no
                # da un resultado vacío: revienta la consulta entera, y el tab se ve en
                # blanco sin decir por qué. Ya pasó una vez.
                """SELECT u.id, u.email, u.nombre || ' ' || COALESCE(u.apellido,'') AS nombre, u.role,
                          (SELECT COUNT(*) FROM proyecto_usuarios pu
                            WHERE pu.user_id = u.id AND pu.rol = 'usc') AS obras
                     FROM users u
                    WHERE u.role = 'usc' AND COALESCE(u.activo, TRUE)
                    ORDER BY 3"""
            )
            usc = [{"id": r[0], "email": r[1], "nombre": (r[2] or "").strip() or r[1],
                    "rol": r[3], "obras": r[4]} for r in cur.fetchall()]
    return {"usc": usc, "hay_usc": bool(usc)}


@router.get("/programacion/obras-asignacion")
def obras_asignacion(user=Depends(get_current_user)):
    """Todas las obras de ArmaHub con su USC. Es la lista de la derecha del tab: se ve de
    una qué obras no tienen dueño, que es el dato que hoy no existe en ninguna parte."""
    _exigir_admin(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT p.id_proyecto, COALESCE(p.nombre_proyecto, p.id_proyecto),
                       p.asa_job_id, COALESCE(p.origen, 'armahub'),
                       u.id, u.email, COALESCE(u.nombre || ' ' || COALESCE(u.apellido,''), u.email),
                       (SELECT COUNT(*) FROM tareas_programacion t WHERE t.id_proyecto = p.id_proyecto),
                       (SELECT COUNT(*) FROM sector_estado se WHERE se.id_proyecto = p.id_proyecto)
                  FROM proyectos p
                  LEFT JOIN proyecto_usuarios pu ON pu.id_proyecto = p.id_proyecto AND pu.rol = 'usc'
                  LEFT JOIN users u ON u.id = pu.user_id
                 ORDER BY (u.id IS NOT NULL), COALESCE(p.nombre_proyecto, p.id_proyecto)
                """
            )
            obras = [
                {"id_proyecto": r[0], "obra": r[1], "asa_job_id": r[2], "origen": r[3],
                 "usc_id": r[4], "usc_email": r[5],
                 "usc": (r[6] or "").strip() if r[4] else None,
                 "tareas": r[7], "frentes": r[8]}
                for r in cur.fetchall()
            ]
    return {"obras": obras}


class AsignarBody(BaseModel):
    user_id: Optional[int] = None          # None = quitar la asignación


@router.post("/programacion/obras/{id_proyecto}/usc")
def asignar_usc(id_proyecto: str, body: AsignarBody, user=Depends(get_current_user)):
    """Asigna (o quita) el USC de una obra. Una obra tiene UN USC: por eso se borra la
    asignación anterior antes de poner la nueva, en vez de acumular filas."""
    _exigir_admin(user)
    email = user.get("email", "?")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM proyectos WHERE id_proyecto = %s", (id_proyecto,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Obra no encontrada.")
            cur.execute("DELETE FROM proyecto_usuarios WHERE id_proyecto = %s AND rol = 'usc'",
                        (id_proyecto,))
            if body.user_id is None:
                audit(email, "usc_quitar", id_proyecto)
                return {"ok": True, "usc_id": None}
            # `role`, no `rol`: ver la nota en listar_usc. Con `rol` esto era un 500 seguro
            # al asignar cualquier USC.
            cur.execute("SELECT role FROM users WHERE id = %s", (body.user_id,))
            fila = cur.fetchone()
            if not fila:
                raise HTTPException(status_code=404, detail="Usuario no encontrado.")
            cur.execute(
                """INSERT INTO proyecto_usuarios (id_proyecto, user_id, rol)
                   VALUES (%s, %s, 'usc')
                   ON CONFLICT (id_proyecto, user_id) DO UPDATE SET rol = 'usc'""",
                (id_proyecto, body.user_id),
            )
            audit(email, "usc_asignar", f"{id_proyecto} -> user {body.user_id}")
    return {"ok": True, "usc_id": body.user_id}


# ---------------------------------------------------------------------------
# CONSUMO: C&D vs BARRAS EN PUNTA (20-nov)
# ---------------------------------------------------------------------------
# Cuánto consume cada obra en cortado y doblado (C&D) y cuánto en barras en punta (barra
# recta en largo comercial). aSa lleva las barras de una obra en otra obra gemela, «X -
# BARRAS» (job «2012005B» junto a «2012005»), así que acá se juntan las dos en una fila.
#
# LA CLASE LA DICE EL PRODUCTO (ver asa_sync.clase_producto), no el nombre de la obra: así
# cuentan las barras pedidas en una obra sin gemela y el C&D que va dentro de una obra de
# barras. El nombre sólo sirve para emparejar.
#
# A diferencia del resto de aSa Data, acá las obras «- BARRAS» SÍ entran: son la mitad de
# lo que se mide. Las de prueba y las excluidas siguen fuera.
_RE_BARRAS = re.compile(r"(?<![A-Z])BARRAS(?![A-Z])")
_RE_SUFIJO_BARRAS = re.compile(r"\s*[-–]\s*BARRAS\s*$")
_RE_FUERA_CONSUMO = re.compile(r"(?<![A-Z])(PRUEBA|NO USAR)(?![A-Z])")


def _pareja_de_obras(obras: dict) -> dict:
    """{asa_job_id: id de la obra con que se junta}. Una obra «- BARRAS» se junta con su
    gemela: primero por el número sin la «B» final, después por el nombre sin «- BARRAS».
    Sin gemela queda sola (cliente que sólo compra barras)."""
    por_nombre = {}
    for j, o in obras.items():
        if not o["barras"]:
            por_nombre.setdefault(o["nombre"].strip().upper(), j)
    pareja = {}
    for j, o in obras.items():
        if not o["barras"]:
            pareja[j] = j
            continue
        sin_b = j[:-1] if j.upper().endswith("B") else None
        if sin_b and sin_b in obras and not obras[sin_b]["barras"]:
            pareja[j] = sin_b
            continue
        base = _RE_SUFIJO_BARRAS.sub("", o["nombre"].strip().upper()).strip()
        pareja[j] = por_nombre.get(base, j)
    return pareja


@router.get("/programacion/asa/consumo")
def asa_consumo(anio: Optional[int] = None, meses: str = "", segmentos: str = "",
                tipos: str = "", user=Depends(get_current_user)):
    """Consumo por obra emparejada: kilos de C&D, de barras en punta y otros, con el
    desglose por diámetro y las barras por largo comercial. Va todo en una respuesta (unas
    cientos de obras): el clic en una obra no vuelve a pedir nada.

    Período por fecha de pedido, como el resto de aSa Data. Sin los anulados. `anio=0` =
    toda la historia cargada."""
    _exigir_lectura(user)
    todos, anio = _anio_o_todos(anio)
    lista_meses = _lista_meses(meses)
    segs, tips = _csv(segmentos), _csv(tipos)
    cond, args = _condiciones_del_consumo(todos, anio, lista_meses)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT asa_job_id, COALESCE(nombre, ''), COALESCE(cliente, ''),
                                  COALESCE(excluida, false)
                             FROM asa_obras""")
            obras = _obras_del_consumo(cur.fetchall())
            cur.execute("SELECT asa_job_id, tipo, segmento FROM asa_obra_atributos")
            atr = {j: (t, s) for j, t, s in cur.fetchall()}
            cur.execute(
                """SELECT p.asa_job_id, c.diametro_mm, c.clase, c.largo_m,
                          SUM(c.kg), SUM(c.piezas)
                     FROM asa_consumo c
                     JOIN asa_pedidos p ON p.control_code = c.control_code
                    WHERE """ + " AND ".join(cond) + """
                    GROUP BY 1, 2, 3, 4""", args)
            filas = cur.fetchall()
            # Qué años tienen el desglose cargado: el de un año sin cargar se ve en cero y
            # hay que poder decir por qué.
            cur.execute("""SELECT DISTINCT p.anio FROM asa_consumo c
                             JOIN asa_pedidos p ON p.control_code = c.control_code
                            WHERE p.anio IS NOT NULL ORDER BY 1""")
            cargados = [r[0] for r in cur.fetchall()]
            cur.execute("""SELECT MAX(fin) FROM asa_sync
                            WHERE ok AND endpoint LIKE 'consumo/%%' AND fin IS NOT NULL""")
            ultima = cur.fetchone()[0]

    pareja = _pareja_de_obras(obras)
    grupos = _agrupar_consumo(filas, obras, atr, pareja)
    salida = _salida_del_consumo(grupos, segs, tips)
    return {"anio": anio, "meses": lista_meses, "obras": salida, "anios_cargados": cargados,
            "ultima": _iso_o_nada(ultima)}


def _condiciones_del_consumo(todos, anio, lista_meses):
    """El WHERE del consumo (sin anulados; año y meses si se eligieron) y sus parámetros."""
    cond, args = ["p.estado IS DISTINCT FROM %s"], [ESTADO_NUNCA]
    if not todos:
        cond.append("p.anio = %s")
        args.append(anio)
    if lista_meses:
        cond.append("EXTRACT(MONTH FROM p.order_date)::int = ANY(%s)")
        args.append(lista_meses)
    return cond, args


def _obras_del_consumo(filas):
    """(job, nombre, cliente, excluida) → {job: {nombre, cliente, barras}}, sin las
    excluidas ni las de prueba / «NO USAR»."""
    obras = {}
    for j, nom, cli, excl in filas:
        up = nom.upper()
        if excl or _RE_FUERA_CONSUMO.search(up):
            continue
        obras[j] = {"nombre": nom, "cliente": cli, "barras": bool(_RE_BARRAS.search(up))}
    return obras


def _agrupar_consumo(filas, obras, atr, pareja):
    """Junta las filas de consumo (job, Ø, clase, largo, kg, piezas) por obra emparejada."""
    grupos = {}
    for job, diam, clase, largo, kg, pzs in filas:
        if job not in obras:
            continue
        k = pareja.get(job, job)
        g = grupos.get(k)
        if g is None:
            g = grupos[k] = _grupo_de_consumo(k, job, obras, atr)
        if job not in g["jobs"]:
            g["jobs"].append(job)
        _sumar_al_grupo(g, diam, clase, largo, kg, pzs)
    return grupos


def _grupo_de_consumo(k, job, obras, atr):
    """El grupo vacío de la obra `k` (la madre de la pareja; si no está, la del job)."""
    madre = obras.get(k, obras[job])
    t, s = atr.get(k) or atr.get(job) or (None, None)
    return {"key": k, "nombre": _RE_SUFIJO_BARRAS.sub("", madre["nombre"].strip()).strip() or madre["nombre"],
            "cliente": madre["cliente"], "tipo": t, "segmento": s,
            "jobs": [], "cyd": 0.0, "barra": 0.0, "otro": 0.0,
            "barra_pzs": 0, "diam": {}, "largos": {}}


def _sumar_al_grupo(g, diam, clase, largo, kg, pzs):
    """Suma una fila de consumo al grupo: kilos por clase y por Ø; piezas y largos
    comerciales sólo para las barras en punta."""
    kg, pzs = float(kg or 0), int(pzs or 0)
    g[clase] += kg
    d = g["diam"].setdefault(int(diam or 0), {"d": int(diam or 0), "cyd": 0.0, "barra": 0.0, "otro": 0.0, "pzs": 0})
    d[clase] += kg
    if clase == "barra":
        g["barra_pzs"] += pzs
        d["pzs"] += pzs
        if largo:
            lm = ("%g" % float(largo))
            g["largos"][lm] = g["largos"].get(lm, 0) + pzs


def _pasa_filtro_consumo(g, segs, tips):
    """¿El grupo entra con los segmentos y tipos elegidos? (vacío = sin filtro)."""
    if segs and (g["segmento"] or SIN_FILTRO) not in segs:
        return False
    if tips and (g["tipo"] or SIN_FILTRO) not in tips:
        return False
    return True


def _salida_del_consumo(grupos, segs, tips):
    """Los grupos que pasan el filtro, redondeados, de mayor a menor consumo total."""
    salida = []
    for g in grupos.values():
        if not _pasa_filtro_consumo(g, segs, tips):
            continue
        g["pareada"] = len(g["jobs"]) > 1
        g["diam"] = sorted(({**v, "cyd": round(v["cyd"]), "barra": round(v["barra"]), "otro": round(v["otro"])}
                            for v in g["diam"].values()), key=lambda v: v["d"])
        for c in ("cyd", "barra", "otro"):
            g[c] = round(g[c])
        salida.append(g)
    salida.sort(key=lambda g: -(g["cyd"] + g["barra"] + g["otro"]))
    return salida
