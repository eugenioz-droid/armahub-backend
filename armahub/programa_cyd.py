# -*- coding: utf-8 -*-
"""
PROGRAMA C&D (2-dic, SPECS §18) — la capacidad de la planta de cortado y doblado contra lo que
aSa tiene confirmado, día por día y por diámetro.

Reemplaza la planilla «Pedidos programados ASA Studio» de Planificación: pegar el reporte de
aSa, copiar los kilos a la hoja de capacidad y rehacerlo cada vez que alguien cambia un pedido.
Lo programado YA está en ArmaHub: `asa_pedidos` (la fecha de fabricación de getScheduling) ×
`asa_consumo` (los kilos de C&D por diámetro), refrescados por el reloj en cada turno. Medido el
2-dic: los kilos del 14, 15 y 16-dic calzan al kilo con la planilla.

GRUPOS: 8, 10, 12 y 16 mm por separado (el fino) y el grueso —18 mm y más— en uno, como la
planilla. La CAPACIDAD la manda la planta día por día en 7 grupos (el grueso en 18, 22-25 y
28-32); Planificación la escribe o la pega y la valida (programa_cyd_capacidad.py). Acá se suma
el grueso para compararlo con lo programado. PROGRAMADO = estado «Confirmed» de aSa (el reporte que usaba la planilla); lo
«Scheduled» se muestra aparte como sin confirmar.

Sin rutas ni fastapi: están en programa_cyd_api.py. La foto y la bandeja de cambios, en
programa_cyd_cambios.py; los pedidos y la búsqueda de fecha, en programa_cyd_pedidos.py.
"""
from datetime import date, timedelta

GRUPOS = ("8", "10", "12", "16", "g")
FINO = ("8", "10", "12", "16")
# La capacidad de la planta: el grueso en tres grupos, cada uno con su columna en cyd_capacidad.
CAP_GRUPOS = ("8", "10", "12", "16", "18", "22-25", "28-32")
CAP_COLUMNA = {"8": "c8", "10": "c10", "12": "c12", "16": "c16", "18": "c18", "22-25": "c22", "28-32": "c28"}
CAP_GRUESO = ("18", "22-25", "28-32")

ESTADO_PROGRAMADO = "Confirmed"
ESTADO_POR_CONFIRMAR = "Scheduled"
ESTADO_ANULADO = "Cancelled"

# Quién entra, además de administración. Es la misma lista que registry.js (`areas`).
ROLES_SIEMPRE = ("admin", "admin_calidad")
AREAS = ("Planificación",)

# Lo más largo que se pide de una vez: medio año de programa.
MAX_DIAS = 186


class ErrorPrograma(Exception):
    """Algo que el usuario puede corregir (→ 400)."""


# ---------------------------------------------------------------------------
# Quién entra
# ---------------------------------------------------------------------------
def puede(cur, user: dict) -> bool:
    if user.get("role") in ROLES_SIEMPRE:
        return True
    cur.execute("""SELECT 1 FROM area_usuarios au
                     JOIN areas a ON a.id = au.area_id
                     JOIN users u ON u.id = au.user_id
                    WHERE a.nombre = ANY(%s) AND COALESCE(a.activo, TRUE) AND u.email = %s
                    LIMIT 1""", (list(AREAS), user.get("email", "")))
    return cur.fetchone() is not None


# ---------------------------------------------------------------------------
# Reglas puras (se prueban sin base)
# ---------------------------------------------------------------------------
def vacio() -> dict:
    return {g: 0.0 for g in GRUPOS}


def grupo_de(diam) -> str:
    """El grupo de un diámetro: '8'…'16', 'g' (18 mm y más) o '' si no es de la planilla."""
    d = int(diam or 0)
    if d >= 18:
        return "g"
    return str(d) if str(d) in FINO else ""


def vacio7() -> dict:
    return {g: 0.0 for g in CAP_GRUPOS}


def grupo_cap_de(diam) -> str:
    """El grupo de la planta: '8'…'16', '18', '22-25', '28-32' (el 36 también) o ''."""
    d = int(diam or 0)
    if d >= 28:
        return "28-32"
    if d >= 22:
        return "22-25"
    if d >= 18:
        return "18"
    return str(d) if str(d) in FINO else ""


def fino(kg: dict) -> float:
    return sum(float(kg.get(g) or 0) for g in FINO)


def es_habil(d: date, feriados) -> bool:
    return d.weekday() < 5 and d not in feriados


