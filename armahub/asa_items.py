"""
ÍTEMS POR CUBICADOR (10-dic) — la lógica de la subpestaña «Ítems» de aSa Data.

El pedido del usuario: «un gráfico con la cantidad de items producidos y ojalá algunos KPIs
asociados (como peso promedio por item)… separar esos números por obra y por segmento».
El dato es `asa_pedidos.items` (getOrderSummary.TotalItems sumado por código, migración 198).

Módulo sin rutas: la ruta vive en programacion.py, que le pasa los filtros del tab. Así esto
se prueba sin servidor ni base (tests/test_items.py).

COPIA = un código de control cuya combinación (obra, ítems, kilos redondeados a 0,1) ya
apareció en un código anterior, ordenando por fecha de pedido y luego por código. En
2023-2025 son el 17% de los ítems, casi siempre pisos tipo copiados. Se marca sobre TODA la
historia y no sólo sobre el año mirado: el piso tipo copiado en enero de un original de
diciembre sigue siendo copia.
"""
import calendar
from datetime import date

# Cuentas que por defecto NO entran (quedan como chips que se pueden marcar). Externos al
# área, y cuentas que no son una persona cubicando. Dato del usuario (10-dic).
EXTERNOS = ("JHvelasquez", "Jsanchez", "MarioP", "Csantos", "RMC")
NO_PERSONAS = ("aSaAdmin", "admin", "EugenioZ", "Cretamal")
_FUERA = {x.lower() for x in EXTERNOS + NO_PERSONAS}
# Por defecto sólo obras de Cubicación: las digitaciones no son ítems cubicados.
TIPO_POR_DEFECTO = "Cubicación"


def es_interno(persona) -> bool:
    return bool(persona) and persona.strip().lower() not in _FUERA


def sql_copias(fuente: str = "asa_pedidos") -> str:
    """Cada código de control con su marca `copia`. La ventana corre sobre toda la fuente:
    quien la use filtra AFUERA (en la consulta que la envuelve), nunca adentro."""
    return ("SELECT p.*, (p.items IS NOT NULL AND ROW_NUMBER() OVER ("
            " PARTITION BY p.asa_job_id, p.items, ROUND(p.kg, 1)"
            " ORDER BY p.order_date, p.control_code) > 1) AS copia"
            " FROM " + fuente + " p")


def sql_items(filtro: str) -> str:
    """Los ítems de dos años (el elegido y el anterior), agregados en la base al grano
    año × mes × cubicador × obra. Parámetros: año, año anterior, sin segmento, patrón de
    obras fuera, y los del `filtro` (alias p = pedido, at = atributos de la obra)."""
    return (
        "WITH b AS (" + sql_copias() + ")"
        " SELECT EXTRACT(YEAR FROM p.order_date)::int, EXTRACT(MONTH FROM p.order_date)::int,"
        "        NULLIF(TRIM(p.detail_person), ''), p.job_name,"
        "        COALESCE(NULLIF(TRIM(at.segmento), ''), %s),"
        "        SUM(p.items), COALESCE(SUM(p.items) FILTER (WHERE p.copia), 0),"
        "        COUNT(*), COUNT(*) FILTER (WHERE p.copia),"
        "        COALESCE(SUM(p.kg), 0), COALESCE(SUM(p.kg) FILTER (WHERE p.copia), 0)"
        "   FROM b p LEFT JOIN asa_obra_atributos at ON at.asa_job_id = p.asa_job_id"
        "  WHERE p.items IS NOT NULL AND p.order_date IS NOT NULL"
        "    AND EXTRACT(YEAR FROM p.order_date)::int IN (%s, %s)"
        "    AND p.job_name !~* %s"
        "    AND p.asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)" + filtro +
        "  GROUP BY 1, 2, 3, 4, 5")


def filas_items(crudas, contar_copias: bool) -> list:
    """Las filas de `sql_items` como dicts. Sin contar copias, a cada fila se le restan las
    suyas; `items_todos` y `items_copia` quedan siempre, para el % de copias."""
    resta = 0 if contar_copias else 1
    out = []
    for a, m, per, obra, seg, it, itc, cc, ccc, kg, kgc in crudas:
        it, itc, kg, kgc = int(it or 0), int(itc or 0), float(kg or 0), float(kgc or 0)
        out.append({"anio": a, "mes": m, "persona": per, "obra": obra, "segmento": seg,
                    "items": it - resta * itc, "cc": cc - resta * ccc, "kg": kg - resta * kgc,
                    "items_todos": it, "items_copia": itc})
    return out


def serie_por_persona(filas, anio: int) -> dict:
    """{cubicador: [ítems de enero … diciembre]} del año, para la regla de vigentes."""
    serie = {}
    for f in filas:
        if f["anio"] == anio and f["persona"]:
            serie.setdefault(f["persona"], [0] * 12)[f["mes"] - 1] += f["items"]
    return serie


