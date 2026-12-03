# -*- coding: utf-8 -*-
"""
PROGRAMA C&D › CAPACIDAD (2-dic, SPECS §18.5) — la capacidad que manda la planta, día por día.

Reunión con Planificación (2-dic): la planta manda, para cada día, las toneladas por diámetro
(8, 10, 12, 16, 18, 22-25 y 28-32). Planificación las escribe celda por celda o pega el bloque
del Excel de la planta, y valida cada día. Un día nuevo queda vacío hasta que se llena.

VALIDAR CIERRA EL DÍA (usuario, 2-dic: «es un ticket, debe bloquear edición»). Un día validado
no se edita ni se pisa al pegar. Un día FUTURO se puede «Reabrir» a propósito (queda quién y
cuándo); uno de HOY O ANTERIOR ya es historia del programa: sólo administración lo reabre.

La pantalla trabaja en TONELADAS (como la planta, un decimal); la base guarda kg.
"""
from datetime import date, timedelta

from . import programa_cyd as P

# Una tonelada fuera de esto es un error de tipeo (la planta hace ~110 t al día en total).
MAX_T_GRUPO = 200.0


def _t(kg):
    return None if kg is None else round(kg / 1000.0, 1)


def toneladas(v):
    """Una celda: vacío → None; «17,5» o 17.5 → 17500 kg."""
    if v is None or str(v).strip() in ("", "-", "—"):
        return None
    try:
        t = float(str(v).strip().replace(",", "."))
    except ValueError:
        raise P.ErrorPrograma("«%s» no es un número." % v)
    if t < 0 or t > MAX_T_GRUPO:
        raise P.ErrorPrograma("%s t está fuera de rango (0 a %d)." % (v, MAX_T_GRUPO))
    return round(t * 1000)


def _fecha(v) -> date:
    try:
        return date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        raise P.ErrorPrograma("Fecha inválida.")


def _grupo(g: str) -> str:
    if g not in P.CAP_GRUPOS:
        raise P.ErrorPrograma("Diámetro desconocido.")
    return g


# ---------------------------------------------------------------------------
# El bloqueo
# ---------------------------------------------------------------------------
ROLES_REABREN_HISTORIA = ("admin",)


def bloqueo(f: date, validada: bool, hoy: date):
    """None (se edita), 'validado' (se reabre) o 'historia' (hoy o antes: sólo administración)."""
    if not validada:
        return None
    return "historia" if f <= hoy else "validado"


def _exigir_editable(f: date, c, hoy: date) -> None:
    b = bloqueo(f, bool((c or {}).get("validada_por")), hoy)
    if b == "historia":
        raise P.ErrorPrograma("El %s está validado y ya es historia: no se edita." % f.strftime("%d-%m"))
    if b == "validado":
        raise P.ErrorPrograma("El %s está validado: reábrelo para editarlo." % f.strftime("%d-%m"))


# ---------------------------------------------------------------------------
# La tabla
# ---------------------------------------------------------------------------
def fila(d: date, c, fer, hoy: date) -> dict:
    kg = (c or {}).get("kg") or {}
    prog = P.cap_programa(kg)
    validada = bool((c or {}).get("validada_por"))
    return {"fecha": d.isoformat(), "t": {g: _t(kg.get(g)) for g in P.CAP_GRUPOS},
            "fino": _t(P.fino(prog)), "grueso": _t(prog["g"]), "total": _t(P.fino(prog) + prog["g"]),
            "completa": P.completa(kg), "vacia": not any(v is not None for v in kg.values()),
            "validada_por": (c or {}).get("validada_por"),
            "validada_el": c["validada_el"].isoformat() if c and c.get("validada_el") else None,
            "bloqueo": bloqueo(d, validada, hoy), "feriado": d in fer, "domingo": d.weekday() == 6}


def validada_hasta(cur, hoy: date):
    """El último día de la racha validada que parte hoy (None si hoy no está validado)."""
    cur.execute("""SELECT fecha FROM cyd_capacidad WHERE fecha >= %s AND validada_por IS NOT NULL
                    ORDER BY fecha LIMIT 400""", (hoy,))
    ultimo, esperado = None, hoy
    for (f,) in cur.fetchall():
        if f != esperado:
            break
        ultimo, esperado = f, f + timedelta(days=1)
    return ultimo.isoformat() if ultimo else None


def tabla(cur, desde: str = None, semanas=None, solo_pendientes: bool = False, hoy: date = None,
          mes: str = None) -> dict:
    hoy = hoy or date.today()
    d, h = P.rango(desde, semanas, hoy, mes)
    fer = P.feriados(cur)
    caps = P.leer_capacidad(cur, d, h)
    dias, x = [], d
    while x <= h:
        dias.append(fila(x, caps.get(x), fer, hoy))
        x += timedelta(days=1)
    sin_validar = [f for f in dias if not f["validada_por"]]
    total = sum(f["total"] or 0 for f in dias)
    if solo_pendientes:
        dias = sin_validar
    return {"desde": d.isoformat(), "hasta": h.isoformat(), "hoy": hoy.isoformat(), "grupos": list(P.CAP_GRUPOS), "dias": dias,
            "kpis": {"validada_hasta": validada_hasta(cur, hoy), "sin_validar": len(sin_validar),
                     "total_t": round(total, 1)}}


