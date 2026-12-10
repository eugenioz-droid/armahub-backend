# -*- coding: utf-8 -*-
"""ÍTEMS POR CUBICADOR (10-dic): sub-tab «Ítems» de aSa Data.

Se congela la regla de COPIAS (corrida de verdad, en SQLite, que tiene funciones de ventana),
la regla de FILTROS por defecto (sólo Cubicación, sólo internos vigentes) y las cuentas de los
indicadores. Y que el sync guarde los ítems.

Correr con: python tests/test_items.py
"""
import os
import sqlite3
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("JWT_SECRET", "test-local-secret-que-no-vale-en-produccion")

from armahub import asa_items as ai  # noqa: E402

fallos = 0


def check(nombre, cond):
    global fallos
    print(("  OK  " if cond else "  XX  ") + nombre)
    if not cond:
        fallos += 1


def leer(*ruta):
    return open(os.path.join(ROOT, *ruta), encoding="utf-8").read()


print("TEST: ítems por cubicador")

print("\n1. Copias: misma obra, mismos ítems y mismos kilos (a 0,1) que un código anterior")
db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE t (control_code TEXT, asa_job_id TEXT, items INTEGER, kg REAL, order_date TEXT)")
db.executemany("INSERT INTO t VALUES (?,?,?,?,?)", [
    ("A1", "J1", 10, 500.04, "2024-01-10"),   # original
    ("A2", "J1", 10, 500.01, "2024-02-10"),   # copia: mismos kilos a 0,1
    ("A0", "J1", 10, 500.00, "2024-02-10"),   # misma fecha que A2, código menor: copia igual
    ("B1", "J2", 10, 500.04, "2024-03-01"),   # otra obra: no es copia
    ("C1", "J1", 11, 500.04, "2024-03-01"),   # otros ítems: no es copia
    ("D1", "J1", 10, 500.20, "2024-03-01"),   # otros kilos: no es copia
    ("E1", "J1", None, 500.04, "2024-04-01"),  # sin dato de ítems: nunca es copia
    ("E2", "J1", None, 500.04, "2024-05-01"),
])
copia = dict(db.execute("SELECT control_code, copia FROM (" + ai.sql_copias("t") + ")").fetchall())
check("el primero de la combinación es el original", copia["A1"] == 0)
check("los que repiten obra, ítems y kilos redondeados son copia", copia["A2"] == 1 and copia["A0"] == 1)
check("otra obra, otros ítems u otros kilos no son copia",
      copia["B1"] == 0 and copia["C1"] == 0 and copia["D1"] == 0)
check("sin dato de ítems nunca es copia", copia["E1"] == 0 and copia["E2"] == 0)
orden = [r[0] for r in db.execute(
    "SELECT control_code FROM (" + ai.sql_copias("t") + ") WHERE copia = 0 AND asa_job_id = 'J1' "
    "AND items = 10 AND ROUND(kg, 1) = 500.0")]
check("el original es el de fecha más antigua (luego código)", orden == ["A1"])
check("la ventana corre sobre toda la historia: el filtro de año va AFUERA",
      "WITH b AS (" + ai.sql_copias() + ")" in ai.sql_items("")
      and "EXTRACT(YEAR FROM p.order_date)::int IN (%s, %s)" in ai.sql_items("").split("WITH b AS")[1].split(") SELECT")[-1])

print("\n2. Filtros por defecto")
check("por defecto sólo obras de Cubicación", ai.TIPO_POR_DEFECTO == "Cubicación")
PROG = leer("armahub", "programacion.py")
check("...y el endpoint lo usa cuando no se manda tipo",
      "tipos: str = asa_items_logica.TIPO_POR_DEFECTO" in PROG)
check("externos y cuentas que no son personas no son internos",
      not any(ai.es_interno(p) for p in ("JHvelasquez", "Jsanchez", "MarioP", "Csantos", "RMC",
                                          "aSaAdmin", "admin", "EugenioZ", "Cretamal", "ASAADMIN", "", None)))
check("los del equipo sí", all(ai.es_interno(p) for p in ("Dvenegas", "Gmendoza", "jrodriguez", "ERAMIREZ")))


