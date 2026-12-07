# -*- coding: utf-8 -*-
"""DEEP AUDIT (26-nov, SPECS §16) — el motor y su Excel, con casos reales de PL - EDIFICIO OPERA.

Lo que se congela:
  · el nombre: el estándar «SECTOR PISO CICLO» (export.py) y lo que se reporta de lo demás; la
    letra de ciclo la define el cliente (Z en OPERA) y se reporta usar dos letras en la obra;
  · las marcas: el modelo de A Detailer y su orden dentro de cada elemento (MH … CB en muros);
  · duplicados y doble pedido; Open estancado; peso fuera de rango; reprocesos;
  · el Excel: el mapa con un CC por celda, su color y el enlace a sus hallazgos;
  · fase 3 (30-nov): qué cambió desde la corrida anterior (la llave de un hallazgo), el Excel y
    el informe de cierre desde la pantalla, y la regla C1 (muro con mallas y sin cabezal).

Correr con: python tests/test_deep_audit.py
"""
import os
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("JWT_SECRET", "test-local-secret-que-no-vale-en-produccion")

fallos = 0


def check(nombre, cond):
    global fallos
    print(("  OK  " if cond else "  XX  ") + nombre)
    if not cond:
        fallos += 1


from armahub import deep_audit as D  # noqa: E402
from armahub import deep_audit_excel as X  # noqa: E402
from armahub import edificio_obra as EO  # noqa: E402  (el nombre, el lugar y el despacho: Edificio de obra)

print("El nombre del CC")
n = EO.leer_nombre("ELEV P1 C1")
check("el estándar no tiene problemas", (n["sector"], n["piso"], n["ciclo"], n["problemas"]) == ("ELEV", "P1", "C1", []))
check("LC → LCIELO, y se reporta", EO.leer_nombre("LC S1 Z1")["sector"] == "LCIELO"
      and "sector «LC» (debe ser LCIELO)" in EO.leer_nombre("LC S1 Z1")["problemas"])
n = EO.leer_nombre("ELEV Z1 P2")
check("la P es el piso aunque vaya después (usuario, 26-nov), y el orden se reporta",
      (n["piso"], n["ciclo"]) == ("P2", "Z1") and "el ciclo va antes que el piso" in n["problemas"])
n = EO.leer_nombre("ELEV Z1 S1 P4")
check("con dos pisos manda el de la torre, y se reporta", n["piso"] == "P4" and "dos pisos: S1 y P4" in n["problemas"])
check("«PISO 1» se lee como P1", EO.leer_nombre("ELEVACIONES PISO 1 Z1")["piso"] == "P1")
check("minúsculas", "minúsculas" in EO.leer_nombre("Elev p1 c1")["problemas"])
check("agregados y punto final", EO.leer_nombre("ELEV Z2 P1.")["problemas"][-1] == "termina en punto"
      and "agregados: (1°)" in EO.leer_nombre("ELEV S1 C1 (1°)")["problemas"])
check("una fundación no necesita piso", "sin piso" not in EO.leer_nombre("FUND Z3")["problemas"])


def cc(codigo, descr, estado="Open", kg=1000.0, fecha="2026-11-01", cub="nlopez", envio=None):
    return EO.ficha_cc({"cc": codigo, "descr": descr, "estado": estado, "kg": kg, "fecha": fecha, "cubicador": cub,
                       "envio": envio, "job": "2013218"}, date(2026, 11, 26))


ccs = [cc("SUQC", "FUND C1"), cc("SVAM", "FUND Z3"), cc("SVX2", "FUND Z4"), cc("SU49", "FUND Z2")]
n1 = D.regla_n1(ccs)
check("la letra del cliente (Z) vale; C1 en una obra de Z se reporta con la recomendación",
      len(n1) == 1 and n1[0]["cc"] == "SUQC" and "mantener una sola nomenclatura" in n1[0]["titulo"])