# ---------------------------------------------------------------------------
# Escribir: una celda, un bloque pegado
# ---------------------------------------------------------------------------
def _escribir(cur, f: date, valores: dict, email: str) -> None:
    cols = [P.CAP_COLUMNA[g] for g in valores]
    cur.execute("""INSERT INTO cyd_capacidad (fecha, %s, editado_por, editado_el) VALUES (%%s, %s, %%s, now())
                   ON CONFLICT (fecha) DO UPDATE SET %s, editado_por = EXCLUDED.editado_por, editado_el = now()"""
                % (", ".join(cols), ", ".join(["%s"] * len(cols)), ", ".join("%s = EXCLUDED.%s" % (c, c) for c in cols)),
                [f] + list(valores.values()) + [email])


def guardar_celda(cur, fecha: str, grupo: str, valor, email: str, hoy: date = None) -> dict:
    hoy = hoy or date.today()
    f = _fecha(fecha)
    _exigir_editable(f, P.leer_capacidad(cur, f, f).get(f), hoy)
    _escribir(cur, f, {_grupo(grupo): toneladas(valor)}, email)
    return fila(f, P.leer_capacidad(cur, f, f).get(f), P.feriados(cur), hoy)


def _leer_lote(dias: list) -> list:
    if not dias:
        raise P.ErrorPrograma("No hay días para cargar.")
    if len(dias) > P.MAX_DIAS:
        raise P.ErrorPrograma("Son demasiados días de una vez (máximo %d)." % P.MAX_DIAS)
    return [(_fecha(x.get("fecha")), {_grupo(g): toneladas(v) for g, v in (x.get("t") or {}).items()}) for x in dias]


def estado_pegado(nuevo: dict, c) -> str:
    """Qué le pasa a un día al pegar: 'bloqueado' (validado: no se toca), 'nuevo' (estaba vacío),
    'igual' o 'reemplaza'."""
    if (c or {}).get("validada_por"):
        return "bloqueado"
    antes = (c or {}).get("kg") or {}
    if not any(v is not None for v in antes.values()):
        return "nuevo"
    return "igual" if all(antes.get(g) == v for g, v in nuevo.items()) else "reemplaza"


def previa_lote(cur, dias: list) -> dict:
    """Lo que haría el pegado, día por día, sin escribir nada."""
    leidos = _leer_lote(dias)
    fs = [f for f, _ in leidos]
    caps = P.leer_capacidad(cur, min(fs), max(fs))
    return {"dias": [{"fecha": f.isoformat(), "t": {g: _t(v) for g, v in valores.items()},
                      "estado": estado_pegado(valores, caps.get(f))} for f, valores in leidos]}


def guardar_lote(cur, dias: list, email: str) -> dict:
    """El bloque pegado del Excel de la planta: [{fecha, t: {grupo: toneladas}}]. Escribe sólo
    los días nuevos o distintos; los validados no se tocan."""
    leidos = _leer_lote(dias)
    fs = [f for f, _ in leidos]
    caps = P.leer_capacidad(cur, min(fs), max(fs))
    n, bloqueados = 0, []
    for f, valores in leidos:
        estado = estado_pegado(valores, caps.get(f))
        if estado == "bloqueado":
            bloqueados.append(f.isoformat())
        elif estado != "igual":
            _escribir(cur, f, valores, email)
            n += 1
    return {"n": n, "bloqueados": bloqueados}


# ---------------------------------------------------------------------------
# Validar (cierra el día) y reabrir
# ---------------------------------------------------------------------------
def validar(cur, fechas: list, email: str) -> dict:
    """Cierra los días. Sólo se valida un día con los 7 grupos."""
    fs = sorted({_fecha(f) for f in (fechas or [])})
    if not fs:
        raise P.ErrorPrograma("No hay días elegidos.")
    caps = P.leer_capacidad(cur, fs[0], fs[-1])
    listos = [f for f in fs if P.completa((caps.get(f) or {}).get("kg"))]
    if listos:
        cur.execute("""UPDATE cyd_capacidad SET validada_por = %s, validada_el = now()
                        WHERE fecha = ANY(%s) AND validada_por IS NULL""", (email, listos))
    return {"n": len(listos), "incompletos": [f.isoformat() for f in fs if f not in listos]}


def reabrir(cur, fecha: str, user: dict, hoy: date = None) -> dict:
    """Abre un día validado para editarlo. Hoy o antes: sólo administración."""
    hoy = hoy or date.today()
    f = _fecha(fecha)
    if f <= hoy and user.get("role") not in ROLES_REABREN_HISTORIA:
        raise P.ErrorPrograma("El %s ya es historia: sólo administración puede reabrirlo." % f.strftime("%d-%m"))
    cur.execute("UPDATE cyd_capacidad SET validada_por = NULL, validada_el = NULL WHERE fecha = %s", (f,))
    return {"n": cur.rowcount}