def fila(anio, mes, persona, obra="O1", seg="1 y 2", items=10, itc=0, cc=2, ccc=0, kg=1000.0, kgc=0.0):
    return (anio, mes, persona, obra, seg, items, itc, cc, ccc, kg, kgc)


crudas = [fila(2023, 3, "Dvenegas"), fila(2023, 11, "Dvenegas"), fila(2023, 5, "Exinterno"),
          fila(2023, 12, "JHvelasquez"), fila(2023, 12, "Gmendoza", items=0)]
filas = ai.filas_items(crudas, True)
check("vigente = interno que cubicó en los últimos 3 meses DEL AÑO MIRADO (no de hoy)",
      ai.activos_al_cierre(filas, 2023, date(2026, 12, 10)) == {"Dvenegas"})
check("...en el año en curso, los 3 meses hasta hoy",
      ai.activos_al_cierre(ai.filas_items([fila(2026, 9, "A"), fila(2026, 10, "B")], True),
                           2026, date(2026, 12, 10)) == {"B"})
check("se reusa la regla `_cubicadores` del Resumen mensual (≥1% del año)",
      "cubs = _cubicadores(asa_items_logica.serie_por_persona(filas, anio)" in PROG)
check("sin cubicadores marcados entra toda la data; con marcados, sólo ésos (como los otros sub-tabs)",
      "elegidos = _csv(personas)" in PROG
      and ai.armar(filas, 2023, [], date(2026, 12, 10))["kpis"] == ai.kpis([f for f in filas if f["anio"] == 2023], 2023, date(2026, 12, 10))
      and set(ai.armar(filas, 2023, ["Dvenegas"], date(2026, 12, 10))["serie"]) == {"Dvenegas"})
check("las exclusiones del resto de aSa Data (patrón y excluidas)",
      "p.job_name !~* %s" in ai.sql_items("")
      and "NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)" in ai.sql_items(""))

print("\n3. Contar o no contar copias")
c = ai.filas_items([fila(2025, 1, "A", items=100, itc=20, cc=10, ccc=2, kg=8000.0, kgc=1500.0)], True)[0]
n = ai.filas_items([fila(2025, 1, "A", items=100, itc=20, cc=10, ccc=2, kg=8000.0, kgc=1500.0)], False)[0]
check("contando, quedan todos", (c["items"], c["cc"], c["kg"]) == (100, 10, 8000.0))
check("sin contar, se restan las copias", (n["items"], n["cc"], n["kg"]) == (80, 8, 6500.0))
check("el % de copias se mide igual en los dos modos",
      ai.kpis([c], 2025, date(2026, 12, 10))["pct_copias"] == 20.0
      == ai.kpis([n], 2025, date(2026, 12, 10))["pct_copias"])

print("\n4. Indicadores")
check("días hábiles = lunes a viernes", ai.habiles_mes(2025, 12) == 23 and ai.habiles_mes(2026, 2) == 20)
check("...el mes en curso, hasta hoy", ai.habiles_mes(2026, 12, date(2026, 12, 10)) == 8)
k = ai.kpis(ai.filas_items([fila(2025, 1, "A", items=230, kg=23000.0), fila(2025, 2, "A", items=200),
                            fila(2025, 2, "B", items=100)], True), 2025, date(2026, 12, 10))
check("ítems por cubicador al mes = ítems / meses-persona con actividad",
      k["items"] == 530 and k["meses"] == 3 and abs(k["por_mes"] - 530 / 3) < 1e-9)
check("ítems por día hábil = ítems / días hábiles de esos meses (23 + 20 + 20)",
      k["dias"] == 63 and abs(k["por_dia"] - 530 / 63) < 1e-9)
check("kg por ítem", abs(k["kg_item"] - 25000.0 / 530) < 1e-9)
r = ai.armar(ai.filas_items([fila(2025, 1, "A", obra="X", items=30), fila(2025, 1, "B", obra="X", items=50),
                             fila(2025, 2, "A", obra="Y", seg="YPS", items=40), fila(2024, 1, "A", items=7),
                             fila(2025, 3, "C", obra="Z", items=999)], True),
             2025, ["A", "B"], date(2026, 12, 10))