def activos_al_cierre(filas, anio: int, hoy: date, meses: int = 3) -> set:
    """Los internos que cubicaron en los últimos `meses` del período mirado: hasta hoy si es
    el año en curso, hasta diciembre si es uno cerrado. Es la regla de «vigente» del Resumen
    mensual llevada al año que se mira: con la fecha de hoy, mirar 2023 dejaría fuera a
    quien cubicó todo ese año y ya no está."""
    ref = hoy if anio >= hoy.year else date(anio, 12, 31)
    tope = ref.year * 12 + ref.month
    return {f["persona"] for f in filas
            if es_interno(f["persona"]) and f["items"] > 0
            and 0 <= tope - (f["anio"] * 12 + f["mes"]) < meses}


def habiles_mes(anio: int, mes: int, hoy: date = None) -> int:
    """Lunes a viernes del mes; si es el mes en curso, sólo hasta hoy (sin feriados)."""
    ultimo = calendar.monthrange(anio, mes)[1]
    if hoy is not None and (anio, mes) == (hoy.year, hoy.month):
        ultimo = hoy.day
    return sum(1 for d in range(1, ultimo + 1) if date(anio, mes, d).weekday() < 5)


def kpis(filas, anio: int, hoy: date) -> dict:
    """Los indicadores de un conjunto de filas del año. Los ritmos se miden sobre los meses
    en que cada cubicador cubicó; el mes en curso cuenta por los días hábiles que lleva."""
    items = sum(f["items"] for f in filas)
    kg = sum(f["kg"] for f in filas)
    todos = sum(f["items_todos"] for f in filas)
    activos = {(f["persona"], f["mes"]) for f in filas if f["items"] > 0}
    dias = sum(habiles_mes(anio, m, hoy) for _, m in activos)
    meses = sum(habiles_mes(anio, m, hoy) / (habiles_mes(anio, m) or 1) for _, m in activos)
    return {"items": items, "kg": kg, "cc": sum(f["cc"] for f in filas),
            "meses": round(meses, 2), "dias": dias,
            "por_mes": items / meses if meses else 0,
            "por_dia": items / dias if dias else 0,
            "kg_item": kg / items if items else 0,
            "pct_copias": 100.0 * sum(f["items_copia"] for f in filas) / todos if todos else 0}


def _agrupar(filas, clave) -> dict:
    grupos = {}
    for f in filas:
        grupos.setdefault(f[clave], []).append(f)
    return grupos


def por_cubicador(filas, anio: int, hoy: date) -> list:
    return sorted((dict(kpis(fs, anio, hoy), nombre=p) for p, fs in _agrupar(filas, "persona").items()),
                  key=lambda x: -x["items"])


def por_obra(filas) -> list:
    """Cada obra con su segmento, sus totales y quién la cubicó más (en ítems)."""
    out = []
    for obra, fs in _agrupar(filas, "obra").items():
        quien = {}
        for f in fs:
            quien[f["persona"]] = quien.get(f["persona"], 0) + f["items"]
        items = sum(f["items"] for f in fs)
        kg = sum(f["kg"] for f in fs)
        out.append({"obra": obra, "segmento": fs[0]["segmento"], "items": items,
                    "cc": sum(f["cc"] for f in fs), "kg": kg,
                    "kg_item": kg / items if items else 0,
                    "principal": max(quien, key=lambda p: quien[p]) if quien else None})
    return sorted(out, key=lambda x: -x["items"])


def por_segmento(filas) -> list:
    total = sum(f["items"] for f in filas) or 1
    out = []
    for seg, fs in _agrupar(filas, "segmento").items():
        items = sum(f["items"] for f in fs)
        kg = sum(f["kg"] for f in fs)
        out.append({"segmento": seg, "items": items, "cc": sum(f["cc"] for f in fs), "kg": kg,
                    "kg_item": kg / items if items else 0, "part": 100.0 * items / total})
    return sorted(out, key=lambda x: -x["items"])


def doce_meses(filas) -> list:
    serie = [0] * 12
    for f in filas:
        serie[f["mes"] - 1] += f["items"]
    return serie


def armar(filas, anio: int, elegidos: list, hoy: date) -> dict:
    """Todo lo que la pantalla pinta, con los cubicadores elegidos; sin elegidos, todos."""
    sel = set(elegidos)
    del_anio = [f for f in filas if f["anio"] == anio and (not sel or f["persona"] in sel)]
    previo = [f for f in filas if f["anio"] == anio - 1 and (not sel or f["persona"] in sel)]
    serie = {p: doce_meses(fs) for p, fs in _agrupar(del_anio, "persona").items()}
    return {"kpis": kpis(del_anio, anio, hoy),
            "serie": serie, "previo": doce_meses(previo),
            "por_cubicador": por_cubicador(del_anio, anio, hoy),
            "por_obra": por_obra(del_anio), "por_segmento": por_segmento(del_anio)}
