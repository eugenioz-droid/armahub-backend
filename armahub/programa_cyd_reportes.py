# -*- coding: utf-8 -*-
"""
PROGRAMA C&D › REPORTES (2-dic, SPECS §18.6) — los gráficos de control y el Excel del programa.

Ocupación por semana (programado fino y grueso contra la capacidad), cambios por obra y por
cubicador, pedidos sobre el límite por mes. Todo sale de lo mismo que la pestaña Programa.
"""
from datetime import date, timedelta

from . import programa_cyd as P
from .programa_cyd_pedidos import DIAS_LIMITE

PERIODOS = {"proximas4": (0, 27), "ultimas4": (-28, -1), "ultimos3m": (-91, -1)}


def periodo(clave: str, hoy: date):
    a, b = PERIODOS.get(clave or "proximas4", PERIODOS["proximas4"])
    return hoy + timedelta(days=a), hoy + timedelta(days=b)


def por_semana(dias: list) -> list:
    """Los días agrupados por semana (lunes): capacidad, programado fino y grueso, % ocupación."""
    semanas = {}
    for x in dias:
        f = date.fromisoformat(x["fecha"])
        lunes = (f - timedelta(days=f.weekday())).isoformat()
        s = semanas.setdefault(lunes, {"semana": lunes, "cap": 0.0, "fino": 0.0, "grueso": 0.0})
        s["cap"] += P.fino(x["cap"]) + x["cap"]["g"]
        s["fino"] += P.fino(x["prog"])
        s["grueso"] += x["prog"]["g"]
    out = sorted(semanas.values(), key=lambda s: s["semana"])
    for s in out:
        s["pct"] = P.porcentaje(s["fino"] + s["grueso"], s["cap"])
    return out


def _cambios_por(cur, campo: str, desde: date, hasta: date) -> list:
    cur.execute("""SELECT COALESCE(NULLIF(%s, ''), 'Sin dato'), COUNT(*) FROM cyd_cambios
                    WHERE detectado_el::date BETWEEN %%s AND %%s GROUP BY 1 ORDER BY 2 DESC LIMIT 10""" % campo,
                (desde, hasta))
    return [{"nombre": r[0], "n": r[1]} for r in cur.fetchall()]


def _pedidos_por_mes(cur, desde: date, hasta: date) -> list:
    fer = P.feriados(cur)
    cur.execute("""SELECT fecha_correo, fecha_programada FROM cyd_pedidos
                    WHERE fecha_correo BETWEEN %s AND %s""", (desde - timedelta(days=365), hasta))
    meses = {}
    for correo, prog in cur.fetchall():
        m = meses.setdefault(correo.strftime("%Y-%m"), {"mes": correo.strftime("%Y-%m"), "total": 0, "sobre": 0})
        m["total"] += 1
        m["sobre"] += 1 if P.habiles_entre(correo, prog, fer) > DIAS_LIMITE else 0
    return sorted(meses.values(), key=lambda m: m["mes"])[-12:]


def reportes(cur, clave: str, hoy: date = None) -> dict:
    hoy = hoy or date.today()
    desde, hasta = periodo(clave, hoy)
    dias = P.dias_de(cur, desde, hasta)
    return {"desde": desde.isoformat(), "hasta": hasta.isoformat(), "semanas": por_semana(dias),
            "cambios_obra": _cambios_por(cur, "obra", desde - timedelta(days=28), max(hasta, hoy)),
            "cambios_cubicador": _cambios_por(cur, "cubicador", desde - timedelta(days=28), max(hasta, hoy)),
            "pedidos_mes": _pedidos_por_mes(cur, desde, max(hasta, hoy)), "limite": DIAS_LIMITE}


# ---------------------------------------------------------------------------
# El Excel del programa: un día por fila, como la hoja «Programado» de la planilla
# ---------------------------------------------------------------------------
_NOMBRES = {"8": "8 mm", "10": "10 mm", "12": "12 mm", "16": "16 mm", "18": "18 mm", "22-25": "22-25 mm",
            "28-32": "28-32 mm"}
TITULOS = (["Fecha", "Capacidad"] + ["Cap. %s" % _NOMBRES[g] for g in P.CAP_GRUPOS] +
           ["Prog. %s" % _NOMBRES[g] for g in P.CAP_GRUPOS] +
           ["Prog. fino", "Prog. grueso", "Restante fino", "Restante grueso", "% fino", "% grueso", "Sin confirmar (kg)"])


def fila_excel(x: dict) -> list:
    """Un día como en la hoja «Programado» de la planilla: capacidad, programado y resumen."""
    sin = P.fino(x["sin_confirmar"]) + x["sin_confirmar"]["g"]
    estado = "Validada" if x["validada"] else ("Sin validar" if x["cargada"] else "Sin capacidad")
    return ([date.fromisoformat(x["fecha"]), estado] + [round(x["cap7"][g]) for g in P.CAP_GRUPOS] +
            [round(x["prog7"][g]) for g in P.CAP_GRUPOS] +
            [round(P.fino(x["prog"])), round(x["prog"]["g"]), round(x["libre_fino"]), round(x["libre_grueso"]),
             x["pct_fino"], x["pct_grueso"], round(sin)])


def libro(dias: list):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Programa C&D"
    ws.append(TITULOS)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="EEF6E2")
    for x in dias:
        ws.append(fila_excel(x))
    for fila in ws.iter_rows(min_row=2, max_col=1):
        fila[0].number_format = "dd-mm-yyyy"
    ws.freeze_panes = "C2"
    ws.column_dimensions["A"].width = 12
    return wb