def habiles_entre(a: date, b: date, feriados) -> int:
    """Días hábiles después de `a` hasta `b` inclusive (0 si `b` no es posterior)."""
    if not a or not b or b <= a:
        return 0
    n, d = 0, a
    while d < b:
        d += timedelta(days=1)
        if es_habil(d, feriados):
            n += 1
    return n


def cap_programa(cap7: dict) -> dict:
    """La capacidad de la planta (7 grupos, kg) en los grupos del programa: el grueso sumado."""
    out = {g: float(cap7.get(g) or 0) for g in FINO}
    out["g"] = sum(float(cap7.get(g) or 0) for g in CAP_GRUESO)
    return out


def completa(cap7) -> bool:
    """¿Están los 7 grupos escritos? (un 0 cuenta; vacío no)."""
    return bool(cap7) and all(cap7.get(g) is not None for g in CAP_GRUPOS)


def porcentaje(prog: float, cap: float):
    """La ocupación en %. Sin capacidad: None si no hay nada, 999 si hay algo (sobrepasado)."""
    if cap > 0:
        return round(prog * 100.0 / cap)
    return 999 if prog > 0 else None


def nivel(pcts, umbral_pct: float) -> str:
    """'lleno' si un bloque pasa el 100 %, 'alto' si pasa el umbral, 'ok' si no."""
    vals = [p for p in pcts if p is not None]
    tope = max(vals) if vals else 0
    if tope > 100:
        return "lleno"
    return "alto" if tope >= umbral_pct else "ok"


def fila_dia(d: date, cap: dict, prog: dict, pend: dict, umbral_pct: float) -> dict:
    """`cap` y `prog` en los 7 grupos de la planta; el resumen (libre, %, nivel) por fino y
    grueso, que es como programa Planificación."""
    cap7, prog7 = cap, prog
    cap, prog, pend = cap_programa(cap7), cap_programa(prog7), cap_programa(pend)
    libre = {g: cap[g] - prog[g] for g in GRUPOS}
    pct_f = porcentaje(fino(prog), fino(cap))
    pct_g = porcentaje(prog["g"], cap["g"])
    return {"fecha": d.isoformat(), "cap": cap, "prog": prog, "libre": libre, "cap7": cap7, "prog7": prog7,
            "libre_fino": fino(libre), "libre_grueso": libre["g"],
            "sin_confirmar": pend, "pct_fino": pct_f, "pct_grueso": pct_g,
            "nivel": nivel([pct_f, pct_g], umbral_pct)}


def armar_dias(desde: date, hasta: date, base: dict) -> list:
    """Un día por fila, de `desde` a `hasta`. `base` trae lo leído de la base: feriados,
    capacidad {fecha: {kg, validada}}, config, programado y sin_confirmar {fecha: kg}."""
    dias, d = [], desde
    while d <= hasta:
        c = base["capacidad"].get(d)
        cap7 = c["kg"] if c else {}
        prog = base["programado"].get(d) or vacio7()
        pend = base["sin_confirmar"].get(d) or vacio7()
        # Un día a medio llenar no tiene capacidad: no se programa sobre un número incompleto.
        cap = {g: float(cap7[g]) for g in CAP_GRUPOS} if completa(cap7) else vacio7()
        fila = fila_dia(d, cap, prog, pend, base["config"]["umbral_pct"])
        fila.update(feriado=d in base["feriados"], domingo=d.weekday() == 6, cargada=completa(cap7),
                    validada=bool(c and c["validada_por"]))
        dias.append(fila)
        d += timedelta(days=1)
    return dias


def cabe(dia: dict, pedido: dict) -> bool:
    """¿El pedido entra completo ese día? Cada grupo pedido tiene que caber en lo libre."""
    if not dia["cargada"]:
        return False
    pedidos = [g for g in GRUPOS if float(pedido.get(g) or 0) > 0]
    return bool(pedidos) and all(dia["libre"][g] >= float(pedido[g]) for g in pedidos)


def resumen(dias: list, hoy: date, feriados, n_habiles: int = 10) -> dict:
    """Los indicadores: ocupación y días llenos en los próximos `n_habiles` hábiles, y el
    primer día con espacio (bajo el umbral en fino y grueso)."""
    prox = [x for x in dias if x["fecha"] > hoy.isoformat() and es_habil(date.fromisoformat(x["fecha"]), feriados)]
    prox = prox[:n_habiles]
    con_cap = [x for x in prox if x["cargada"]]
    cap = sum(fino(x["cap"]) + x["cap"]["g"] for x in prox)
    prog = sum(fino(x["prog"]) + x["prog"]["g"] for x in prox)
    libre = next((x["fecha"] for x in con_cap if x["nivel"] == "ok"), None)
    return {"ocupacion_pct": porcentaje(prog, cap), "dias_llenos": sum(1 for x in prox if x["nivel"] == "lleno"),
            "primer_dia_libre": libre, "n_habiles": len(prox), "sin_capacidad": len(prox) - len(con_cap)}