print("Las marcas")
check("el modelo de A Detailer", [D.clasificar_marca(m) for m in ("MH", "cb", "CB A", "FI", "", "F'", "TM")]
      == ["ok", "mayusculas", "fuera", "mayusculas", "vacia", "ok", "fuera"])
its = [{"LineNum": 1, "ElementID": "13-B", "Notes": "TC"}, {"LineNum": 2, "ElementID": "13-B", "Notes": "EC"},
       {"LineNum": 1, "ElementID": "13-O", "Notes": "MH"}, {"LineNum": 2, "ElementID": "13-O", "Notes": "MV"}]
check("el orden dentro de cada elemento: MH, MV, TR, EC, TC, CB (usuario, 26-nov)",
      D.desordenes(its, "ELEV") == [("13-B", "TC antes que EC")])
n2 = D.regla_n2([cc("SVIP", "ELEV P1 Z1")], {"SVIP": its + [{"LineNum": 3, "ElementID": "13-O", "Notes": "cb"}]})
check("un hallazgo por CC, con lo fuera de modelo, lo mal escrito y el orden",
      len(n2) == 1 and "mal escritas: cb (es CB)" in n2[0]["titulo"] and "orden: 1 elemento(s)" in n2[0]["titulo"])

print("Duplicados y doble pedido")
b1 = {"BarSizeDescr": "12mm", "ShpNameID": None, "LegAngle": "<la>1</la>", "TotalQty": 10, "ElementID": "E1",
      "Notes": "MH", "LineWeight": 50.0, "BarMark": "12mmA1"}
b2 = dict(b1, LegAngle="<la>2</la>", Notes="MV", BarMark="12mmA2")
a, b, c = cc("SUQC", "FUND C1", fecha="2026-09-23"), cc("SUXD", "FUND C1 1", fecha="2026-10-06"), cc("SVAM", "FUND Z3")
d1 = D.regla_d1([a, b, c], {"SUQC": [b1, b2], "SUXD": [dict(b2, BarMark="x"), dict(b1, BarMark="y")], "SVAM": [b1]})
check("mismo contenido barra a barra (aunque cambie la marca de aSa): el más nuevo", len(d1) == 1 and d1[0]["cc"] == "SUXD"
      and d1[0]["detalle"]["igual_a"] == "SUQC")
x, y = cc("SU3T", "ELEV Z2 P1", fecha="2026-10-13"), cc("SU5L", "ELEV Z2 P1.", fecha="2026-10-15")
d2 = D.regla_d2([x, y], {"SU3T": [b1, b2], "SU5L": [b1]}, set())
check("la misma barra del mismo elemento en otro CC del mismo sector: doble pedido (el caso real SU3T/SU5L)",
      len(d2) == 1 and d2[0]["cc"] == "SU5L" and d2[0]["detalle"]["ya_en"] == "SU3T" and d2[0]["kg"] == 50.0)
check("...y si ya se reportó como duplicado, no se repite", D.regla_d2([x, y], {"SU3T": [b1], "SU5L": [b1]}, {"SU5L"}) == [])

print("Estancados, peso, reprocesos")
e1 = D.regla_e1([cc("SUWP", "ELEV S1 C1", fecha="2026-10-04"), cc("SVXV", "ELEV P2 Z1", fecha="2026-11-20")],
                date(2026, 11, 26))
check("Open hace más de 30 días", len(e1) == 1 and e1[0]["detalle"]["dias"] == 53)
k = D.regla_k1([cc("A", "ELEV S1 Z1", kg=8000), cc("B", "ELEV S1 Z2", kg=7900), cc("C", "ELEV S1 Z3", kg=7500),
                cc("E", "ELEV S1 Z4", kg=700)])
