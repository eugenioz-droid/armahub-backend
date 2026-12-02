# -*- coding: utf-8 -*-
"""Trae a Programa C&D (SPECS §18) lo que estaba sólo en la planilla de Planificación
(«Pedidos programados ASA Studio.xlsx», entrada/Programacion):

  · la hoja «+ 10 dias» → cyd_pedidos (origen 'excel'; se reemplaza lo importado antes);
  · los días de la hoja «Programado» de hoy en adelante cuya capacidad no es la del calendario
    (07-dic con capacidad de sábado, 12-dic reducido, 24 y 31-dic…) → cyd_dias.

Sin --aplicar sólo muestra lo que haría. Uso:
    python scripts/importar_planilla_programa_cyd.py [--aplicar]
"""
import os
import sys
from datetime import date, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import entorno_real  # noqa: E402

entorno_real.cargar()
from armahub import programa_cyd as P  # noqa: E402
from armahub.db import get_conn  # noqa: E402

ARCHIVO = os.path.join(ROOT, "entrada", "Programacion", "Pedidos programados ASA Studio.xlsx")


def _d(v):
    return v.date() if isinstance(v, datetime) else (v if isinstance(v, date) else None)


def pedidos(wb) -> list:
    out = []
    for r in wb["+ 10 dias"].iter_rows(min_row=4, min_col=2, max_col=9, values_only=True):
        correo, cliente, kg, solicitada, programada, diam, _dias, coment = r
        if not cliente or not _d(correo):
            continue
        out.append((_d(correo), str(cliente).strip(), float(kg or 0), _d(solicitada), _d(programada),
                    (str(diam).strip() if diam else None), (str(coment).strip() if coment else None)))
    return out


def dias(wb, hoy: date, plantilla: dict, fer) -> list:
    """Los días cuya capacidad no es la que daría el calendario."""
    out = []
    for r in wb["Programado"].iter_rows(min_row=7, max_row=400, min_col=2, max_col=9, values_only=True):
        f = _d(r[0])
        if not f or f < hoy:
            continue
        kg = dict(zip(P.GRUPOS, (float(v or 0) for v in r[3:8])))
        calendario = P.tipo_del_dia(f, fer, {})
        if kg == P.capacidad(calendario, plantilla, None, 0):
            continue
        tipo = next((t for t in P.PLANTILLAS if plantilla.get(t) == kg), "manual")
        out.append((f, tipo, kg))
    return sorted(out)


def main(aplicar: bool):
    from openpyxl import load_workbook
    wb = load_workbook(ARCHIVO, read_only=True, data_only=True)
    with get_conn() as conn:
        with conn.cursor() as cur:
            plantilla, fer = P.leer_plantilla(cur), P.feriados(cur)
            ped, ds = pedidos(wb), dias(wb, date.today(), plantilla, fer)
            print("%d pedidos de «+ 10 dias»" % len(ped))
            for f, tipo, kg in ds:
                print("  %s  %-8s %s" % (f, tipo, kg))
            if not aplicar:
                print("Sin --aplicar: no se escribió nada.")
                return
            cur.execute("DELETE FROM cyd_pedidos WHERE origen = 'excel'")
            cur.executemany("""INSERT INTO cyd_pedidos (fecha_correo, cliente, kg_total, fecha_solicitada,
                                 fecha_programada, diametros, comentario, origen, creado_por)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, 'excel', 'planilla')""", ped)
            for f, tipo, kg in ds:
                P.guardar_dia(cur, f.isoformat(), tipo, kg, "Desde la planilla", "planilla")
        conn.commit()
    print("Listo: %d pedidos y %d días." % (len(ped), len(ds)))


if __name__ == "__main__":
    main("--aplicar" in sys.argv)
