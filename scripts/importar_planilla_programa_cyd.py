# -*- coding: utf-8 -*-
"""Trae a Programa C&D (SPECS §18) lo que estaba sólo en la planilla de Planificación
(«Pedidos programados ASA Studio.xlsx», entrada/Programacion):

  · la hoja «+ 10 dias» → cyd_pedidos (origen 'excel'; se reemplaza lo importado antes).
La capacidad ya no se importa: la planta la manda y Planificación la pega (SPECS §18.5).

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


def main(aplicar: bool):
    from openpyxl import load_workbook
    wb = load_workbook(ARCHIVO, read_only=True, data_only=True)
    with get_conn() as conn:
        with conn.cursor() as cur:
            ped = pedidos(wb)
            print("%d pedidos de «+ 10 dias»" % len(ped))
            if not aplicar:
                print("Sin --aplicar: no se escribió nada.")
                return
            cur.execute("DELETE FROM cyd_pedidos WHERE origen = 'excel'")
            cur.executemany("""INSERT INTO cyd_pedidos (fecha_correo, cliente, kg_total, fecha_solicitada,
                                 fecha_programada, diametros, comentario, origen, creado_por)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, 'excel', 'planilla')""", ped)
        conn.commit()
    print("Listo: %d pedidos." % len(ped))


if __name__ == "__main__":
    main("--aplicar" in sys.argv)