check("un ciclo muy chico contra la mediana del piso", len(k) == 1 and k[0]["detalle"]["ciclo"] == "Z4")
check("con menos de 3 ciclos no se compara", D.regla_k1([cc("A", "ELEV S1 Z1", kg=8000), cc("E", "ELEV S1 Z4", kg=7)]) == [])
r = cc("SVN9", "REP CB", kg=90)
check("reprocesos y adicionales aparte, y no cuentan como nombre fuera de norma",
      r["tipo"] == "reproceso" and len(D.regla_r1([r])) == 1 and D.regla_n1([r]) == [])
check("Shipped en las últimas 3 semanas", cc("Z", "ELEV P1 Z1", "Shipped", envio="2026-11-10")["reciente"]
      and not cc("Z", "ELEV P1 Z1", "Shipped", envio="2026-10-10")["reciente"])

print("Despacho fuera de secuencia (O1) y el despacho desde aSa")
o = [cc("SU1S", "ELEV Z1 P2", "Shipped", envio="2026-10-20"), cc("SU22", "ELEV Z1 P3", "Shipped", envio="2026-10-27"),
     cc("SVIP", "ELEVACIONES PISO 1 Z1", "Open")]
o1 = D.regla_o1(o)
check("el caso real de OPERA: P2 y P3 despachados en octubre con el piso 1 todavía Open",
      [h["cc"] for h in o1] == ["SU1S", "SU22"] and "antes que SVIP P1" in o1[0]["titulo"])
check("en secuencia no se reporta", D.regla_o1([cc("A", "ELEV P1 Z1", "Shipped", envio="2026-10-01"),
                                                cc("B", "ELEV P2 Z1", "Shipped", envio="2026-10-10")]) == [])
check("otro ciclo u otro sector no cuentan", D.regla_o1([cc("A", "ELEV P2 Z1", "Shipped", envio="2026-10-01"),
                                                        cc("B", "ELEV P1 Z2", "Open"), cc("C", "LCIELO P1 Z1", "Open")]) == [])
check("la altura: P3 = 3, S1 = -1, la fundación más abajo que todo",
      (D.nivel(cc("x", "ELEV P3 Z1")), D.nivel(cc("x", "ELEV S1 Z1")), D.nivel(cc("x", "FUND Z1"))) == (3, -1, -99))
ccs_asa = {"SU1S": {"cc": "SU1S"}, "SVIP": {"cc": "SVIP"}}
EO._con_despacho(ccs_asa, [
    {"CtrlCode": "SU1S", "ShipID": "REM-1", "ProjShipDate": "2026-10-18T00:00:00", "SchedStatusDescr": "Confirmed"},
    {"CtrlCode": "SU1S", "ShipID": "REM-2", "ProjShipDate": "2026-10-20T00:00:00", "SchedStatusDescr": "Confirmed"},
    {"CtrlCode": "SVIP", "ShipID": None, "ProjShipDate": "2026-12-02T00:00:00", "ProjFabDate": "2026-11-30T00:00:00"}])
check("el despacho sale de aSa: la última fecha con remito y todos los remitos; sin remito, lo programado",
      ccs_asa["SU1S"]["envio"] == "2026-10-20" and ccs_asa["SU1S"]["remitos"] == ["REM-1", "REM-2"]
      and ccs_asa["SVIP"].get("envio") is None and ccs_asa["SVIP"]["envio_plan"] == "2026-12-02")

print("Indicadores")
hs = n1 + [D._h("N2", "media", "SUQC", "x")]
kp = D.kpis(ccs + [r], hs)
check("kilos, reprocesos y prolijidad por cubicador",
      kp["kg_total"] == 4090 and kp["kg_reprocesos"] == 90 and kp["cubicadores"]["nlopez"]["nombre"] == 1
      and kp["cubicadores"]["nlopez"]["marcas"] == 1 and kp["ccs_con_hallazgos"] == 1)

print("El Excel")
check("la torre arriba, la fundación al fondo", sorted(["S1", "P1", "Fundación", "P2"], key=X.orden_piso)
      == ["P2", "P1", "S1", "Fundación"])