def kg_de_filas(filas) -> dict:
    """[(fecha, diámetro, kg)] → {fecha: {grupo de la planta: kg}}."""
    out = {}
    for f, diam, kg in filas:
        g = grupo_cap_de(diam)
        if g:
            dia = out.setdefault(f, vacio7())
            dia[g] += float(kg or 0)
    return out


# La vista «Hoy» (usuario, 3-dic): 6 semanas completas de lunes a domingo — dos hacia atrás, la
# en curso y tres hacia adelante. No se corta a fin de mes, que es cuando más se programa adelante.
SEMANAS_ATRAS, SEMANAS_ADELANTE = 2, 3


def mes_de(mes: str):
    """«2026-12» → (1-dic, 31-dic)."""
    try:
        primero = date.fromisoformat(str(mes)[:7] + "-01")
    except ValueError:
        raise ErrorPrograma("Mes inválido.")
    return primero, (primero.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def rango(desde: str, semanas, hoy: date, mes: str = None):
    """El periodo pedido (desde, hasta): un mes entero, `semanas` desde una fecha, o —sin nada—
    las 6 semanas completas alrededor de hoy. Acotado a MAX_DIAS."""
    if mes:
        return mes_de(mes)
    if not desde:
        lunes = hoy - timedelta(days=hoy.weekday())
        return lunes - timedelta(weeks=SEMANAS_ATRAS), lunes + timedelta(weeks=SEMANAS_ADELANTE + 1, days=-1)
    try:
        d = date.fromisoformat(desde)
    except ValueError:
        raise ErrorPrograma("Fecha inválida.")
    n = int(semanas or 4)
    if n < 1 or n * 7 > MAX_DIAS:
        raise ErrorPrograma("El periodo va de 1 a %d semanas." % (MAX_DIAS // 7))
    return d, d + timedelta(days=n * 7 - 1)


# ---------------------------------------------------------------------------
# Lo leído de la base
# ---------------------------------------------------------------------------
def feriados(cur) -> frozenset:
    """Los feriados cargados en ArmaHub (la misma tabla que usan los plazos de Auditorías)."""
    cur.execute("SELECT fecha FROM feriados")
    return frozenset(r[0] for r in cur.fetchall())


def leer_config(cur) -> dict:
    cur.execute("SELECT clave, valor FROM cyd_config")
    crudo = dict(cur.fetchall())

    def numero(clave, por_defecto):
        try:
            return float(crudo.get(clave) or por_defecto)
        except ValueError:
            return por_defecto
    return {"umbral_pct": numero("umbral_pct", 85.0)}


def leer_capacidad(cur, desde: date, hasta: date) -> dict:
    """{fecha: {"kg": {grupo: kg o None}, "validada_por", "validada_el", "editado_por"}}."""
    cur.execute("""SELECT fecha, %s, validada_por, validada_el, editado_por FROM cyd_capacidad
                    WHERE fecha BETWEEN %%s AND %%s""" % ", ".join(CAP_COLUMNA[g] for g in CAP_GRUPOS),
                (desde, hasta))
    out = {}
    for r in cur.fetchall():
        kg = {g: (float(v) if v is not None else None) for g, v in zip(CAP_GRUPOS, r[1:8])}
        out[r[0]] = {"kg": kg, "validada_por": r[8], "validada_el": r[9], "editado_por": r[10]}
    return out


def leer_programado(cur, desde: date, hasta: date, estado: str) -> dict:
    cur.execute("""SELECT p.proj_fab_date, c.diametro_mm, SUM(c.kg)
                     FROM asa_pedidos p JOIN asa_consumo c ON c.control_code = p.control_code
                    WHERE c.clase = 'cyd' AND p.sched_estado = %s
                      AND p.proj_fab_date BETWEEN %s AND %s
                      AND COALESCE(p.estado, '') <> %s
                    GROUP BY 1, 2""", (estado, desde, hasta, ESTADO_ANULADO))
    return kg_de_filas(cur.fetchall())


def ultima_carga(cur):
    cur.execute("SELECT MAX(fin) FROM asa_sync WHERE ok")
    r = cur.fetchone()
    return r[0].isoformat() if r and r[0] else None


def cambios_por_dia(cur, desde: date, hasta: date) -> dict:
    """Cambios por revisar que tocan cada día (antes o después del cambio)."""
    cur.execute("""SELECT f, COUNT(*) FROM (
                     SELECT fecha_antes AS f FROM cyd_cambios WHERE estado = 'pendiente'
                     UNION ALL
                     SELECT fecha_despues FROM cyd_cambios WHERE estado = 'pendiente'
                       AND fecha_despues IS DISTINCT FROM fecha_antes) x
                    WHERE f BETWEEN %s AND %s GROUP BY f""", (desde, hasta))
    return {r[0].isoformat(): r[1] for r in cur.fetchall()}


def base_de(cur, desde: date, hasta: date) -> dict:
    return {"feriados": feriados(cur), "capacidad": leer_capacidad(cur, desde, hasta), "config": leer_config(cur),
            "programado": leer_programado(cur, desde, hasta, ESTADO_PROGRAMADO),
            "sin_confirmar": leer_programado(cur, desde, hasta, ESTADO_POR_CONFIRMAR)}


def dias_de(cur, desde: date, hasta: date) -> list:
    return armar_dias(desde, hasta, base_de(cur, desde, hasta))


def programa(cur, desde: str = None, semanas=None, hoy: date = None, mes: str = None) -> dict:
    hoy = hoy or date.today()
    d, h = rango(desde, semanas, hoy, mes)
    # Los indicadores miran los próximos 10 hábiles aunque la tabla muestre menos.
    base = base_de(cur, min(d, hoy), max(h, hoy + timedelta(days=21)))
    todos = armar_dias(min(d, hoy), max(h, hoy + timedelta(days=21)), base)
    cambios = cambios_por_dia(cur, d, h)
    dias = [x for x in todos if d.isoformat() <= x["fecha"] <= h.isoformat()]
    for x in dias:
        x["cambios"] = cambios.get(x["fecha"], 0)
    cur.execute("SELECT COUNT(*) FROM cyd_cambios WHERE estado = 'pendiente'")
    kpis = resumen(todos, hoy, base["feriados"])
    kpis["cambios_pendientes"] = cur.fetchone()[0]
    return {"desde": d.isoformat(), "hasta": h.isoformat(), "hoy": hoy.isoformat(), "dias": dias, "kpis": kpis,
            "config": base["config"], "actualizado": ultima_carga(cur)}


# ---------------------------------------------------------------------------
# El detalle de un día: los códigos que lo llenan
# ---------------------------------------------------------------------------
def _ccs_del_dia(filas) -> list:
    por = {}
    for cc, obra, descr, cub, estado, sched, diam, kg in filas:
        g = grupo_cap_de(diam)
        if not g:
            continue
        c = por.setdefault(cc, {"cc": cc, "obra": obra or "", "descr": descr or "", "cubicador": cub or "",
                                "estado": estado or "", "sched": sched, "kg": vacio7()})
        c["kg"][g] += float(kg or 0)
    out = list(por.values())
    for c in out:
        c["total"] = round(sum(c["kg"].values()))
    return sorted(out, key=lambda c: (c["obra"], c["cc"]))


def dia(cur, fecha: str) -> dict:
    try:
        f = date.fromisoformat(fecha)
    except ValueError:
        raise ErrorPrograma("Fecha inválida.")
    cur.execute("""SELECT p.control_code, p.job_name, p.descr, p.detail_person, p.estado, p.sched_estado,
                          c.diametro_mm, SUM(c.kg)
                     FROM asa_pedidos p JOIN asa_consumo c ON c.control_code = p.control_code
                    WHERE c.clase = 'cyd' AND p.proj_fab_date = %s AND p.sched_estado IN (%s, %s)
                      AND COALESCE(p.estado, '') <> %s
                    GROUP BY 1, 2, 3, 4, 5, 6, 7""",
                (f, ESTADO_PROGRAMADO, ESTADO_POR_CONFIRMAR, ESTADO_ANULADO))
    ccs = _ccs_del_dia(cur.fetchall())
    fila = dias_de(cur, f, f)[0]
    return {"dia": fila, "programados": [c for c in ccs if c["sched"] == ESTADO_PROGRAMADO],
            "sin_confirmar": [c for c in ccs if c["sched"] == ESTADO_POR_CONFIRMAR]}


# ---------------------------------------------------------------------------
# Validación de kilos (los pedidos)
# ---------------------------------------------------------------------------
def _kg_valido(v) -> float:
    try:
        n = float(v or 0)
    except (TypeError, ValueError):
        raise ErrorPrograma("Los kilos tienen que ser números.")
    if n < 0 or n > 1_000_000:
        raise ErrorPrograma("Kilos fuera de rango.")
    return round(n)
