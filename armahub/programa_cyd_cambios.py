# -*- coding: utf-8 -*-
"""
PROGRAMA C&D › CAMBIOS (2-dic, SPECS §18.3) — lo que se movió en un código ya programado.

El problema de Planificación: cuando alguien cambia un pedido ya programado, la planilla había
que rehacerla entera y nadie avisaba qué cambió. Acá, en cada carga de aSa se toma una FOTO de
los códigos confirmados de hoy en adelante (fecha y kilos por grupo) y se compara con la
anterior. Lo distinto queda en la bandeja hasta que Planificación lo acepta o lo marca para
revisar: el programa se arma solo, pero nada cambia sin que lo vea.

aSa no informa quién editó (medido para CC Confirmados, SPECS §14): se muestra el cubicador.
La primera corrida sólo toma la foto (no hay con qué comparar).
"""
import json
from datetime import date, timedelta

from . import programa_cyd as P
from .db import get_conn

# Diferencia de kilos que cuenta como cambio (aSa redondea distinto entre consultas).
TOLERANCIA_KG = 1.0
# La foto parte ayer: un código de ayer que se reprograma también es un cambio.
DIAS_ATRAS = 1
ESTADOS = ("pendiente", "aceptado", "revisar")
TIPOS = ("nuevo", "fecha", "kilos", "fecha_kilos", "fuera")


# ---------------------------------------------------------------------------
# Reglas puras
# ---------------------------------------------------------------------------
def _kilos_distintos(a: dict, b: dict) -> bool:
    return any(abs(float(a.get(g) or 0) - float(b.get(g) or 0)) > TOLERANCIA_KG for g in P.GRUPOS)


def tipo_de_cambio(antes: dict, ahora: dict):
    """None si el código está igual; si no, 'fecha', 'kilos' o 'fecha_kilos'."""
    fecha = antes["fecha"] != ahora["fecha"]
    kilos = _kilos_distintos(antes["kg"], ahora["kg"])
    if fecha and kilos:
        return "fecha_kilos"
    if fecha:
        return "fecha"
    return "kilos" if kilos else None


def _cambio(cc, tipo, antes, ahora) -> dict:
    meta = ahora or antes
    return {"cc": cc, "tipo": tipo, "obra": meta.get("obra"), "descr": meta.get("descr"),
            "cubicador": meta.get("cubicador"),
            "fecha_antes": antes["fecha"] if antes else None, "fecha_despues": ahora["fecha"] if ahora else None,
            "kg_antes": antes["kg"] if antes else None, "kg_despues": ahora["kg"] if ahora else None}


def comparar(antes: dict, ahora: dict, desde: date) -> list:
    """Las dos fotos {cc: {fecha, kg, obra, descr, cubicador}} → la lista de cambios.

    Nuevo: entra un código con fecha desde `desde`. Fuera: sale de lo confirmado un código que
    estaba programado desde `desde` (se desprogramó o se anuló)."""
    out = []
    for cc, a in antes.items():
        b = ahora.get(cc)
        if b is None:
            if a["fecha"] and a["fecha"] >= desde:
                out.append(_cambio(cc, "fuera", a, None))
            continue
        tipo = tipo_de_cambio(a, b)
        if tipo:
            out.append(_cambio(cc, tipo, a, b))
    for cc, b in ahora.items():
        if cc not in antes and b["fecha"] and b["fecha"] >= desde:
            out.append(_cambio(cc, "nuevo", None, b))
    return out


def foto_de_filas(filas) -> dict:
    """[(cc, fecha, obra, descr, cubicador, diámetro, kg)] → {cc: {...}}. Un código sin kilos de
    C&D (sólo barras o mallas) no es de la planta y no entra."""
    foto = {}
    for cc, f, obra, descr, cub, diam, kg in filas:
        c = foto.setdefault(cc, {"fecha": f, "obra": obra or "", "descr": descr or "", "cubicador": cub or "",
                                 "kg": P.vacio()})
        g = P.grupo_de(diam)
        if g:
            c["kg"][g] += float(kg or 0)
    for c in foto.values():
        c["kg"] = {g: round(v) for g, v in c["kg"].items()}
    return {cc: c for cc, c in foto.items() if P.fino(c["kg"]) + c["kg"]["g"] > 0}


# ---------------------------------------------------------------------------
# La foto y la corrida
# ---------------------------------------------------------------------------
def foto_actual(cur, desde: date, antes_ccs) -> dict:
    """Lo confirmado desde `desde`, más los códigos de la foto anterior aunque ahora tengan
    otra fecha (así un código que se movió hacia atrás es un cambio de fecha, no uno que salió)."""
    cur.execute("""SELECT p.control_code, p.proj_fab_date, p.job_name, p.descr, p.detail_person,
                          c.diametro_mm, SUM(c.kg)
                     FROM asa_pedidos p JOIN asa_consumo c ON c.control_code = p.control_code AND c.clase = 'cyd'
                    WHERE p.sched_estado = %s AND COALESCE(p.estado, '') <> %s
                      AND (p.proj_fab_date >= %s OR p.control_code = ANY(%s))
                    GROUP BY 1, 2, 3, 4, 5, 6""",
                (P.ESTADO_PROGRAMADO, P.ESTADO_ANULADO, desde, list(antes_ccs)))
    return foto_de_filas(cur.fetchall())