check("C1 antes que Z1", sorted(["Z2", "C1", "Z1"], key=X.orden_ciclo) == ["C1", "Z1", "Z2"])
corrida = {"id": 1, "obra": "PL - EDIFICIO OPERA", "ccs": ccs + [r], "hallazgos": hs, "kpis": kp,
           "items": {"SUQC": [b1]}}
wb = X.libro(corrida)
check("las cinco hojas, en orden", wb.sheetnames == ["Mapa", "Hallazgos", "CC", "Barras", "Cubicadores"])
celdas = [c for fila in wb["Mapa"].iter_rows() for c in fila if isinstance(c.value, str) and c.value.startswith("SUQC")]
check("un CC por celda, con su color de estado y el enlace a sus hallazgos",
      len(celdas) == 1 and celdas[0].hyperlink is not None and "Hallazgos" in celdas[0].hyperlink.location
      and celdas[0].fill.start_color.rgb.endswith(X.COLOR_ESTADO["Open"]) and "⚠2" in celdas[0].value)

print("C1 · Muro con mallas y sin cabezal")
def it(el, marca, kg=10.0):
    return {"ElementID": el, "Notes": marca, "LineWeight": kg}


p1, p1b, p2 = cc("SV01", "ELEV P1 Z1"), cc("SV02", "ELEV P1 Z1 PARTE 2"), cc("SV03", "ELEV P2 Z1")
its_c1 = {"SV01": [it("13-B", "MH", 30), it("13-B", "MV", 20), it("13-O", "mh"), it("13-O", "CB"), it("13-K", "MH"),
                   it("13-P", "MV"), it("13-P", "CB SUP")],
          "SV02": [it("13-K", "EC")],
          "SV03": [it("13-B", "MH")]}
c1 = D.regla_c1([p1, p1b, p2], its_c1)
check("el muro con MH y MV sin CB, EC ni TC se reporta, con sus kilos",
      [(h["cc"], h["detalle"]["elementos"]) for h in c1] == [("SV01", ["13-B"]), ("SV03", ["13-B"])]
      and c1[0]["kg"] == 50.0 and c1[0]["regla"] == "C1")
check("el cabezal en otro CC del mismo piso y ciclo (parte 2) vale; cuentan «mh» y «CB SUP» (OPERA)",
      all(not {"13-K", "13-O", "13-P"} & set(h["detalle"]["elementos"]) for h in c1))
check("sólo elevaciones: una losa con mallas no es un muro",
      D.regla_c1([cc("SV04", "LCIELO P1 Z1")], {"SV04": [it("L1", "MH")]}) == [])

print("Qué cambió desde la corrida anterior")
ant = [D._h("E1", "media", "SUWP", "Open hace 40 días sin procesarse", {"dias": 40}),
       D._h("D2", "alta", "SU5L", "1 barra(s) ya pedidas en SU3T", {"ya_en": "SU3T"}),
       D._h("Q1", "media", "SVIP", "Reclamo 2026-067: faltan cabezales"),
       D._h("N1", "aviso", "SUQC", "Nombre fuera de norma: minúsculas")]
hoy_h = [D._h("E1", "media", "SUWP", "Open hace 44 días sin procesarse", {"dias": 44}),
         D._h("D2", "alta", "SU5L", "1 barra(s) ya pedidas en SU3U", {"ya_en": "SU3U"}),
         D._h("Q1", "media", None, "Reclamo 2026-067: faltan cabezales en el eje 4"),
         D._h("C1", "media", "SV01", "Muro con mallas y sin cabezal")]
cmp = D.comparar(hoy_h, ant, 2)
check("la llave: regla y CC; el título que cambia (días) no hace un hallazgo nuevo",
      D.llave(hoy_h[0]) == D.llave(ant[0]) and not hoy_h[0]["nuevo"])
check("D2 contra otro CC sí es otro hallazgo", hoy_h[1]["nuevo"])
check("un reclamo es su número, aunque cambien su texto o su CC", not hoy_h[2]["nuevo"])
check("lo de una regla que la corrida anterior no tenía (C1 desde la versión 3) no es nuevo",
      not hoy_h[3]["nuevo"] and D.comparar([dict(hoy_h[3])], [], 3)["nuevos"] == 1)