check("por obra: ordenada por ítems y con su cubicador principal",
      [(o["obra"], o["items"], o["principal"]) for o in r["por_obra"]] == [("X", 80, "B"), ("Y", 40, "A")])
check("por segmento: participación sobre los ítems",
      [(s["segmento"], round(s["part"])) for s in r["por_segmento"]] == [("1 y 2", 67), ("YPS", 33)])
check("sólo los cubicadores elegidos; el año anterior va como referencia",
      r["kpis"]["items"] == 120 and r["previo"][0] == 7 and set(r["serie"]) == {"A", "B"})

print("\n5. El dato: aSa trae TotalItems y el sync lo guarda")
SYNC = leer("armahub", "asa_sync.py")
check("se pide TotalItems en la carga anual y en el incremental",
      'SUMAS_PEDIDOS = [("TotalItems", "Items")]' in SYNC and SYNC.count("extra=SUMAS_PEDIDOS") == 2)
check("se guarda en el INSERT y en el UPSERT",
      "estado, kg, anio, ultima_mod, items, visto_el, sync_id" in SYNC and "items=EXCLUDED.items" in SYNC)
import armahub.asa_sync as S  # noqa: E402
v = S._valor_pedido({"ControlCode": "X1", "OrderDate": "2025-03-01", "Kgs": 10, "Items": 75.0}, 9, 2025)
check("el valor del pedido lleva los ítems antes del sync_id", v[-2] == 75 and v[-1] == 9 and len(v) == 13)
check("sin dato de ítems queda NULL",
      S._valor_pedido({"ControlCode": "X1", "OrderDate": "2025-03-01"}, 9, 2025)[-2] is None)
MIG = leer("armahub", "migrations", "198_asa_pedidos_items.sql")
check("la migración agrega la columna a la tabla y rehace la vista con ella al final",
      "ADD COLUMN IF NOT EXISTS items INTEGER" in MIG and "ultima_mod, items" in MIG
      and "WHERE eliminado_el IS NULL" in MIG)

print("\n6. La pantalla")
HTM = leer("armahub", "templates", "tabs", "asa_data.html")
DSH = leer("armahub", "static", "js", "features", "programacion", "dashboards.js")
JS = leer("armahub", "static", "js", "features", "programacion", "items.js")
APP = leer("armahub", "templates", "app.html")
check("sub-tab y panel", "asaSubTab('items')" in HTM and 'id="asaPanelItems"' in HTM
      and "['items',  'asaSubItems',  'asaPanelItems']" in DSH)
check("el script se carga y el sub-tab lo llama",
      "programacion/items.js" in APP and "global.loadItems" in JS and "if (v === 'items')" in DSH)
check("cuatro indicadores con la tarjeta del manual (.arm-kpi), gráfico por mes y las tres tablas",
      JS.count("kpi('") >= 4 and 'class="arm-kpi"' in JS and 'class="arm-ds itmkpis"' in HTM and 'id="itmMesChart"' in HTM and 'id="itmObrasT"' in HTM
      and 'id="itmSegT"' in HTM and 'id="itmCubT"' in HTM and 'id="itmBusca"' in HTM)
check("gráfico sin nombres por defecto: una serie verde; «Por cubicador» la separa",
      "POR_CUB = false" in JS and "POR_CUB ? seriesPorCubicador() : serieTotal(totales)" in JS
      and 'id="itmPorCub"' in HTM)
check("los pisos repetidos cuentan: la pantalla no ofrece descontarlos (usuario 10-dic)",
      "itmCopias" not in HTM and "copias=" not in JS)
check("estados vacío y error", "Sin ítems para " in JS and "No se pudo cargar: " in JS)
check("los colores de segmento son los del Resumen mensual",
      "'1 y 2': '#42a5f5', '4 y 5': '#7EBA27', 'YPS': '#ffa726'" in JS)

print("\n" + ("TODO OK" if not fallos else "%d FALLO(S)" % fallos))
sys.exit(1 if fallos else 0)
