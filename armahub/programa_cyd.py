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
planilla. PROGRAMADO = estado «Confirmed» de aSa (el reporte que usaba la planilla); lo
«Scheduled» se muestra aparte como sin confirmar.

Sin rutas ni fastapi: están en programa_cyd_api.py. La foto y la bandeja de cambios, en
programa_cyd_cambios.py; los pedidos y la búsqueda de fecha, en programa_cyd_pedidos.py.
"""
from datetime import date, timedelta

GRUPOS = ("8", "10", "12", "16", "g")
FINO = ("8", "10", "12", "16")
COLUMNA = {"8": "c8", "10": "c10", "12": "c12", "16": "c16", "g": "cg"}
PLANTILLAS = ("habil", "sabado", "reducido")
TIPOS_DIA = PLANTILLAS + ("cerrado", "manual")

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


def tipo_del_dia(d: date, feriados, ajustes: dict) -> str:
    """Lo que Planificación ajustó para ese día manda; si no, el calendario."""
    if d in ajustes:
        return ajustes[d]["tipo"]
    if d in feriados or d.weekday() == 6:
        return "cerrado"
    return "sabado" if d.weekday() == 5 else "habil"


def capacidad(tipo: str, plantilla: dict, ajuste, margen_pct: float) -> dict:
    """Los kilos que caben ese día, ya rebajado el margen de seguridad."""
    if tipo == "manual" and ajuste:
        base = {g: float(ajuste["kg"].get(g) or 0) for g in GRUPOS}
    else:
        base = plantilla.get(tipo) or vacio()
    factor = max(0.0, 1.0 - float(margen_pct or 0) / 100.0)
    return {g: round(float(base.get(g) or 0) * factor) for g in GRUPOS}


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


def fila_dia(d: date, tipo: str, cap: dict, prog: dict, pend: dict, umbral_pct: float) -> dict:
    libre = {g: cap[g] - prog[g] for g in GRUPOS}
    pct_f = porcentaje(fino(prog), fino(cap))
    pct_g = porcentaje(prog["g"], cap["g"])
    return {"fecha": d.isoformat(), "tipo": tipo, "cap": cap, "prog": prog, "libre": libre,
            "sin_confirmar": pend, "pct_fino": pct_f, "pct_grueso": pct_g,
            "nivel": nivel([pct_f, pct_g], umbral_pct)}


def armar_dias(desde: date, hasta: date, base: dict) -> list:
    """Un día por fila, de `desde` a `hasta`. `base` trae lo leído de la base: feriados,
    ajustes, plantilla, config, programado {fecha: kg} y sin_confirmar {fecha: kg}."""
    dias, d = [], desde
    cfg = base["config"]
    while d <= hasta:
        tipo = tipo_del_dia(d, base["feriados"], base["ajustes"])
        cap = capacidad(tipo, base["plantilla"], base["ajustes"].get(d), cfg["margen_pct"])
        prog = base["programado"].get(d) or vacio()
        pend = base["sin_confirmar"].get(d) or vacio()
        fila = fila_dia(d, tipo, cap, prog, pend, cfg["umbral_pct"])
        fila["feriado"] = d in base["feriados"]
        dias.append(fila)
        d += timedelta(days=1)
    return dias


def cabe(dia: dict, pedido: dict) -> bool:
    """¿El pedido entra completo ese día? Cada grupo pedido tiene que caber en lo libre."""
    if dia["tipo"] == "cerrado":
        return False
    pedidos = [g for g in GRUPOS if float(pedido.get(g) or 0) > 0]
    return bool(pedidos) and all(dia["libre"][g] >= float(pedido[g]) for g in pedidos)


def resumen(dias: list, hoy: date, feriados, n_habiles: int = 10) -> dict:
    """Los indicadores: ocupación y días llenos en los próximos `n_habiles` hábiles, y el
    primer día con espacio (bajo el umbral en fino y grueso)."""
    prox = [x for x in dias if x["fecha"] > hoy.isoformat() and es_habil(date.fromisoformat(x["fecha"]), feriados)]
    prox = prox[:n_habiles]
    cap = sum(fino(x["cap"]) + x["cap"]["g"] for x in prox)
    prog = sum(fino(x["prog"]) + x["prog"]["g"] for x in prox)
    libre = next((x["fecha"] for x in prox if x["nivel"] == "ok"), None)
    return {"ocupacion_pct": porcentaje(prog, cap), "dias_llenos": sum(1 for x in prox if x["nivel"] == "lleno"),
            "primer_dia_libre": libre, "n_habiles": len(prox)}


def kg_de_filas(filas) -> dict:
    """[(fecha, diámetro, kg)] → {fecha: {grupo: kg}}."""
    out = {}
    for f, diam, kg in filas:
        g = grupo_de(diam)
        if g:
            dia = out.setdefault(f, vacio())
            dia[g] += float(kg or 0)
    return out


def rango(desde: str, semanas, hoy: date):
    """El periodo pedido (desde, hasta), acotado a MAX_DIAS."""
    try:
        d = date.fromisoformat(desde) if desde else hoy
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
    return {"margen_pct": numero("margen_pct", 0.0), "umbral_pct": numero("umbral_pct", 85.0)}


def leer_plantilla(cur) -> dict:
    cur.execute("SELECT tipo, c8, c10, c12, c16, cg FROM cyd_plantilla")
    return {r[0]: dict(zip(GRUPOS, (float(v or 0) for v in r[1:]))) for r in cur.fetchall()}


def leer_ajustes(cur, desde: date, hasta: date) -> dict:
    cur.execute("""SELECT fecha, tipo, c8, c10, c12, c16, cg, nota FROM cyd_dias
                    WHERE fecha BETWEEN %s AND %s""", (desde, hasta))
    return {r[0]: {"tipo": r[1], "kg": dict(zip(GRUPOS, (float(v or 0) for v in r[2:7]))), "nota": r[7] or ""}
            for r in cur.fetchall()}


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
    return {"feriados": feriados(cur), "ajustes": leer_ajustes(cur, desde, hasta),
            "plantilla": leer_plantilla(cur), "config": leer_config(cur),
            "programado": leer_programado(cur, desde, hasta, ESTADO_PROGRAMADO),
            "sin_confirmar": leer_programado(cur, desde, hasta, ESTADO_POR_CONFIRMAR)}


def dias_de(cur, desde: date, hasta: date) -> list:
    return armar_dias(desde, hasta, base_de(cur, desde, hasta))


def programa(cur, desde: str = None, semanas=None, hoy: date = None) -> dict:
    hoy = hoy or date.today()
    d, h = rango(desde, semanas, hoy)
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
    return {"desde": d.isoformat(), "hasta": h.isoformat(), "dias": dias, "kpis": kpis,
            "config": base["config"], "actualizado": ultima_carga(cur)}


# ---------------------------------------------------------------------------
# El detalle de un día: los códigos que lo llenan
# ---------------------------------------------------------------------------
def _ccs_del_dia(filas) -> list:
    por = {}
    for cc, obra, descr, cub, estado, sched, diam, kg in filas:
        g = grupo_de(diam)
        if not g:
            continue
        c = por.setdefault(cc, {"cc": cc, "obra": obra or "", "descr": descr or "", "cubicador": cub or "",
                                "estado": estado or "", "sched": sched, "kg": vacio()})
        c["kg"][g] += float(kg or 0)
    out = list(por.values())
    for c in out:
        c["total"] = round(fino(c["kg"]) + c["kg"]["g"])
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
# Capacidad: plantilla, margen y días ajustados
# ---------------------------------------------------------------------------
def _kg_valido(v) -> float:
    try:
        n = float(v or 0)
    except (TypeError, ValueError):
        raise ErrorPrograma("Los kilos tienen que ser números.")
    if n < 0 or n > 1_000_000:
        raise ErrorPrograma("Kilos fuera de rango.")
    return round(n)


def _pct_valido(v, nombre: str) -> float:
    try:
        n = float(v if v not in (None, "") else 0)
    except (TypeError, ValueError):
        raise ErrorPrograma("%s: tiene que ser un número." % nombre)
    if not 0 <= n <= 100:
        raise ErrorPrograma("%s: va de 0 a 100." % nombre)
    return n


def guardar_plantilla(cur, plantilla: dict, email: str) -> None:
    for tipo in PLANTILLAS:
        kg = plantilla.get(tipo)
        if kg is None:
            continue
        vals = [_kg_valido(kg.get(g)) for g in GRUPOS]
        cur.execute("""INSERT INTO cyd_plantilla (tipo, c8, c10, c12, c16, cg, editado_por, editado_el)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, now())
                       ON CONFLICT (tipo) DO UPDATE SET c8 = EXCLUDED.c8, c10 = EXCLUDED.c10, c12 = EXCLUDED.c12,
                         c16 = EXCLUDED.c16, cg = EXCLUDED.cg, editado_por = EXCLUDED.editado_por, editado_el = now()""",
                    [tipo] + vals + [email])


def guardar_config(cur, margen_pct, umbral_pct, email: str) -> None:
    valores = {"margen_pct": _pct_valido(margen_pct, "Margen de seguridad"),
               "umbral_pct": _pct_valido(umbral_pct, "Alerta de ocupación")}
    for clave, valor in valores.items():
        cur.execute("""INSERT INTO cyd_config (clave, valor, editado_por, editado_el) VALUES (%s, %s, %s, now())
                       ON CONFLICT (clave) DO UPDATE SET valor = EXCLUDED.valor, editado_por = EXCLUDED.editado_por,
                         editado_el = now()""", (clave, str(valor), email))


def guardar_dia(cur, fecha: str, tipo: str, kg: dict, nota: str, email: str) -> None:
    """`tipo` vacío o 'auto' = el día vuelve a seguir al calendario."""
    try:
        f = date.fromisoformat(fecha)
    except (TypeError, ValueError):
        raise ErrorPrograma("Fecha inválida.")
    if not tipo or tipo == "auto":
        cur.execute("DELETE FROM cyd_dias WHERE fecha = %s", (f,))
        return
    if tipo not in TIPOS_DIA:
        raise ErrorPrograma("Tipo de día desconocido.")
    vals = [(_kg_valido((kg or {}).get(g)) if tipo == "manual" else None) for g in GRUPOS]
    cur.execute("""INSERT INTO cyd_dias (fecha, tipo, c8, c10, c12, c16, cg, nota, editado_por, editado_el)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, now())
                   ON CONFLICT (fecha) DO UPDATE SET tipo = EXCLUDED.tipo, c8 = EXCLUDED.c8, c10 = EXCLUDED.c10,
                     c12 = EXCLUDED.c12, c16 = EXCLUDED.c16, cg = EXCLUDED.cg, nota = EXCLUDED.nota,
                     editado_por = EXCLUDED.editado_por, editado_el = now()""",
                [f, tipo] + vals + [(nota or "").strip()[:200] or None, email])


def capacidad_mes(cur, mes: str) -> dict:
    """La plantilla, el margen y cada día del mes con su tipo (ajustado o del calendario)."""
    try:
        primero = date.fromisoformat((mes or date.today().strftime("%Y-%m")) + "-01")
    except ValueError:
        raise ErrorPrograma("Mes inválido.")
    ultimo = (primero.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    fer = feriados(cur)
    ajustes = leer_ajustes(cur, primero, ultimo)
    plantilla, cfg = leer_plantilla(cur), leer_config(cur)
    dias, d = [], primero
    while d <= ultimo:
        aj = ajustes.get(d)
        tipo = tipo_del_dia(d, fer, ajustes)
        dias.append({"fecha": d.isoformat(), "tipo": tipo, "ajustado": aj is not None, "feriado": d in fer,
                     "kg": capacidad(tipo, plantilla, aj, 0), "nota": (aj or {}).get("nota", "")})
        d += timedelta(days=1)
    return {"mes": primero.strftime("%Y-%m"), "plantilla": plantilla, "config": cfg, "dias": dias}