check("resueltos: lo de antes que hoy no está", cmp["nuevos"] == 1
      and sorted(h["regla"] for h in cmp["resueltos"]) == ["D2", "N1"])

print("El Excel y el informe de cierre desde la pantalla")
from armahub import deep_audit_pdf as P  # noqa: E402
from armahub.chequeos_api import router  # noqa: E402
rutas = {r.path.replace("/api/v1", "") for r in router.routes}
check("las rutas del Excel y del informe", {"/deep-audit/corridas/{audit_id}/excel", "/deep-audit/corridas/{audit_id}/pdf"} <= rutas)
check("el nombre del Excel lleva obra, fecha y corrida", X.nombre_archivo("PL - EDIFICIO OPERA", "2026-11-30", 12)
      == "Deep Audit PL - EDIFICIO OPERA 2026-11-30 DA-12.xlsx")
foto = [dict(c, hallazgos=0) for c in ccs + [r]]
validados = [dict(h, id=i, estado=e, nota=n, revisado_por="ana@x.cl", revisado_nombre="Ana", revisado_el="2026-11-30T10:00:00")
             for i, (h, e, n) in enumerate([(hs[0], "confirmado", "corregido en aSa"), (hs[1], "descartado", None)], 1)]
guardada = {"id": 12, "obra": "PL - EDIFICIO OPERA", "creado_el": "2026-11-30T09:00:00", "creado_por": "eugenio.z@x.cl",
            "creado_nombre": "Eugenio", "kpis": kp, "foto": foto, "ccs": foto, "items": {}, "hallazgos": validados}
wb = X.libro(guardada)
val = [(f[6].value, f[10].value, f[11].value) for f in wb["Hallazgos"].iter_rows(min_row=2)]
check("el Excel de una corrida guardada: la validación y la nota de cada hallazgo",
      ("N1 Nombre", "confirmado", "corregido en aSa") in val and ("N2 Marcas", "descartado", None) in val)
check("el estado de la revisión del informe", P.estado_revision(validados) == "cerrada"
      and P.estado_revision([dict(validados[0], estado="pendiente")]) == "planificada")
res = {f["regla"]: f for f in P.resumen(validados + [dict(validados[0], regla="C1", estado="pendiente")])}
check("el resumen por regla: confirmados, descartados y pendientes",
      (res["N1"]["confirmados"], res["N2"]["descartados"], res["C1"]["pendientes"]) == (1, 1, 1)
      and [x for x, _ in P.por_regla(validados)] == ["N1", "N2"])
pdf = P.InformeCierre(guardada).build()
check("el informe de cierre sale en PDF", pdf[:5] == b"%PDF-" and len(pdf) > 1500)
check("...también sin nada confirmado", P.InformeCierre(dict(guardada, hallazgos=[]))
      .build()[:5] == b"%PDF-")

print("Reubicar a mano (7-dic)")


class Cur:
    """Un cursor de mentira: guarda lo que se ejecuta y devuelve las filas que se le dejan."""
    def __init__(self, filas=()):
        self.filas, self.hechos = list(filas), []

    def execute(self, sql, params=()):
        self.hechos.append((" ".join(sql.split()), params))

    def fetchall(self):
        return self.filas