def foto_guardada(cur) -> dict:
    cur.execute("SELECT control_code, fecha, kg, obra, descr, cubicador FROM cyd_foto")
    return {r[0]: {"fecha": r[1], "kg": r[2] or {}, "obra": r[3], "descr": r[4], "cubicador": r[5]}
            for r in cur.fetchall()}


def _guardar_foto(cur, foto: dict, desde: date) -> None:
    cur.execute("DELETE FROM cyd_foto")
    filas = [(cc, c["fecha"], json.dumps(c["kg"]), c["obra"], c["descr"], c["cubicador"])
             for cc, c in foto.items() if c["fecha"] and c["fecha"] >= desde]
    if filas:
        cur.executemany("""INSERT INTO cyd_foto (control_code, fecha, kg, obra, descr, cubicador)
                           VALUES (%s, %s, %s::jsonb, %s, %s, %s)""", filas)


def _guardar_cambios(cur, cambios: list) -> None:
    if cambios:
        cur.executemany("""INSERT INTO cyd_cambios (control_code, tipo, obra, descr, cubicador, fecha_antes,
                                                   fecha_despues, kg_antes, kg_despues)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)""",
                        [(c["cc"], c["tipo"], c["obra"], c["descr"], c["cubicador"], c["fecha_antes"],
                          c["fecha_despues"], json.dumps(c["kg_antes"]) if c["kg_antes"] else None,
                          json.dumps(c["kg_despues"]) if c["kg_despues"] else None) for c in cambios])


def revisar(cur, hoy: date = None) -> dict:
    """Toma la foto, la compara con la anterior y deja los cambios en la bandeja."""
    desde = (hoy or date.today()) - timedelta(days=DIAS_ATRAS)
    antes = foto_guardada(cur)
    ahora = foto_actual(cur, desde, antes.keys())
    cambios = comparar(antes, ahora, desde) if antes else []
    _guardar_cambios(cur, cambios)
    _guardar_foto(cur, ahora, desde)
    return {"primera": not antes, "codigos": len(ahora), "cambios": len(cambios)}


def revisar_en_reloj() -> dict:
    """Lo llama el reloj de aSa en cada turno, después de sincronizar."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            r = revisar(cur)
        conn.commit()
    return r


# ---------------------------------------------------------------------------
# La bandeja
# ---------------------------------------------------------------------------
def _fila(r) -> dict:
    return {"id": r[0], "cc": r[1], "tipo": r[2], "obra": r[3] or "", "descr": r[4] or "", "cubicador": r[5] or "",
            "fecha_antes": r[6].isoformat() if r[6] else None, "fecha_despues": r[7].isoformat() if r[7] else None,
            "kg_antes": r[8], "kg_despues": r[9], "detectado_el": r[10].isoformat() if r[10] else None,
            "estado": r[11], "nota": r[12] or "", "revisado_por": r[13] or "",
            "revisado_el": r[14].isoformat() if r[14] else None}


def _niveles(cur, filas: list) -> dict:
    """La ocupación HOY de cada día afectado, para marcar los que quedaron sobre capacidad."""
    fechas = sorted({f for c in filas for f in (c["fecha_despues"], c["fecha_antes"]) if f})
    if not fechas:
        return {}
    dias = P.dias_de(cur, date.fromisoformat(fechas[0]), date.fromisoformat(fechas[-1]))
    return {x["fecha"]: x["nivel"] for x in dias}


def listar(cur, estado: str = "pendiente", tipo: str = "") -> dict:
    where, args = [], []
    if estado in ESTADOS:
        where.append("estado = %s")
        args.append(estado)
    if tipo in TIPOS:
        where.append("tipo = ANY(%s)")
        args.append(["fecha", "fecha_kilos"] if tipo == "fecha" else
                    (["kilos", "fecha_kilos"] if tipo == "kilos" else [tipo]))
    cur.execute("""SELECT id, control_code, tipo, obra, descr, cubicador, fecha_antes, fecha_despues, kg_antes,
                          kg_despues, detectado_el, estado, nota, revisado_por, revisado_el
                     FROM cyd_cambios %s ORDER BY detectado_el DESC, id DESC LIMIT 500"""
                % (("WHERE " + " AND ".join(where)) if where else ""), args)
    filas = [_fila(r) for r in cur.fetchall()]
    niveles = _niveles(cur, filas)
    for c in filas:
        c["nivel_dia"] = niveles.get(c["fecha_despues"] or c["fecha_antes"])
    cur.execute("SELECT estado, COUNT(*) FROM cyd_cambios GROUP BY estado")
    return {"cambios": filas, "conteo": dict(cur.fetchall())}


def marcar(cur, ids: list, estado: str, nota: str, email: str) -> int:
    if estado not in ("aceptado", "revisar"):
        raise P.ErrorPrograma("Estado desconocido.")
    ids = [int(i) for i in (ids or []) if str(i).isdigit()]
    if not ids:
        raise P.ErrorPrograma("No hay cambios elegidos.")
    if estado == "revisar" and not (nota or "").strip():
        raise P.ErrorPrograma("Escribe qué hay que revisar.")
    cur.execute("""UPDATE cyd_cambios SET estado = %s, nota = COALESCE(%s, nota), revisado_por = %s,
                          revisado_el = now()
                    WHERE id = ANY(%s)""", (estado, (nota or "").strip()[:500] or None, email, ids))
    return cur.rowcount