c6 = EO.ubicar({"cc": "SU6F", "descr": "ELEV Z2 P2"}, None)
check("sin reubicar, el lugar es el que dice el nombre", (c6["piso"], c6["ciclo"], "reubicado" in c6) == ("P2", "Z2", False))
u = {"piso": "S1", "ciclo": "Z2", "por": "eugenio.z@x.cl", "nombre": "Eugenio", "el": "2026-12-07T12:00:00+00:00"}
c6 = EO.ubicar({"cc": "SU6F", "descr": "ELEV Z2 P2", "piso": "P2", "ciclo": "Z2", "sector": "ELEV"}, u)
check("el caso de OPERA: «ELEV Z2 P2» (la P era una partición) queda en S1 · Z2, y se guarda lo que decía el nombre",
      (c6["sector"], c6["piso"], c6["ciclo"]) == ("ELEV", "S1", "Z2")
      and (c6["reubicado"]["piso"], c6["reubicado"]["ciclo"], c6["reubicado"]["nombre"]) == ("P2", "Z2", "Eugenio"))
check("al devolverlo vuelve a su nombre, aunque la foto guardada lo tuviera movido",
      (EO.ubicar(dict(c6), None)["piso"], "reubicado" in EO.ubicar(dict(c6), None)) == ("P2", False))
f = EO.ubicar({"cc": "X", "descr": "Estanque de Agua"}, dict(u, piso="FUND", ciclo="Z1"))
check("a la fila de la fundación", (f["sector"], f["piso"], f["ciclo"], D.nivel(f)) == ("FUND", None, "Z1", -99))
o = [EO.ubicar(cc("SU1S", "ELEV Z1 P2", "Shipped", envio="2026-10-20"), dict(u, ciclo="Z1")), cc("SVIP", "ELEVACIONES PISO 1 Z1", "Open")]
check("las reglas usan el lugar puesto a mano: ya no es un despacho fuera de secuencia", D.regla_o1(o) == [])
cur = Cur()
check("guardar: una fila por CC, que se pisa", D.reubicar(cur, "SU6F", "2013218", "s1", "z2", "eugenio.z@x.cl")["reubicado"]
      and "ON CONFLICT (cc) DO UPDATE" in cur.hechos[0][0] and cur.hechos[0][1] == ("SU6F", "2013218", "S1", "Z2", "eugenio.z@x.cl"))
cur = Cur()
check("sin piso ni ciclo se borra: vuelve a su nombre", not D.reubicar(cur, "SU6F", "2013218", None, None, "x")["reubicado"]
      and cur.hechos[0][0].startswith("DELETE FROM deep_audit_ubicacion"))
try:
    D.reubicar(Cur(), "SU6F", "2013218", "PISO 2", "Z2", "x")
    malo = False
except ValueError:
    malo = True
check("un piso o un ciclo que no existe se rechaza", malo)
try:
    D.reubicar(Cur(), "SU6F", "2013218", "S1", "P2", "x")
    malo = False
except ValueError:
    malo = True
check("un piso no vale como ciclo", malo)
from datetime import datetime, timezone  # noqa: E402
check("los reubicados después de la corrida se cuentan (sus hallazgos son de antes)",
      D.despues([c6, {"cc": "X"}], datetime(2026, 12, 1, tzinfo=timezone.utc)) == 1
      and D.despues([c6], datetime(2026, 12, 8, tzinfo=timezone.utc)) == 0)
cur = Cur([("SU6F", "S1", "Z2", "eugenio.z@x.cl", "Eugenio", __import__("datetime").datetime(2026, 12, 7, 12, 0))])
check("lo reubicado de una obra, por CC", EO.ubicaciones(cur, ["2013218"])["SU6F"]["piso"] == "S1" and cur.hechos[0][1] == (["2013218"],))
check("la ruta para reubicar", "/deep-audit/cc/{cc}/ubicacion" in rutas)
# 7-dic: con el alias «u» la consulta chocaba con la de nombre_de (users u) y daba error interno al
# abrir cualquier corrida y al auditar. Los cursores de mentira no lo ven: se fija el alias.
check("la consulta de lo reubicado no usa el alias de la tabla de usuarios",
      "FROM deep_audit_ubicacion lugar" in cur.hechos[0][0] and "LOWER(lugar.puesto_por)" in cur.hechos[0][0])

print("\nFALLOS: %d" % fallos if fallos else "\nTODO OK")
sys.exit(1 if fallos else 0)
