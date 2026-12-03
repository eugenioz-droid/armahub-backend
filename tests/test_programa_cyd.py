"""PROGRAMA C&D (2-dic, SPECS §18): las reglas que no se pueden perder.

  · el grupo de cada diámetro (fino por diámetro, grueso desde 18 mm);
  · la capacidad de la planta en 7 grupos, en toneladas, y su suma en el programa;
  · la ocupación y su nivel (umbral y sobre 100 %);
  · un pedido cabe sólo si todos sus grupos caben, y nunca un día cerrado;
  · la comparación de fotos: nuevo, fecha, kilos, fecha y kilos, fuera; sin ruido por redondeo;
  · los días hábiles entre el correo y la fecha programada.

Correr con: python tests/test_programa_cyd.py
"""
import os
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("JWT_SECRET", "test-local-secret-que-no-vale-en-produccion")

import armahub.programa_cyd as P  # noqa: E402
import armahub.programa_cyd_cambios as C  # noqa: E402
import armahub.programa_cyd_capacidad as CA  # noqa: E402
import armahub.programa_cyd_reportes as R  # noqa: E402

fallos = 0


def check(nombre, cond, detalle=""):
    global fallos
    print(("  OK  " if cond else "  XX  ") + nombre + (("  -- " + str(detalle)[:200]) if not cond else ""))
    if not cond:
        fallos += 1


def kg(k8=0, k10=0, k12=0, k16=0, g=0):
    return {"8": k8, "10": k10, "12": k12, "16": k16, "g": g}


def kg7(k8=0, k10=0, k12=0, k16=0, g18=0, g22=0, g28=0):
    return {"8": k8, "10": k10, "12": k12, "16": k16, "18": g18, "22-25": g22, "28-32": g28}


print("TEST: Programa C&D")

# Grupos
check("8 a 16 mm van por diámetro", [P.grupo_de(d) for d in (8, 10, 12, 16)] == ["8", "10", "12", "16"])
check("18 mm y más es grueso", all(P.grupo_de(d) == "g" for d in (18, 22, 25, 28, 32, 36)))
check("un diámetro raro no entra", P.grupo_de(6) == "" and P.grupo_de(0) == "")
check("grupos de la planta: 18 / 22-25 / 28-32 (y el 36)",
      [P.grupo_cap_de(d) for d in (8, 16, 18, 22, 25, 28, 32, 36, 6)] == ["8", "16", "18", "22-25", "22-25", "28-32", "28-32", "28-32", ""])
check("kilos por grupo de la planta", P.kg_de_filas([("d", 22, 5), ("d", 25, 5), ("d", 8, 1)])["d"]["22-25"] == 10)

# Capacidad de la planta (7 grupos) -> programa (grueso sumado)
FER = frozenset({date(2026, 12, 8)})
CAP7 = {"8": 17000, "10": 13000, "12": 17000, "16": 11500, "18": 22200, "22-25": 16700, "28-32": 10400}
check("el grueso de la planta se suma (22,2 + 16,7 + 10,4 = 49,3 t)",
      P.cap_programa(CAP7) == kg(17000, 13000, 17000, 11500, 49300), P.cap_programa(CAP7))
check("completa con los 7 grupos; un 0 cuenta, vacío no",
      P.completa(CAP7) and P.completa(dict(CAP7, **{"28-32": 0})) and not P.completa(dict(CAP7, **{"28-32": None}))
      and not P.completa({}))
check("toneladas: «17,5» -> 17.500 kg, vacío -> None", CA.toneladas("17,5") == 17500 and CA.toneladas("") is None
      and CA.toneladas(None) is None and CA.toneladas(8.5) == 8500)
for malo in ("abc", "-3", "250"):
    try:
        CA.toneladas(malo)
        check("«%s» se rechaza" % malo, False)
    except P.ErrorPrograma:
        check("«%s» se rechaza" % malo, True)
BASE = {"feriados": FER, "config": {"umbral_pct": 85}, "programado": {date(2026, 12, 9): kg7(20000)},
        "sin_confirmar": {}, "capacidad": {date(2026, 12, 7): {"kg": CAP7, "validada_por": "jose"},
                                           date(2026, 12, 9): {"kg": dict(CAP7, **{"8": None}), "validada_por": None}}}
DS = P.armar_dias(date(2026, 12, 7), date(2026, 12, 9), BASE)
check("día cargado y validado", DS[0]["cargada"] and DS[0]["validada"] and DS[0]["cap"]["g"] == 49300)
check("feriado sin capacidad: no cargado, marcado", DS[1]["feriado"] and not DS[1]["cargada"])
check("día a medias: no cargado y lo programado queda sobre capacidad", not DS[2]["cargada"] and DS[2]["nivel"] == "lleno")
check("un día sin capacidad no recibe pedidos", not P.cabe(DS[1], kg(1)))
fr = CA.fila(date(2026, 12, 6), {"kg": CAP7, "validada_por": None, "validada_el": None}, FER, date(2026, 12, 2))
check("fila de capacidad en toneladas con totales", fr["t"]["22-25"] == 16.7 and fr["fino"] == 58.5
      and fr["grueso"] == 49.3 and fr["total"] == 107.8 and fr["domingo"], fr)

# Validar cierra el día
HOY2 = date(2026, 12, 2)
check("sin validar: se edita", CA.bloqueo(date(2026, 12, 9), False, HOY2) is None)
check("validado futuro: se reabre", CA.bloqueo(date(2026, 12, 9), True, HOY2) == "validado")
check("validado de hoy o antes: historia", CA.bloqueo(HOY2, True, HOY2) == "historia"
      and CA.bloqueo(date(2026, 12, 1), True, HOY2) == "historia")
check("pegar no toca un día validado", CA.estado_pegado({"8": 1}, {"kg": {"8": 5}, "validada_por": "j"}) == "bloqueado")
check("pegar en día vacío = nuevo", CA.estado_pegado({"8": 1}, None) == "nuevo"
      and CA.estado_pegado({"8": 1}, {"kg": {"8": None}, "validada_por": None}) == "nuevo")
check("pegar lo mismo = igual; distinto = reemplaza",
      CA.estado_pegado({"8": 5}, {"kg": {"8": 5.0}, "validada_por": None}) == "igual"
      and CA.estado_pegado({"8": 6}, {"kg": {"8": 5.0}, "validada_por": None}) == "reemplaza")
try:
    CA._exigir_editable(date(2026, 12, 9), {"validada_por": "j"}, HOY2)
    check("editar un validado se rechaza", False)
except P.ErrorPrograma as e:
    check("editar un validado se rechaza (reábrelo)", "reábrelo" in str(e))

# El periodo: 6 semanas alrededor de hoy, o un mes entero
H = date(2026, 12, 3)
check("sin nada: 6 semanas de lunes a domingo, dos atrás y tres adelante",
      P.rango(None, None, H) == (date(2026, 11, 16), date(2026, 12, 27)))
check("sin nada, un lunes: parte dos lunes antes", P.rango(None, None, date(2026, 11, 30))[0] == date(2026, 11, 16))
check("un mes entero", P.rango(None, None, H, "2026-12") == (date(2026, 12, 1), date(2026, 12, 31))
      and P.rango(None, None, H, "2027-02") == (date(2027, 2, 1), date(2027, 2, 28)))
check("desde una fecha, n semanas (Excel)", P.rango("2026-12-01", 2, H) == (date(2026, 12, 1), date(2026, 12, 14)))

# Ocupación
check("porcentaje", P.porcentaje(50, 100) == 50 and P.porcentaje(0, 0) is None and P.porcentaje(5, 0) == 999)
check("nivel ok / alto / lleno", P.nivel([10, 50], 85) == "ok" and P.nivel([86, 0], 85) == "alto"
      and P.nivel([101, None], 85) == "lleno")
# El 15-dic de la planilla: el grueso programado son 752 (18) + 767 y 9.690 (22-25) = 11.209.
fila = P.fila_dia(date(2026, 12, 15), kg7(16000, 12000, 16000, 10500, 22200, 16700, 8100),
                  kg7(8228, 1414, 4709, 10037, 752, 10457, 0), kg7(), 85)
check("15-dic de la planilla: libre 8 mm 7.772 y grueso 35.791",
      fila["libre"]["8"] == 7772 and fila["libre"]["g"] == 35791, fila["libre"])
check("15-dic: fino 45 % y grueso 24 %", fila["pct_fino"] == 45 and fila["pct_grueso"] == 24, fila)
check("15-dic: el detalle por grupo de la planta queda y el resumen va por fino y grueso",
      fila["prog7"]["22-25"] == 10457 and fila["libre_fino"] == 7772 + 10586 + 11291 + 463 and fila["libre_grueso"] == 35791)

# Cabe
fila["cargada"] = True
check("cabe si todos los grupos caben", P.cabe(fila, kg(7000, 0, 0, 0, 30000)))
check("no cabe si un grupo no cabe", not P.cabe(fila, kg(7000, 0, 0, 1000, 0)))
check("un pedido sin kilos no cabe", not P.cabe(fila, kg()))
fila["cargada"] = True
check("cabe en un día con capacidad", P.cabe(fila, kg(1)))

# Días hábiles
check("hábiles del 9 al 30-nov-2026 = 15", P.habiles_entre(date(2026, 11, 9), date(2026, 11, 30), frozenset()) == 15)
check("hábiles saltan el feriado", P.habiles_entre(date(2026, 12, 7), date(2026, 12, 9), FER) == 1)
check("fecha anterior = 0", P.habiles_entre(date(2026, 12, 9), date(2026, 12, 7), FER) == 0)

# Comparar fotos
D1, D2, HOY = date(2026, 12, 10), date(2026, 12, 11), date(2026, 12, 1)


def foto(fecha, k):
    return {"fecha": fecha, "kg": k, "obra": "OBRA", "descr": "LC S1", "cubicador": "Ana"}


A = {"AAA": foto(D1, kg(100)), "BBB": foto(D1, kg(0, 200)), "CCC": foto(D1, kg(g=300)),
     "DDD": foto(D1, kg(50)), "EEE": foto(D1, kg(10))}
B = {"AAA": foto(D1, kg(100.4)), "BBB": foto(D2, kg(0, 200)), "CCC": foto(D1, kg(g=350)),
     "DDD": foto(D2, kg(60)), "FFF": foto(D2, kg(5))}
cambios = {c["cc"]: c["tipo"] for c in C.comparar(A, B, HOY)}
check("el redondeo no es un cambio", "AAA" not in cambios)
check("fecha", cambios.get("BBB") == "fecha")
check("kilos", cambios.get("CCC") == "kilos")
check("fecha y kilos", cambios.get("DDD") == "fecha_kilos")
check("fuera (se desprogramó)", cambios.get("EEE") == "fuera")
check("nuevo", cambios.get("FFF") == "nuevo")
viejo = {"OLD": foto(date(2026, 11, 20), kg(5))}
check("lo que ya pasó no sale como fuera", C.comparar(viejo, {}, HOY) == [])
fs = C.foto_de_filas([("X1", D1, "O", "d", "c", 8, 10), ("X1", D1, "O", "d", "c", 22, 5), ("X2", D1, "O", "d", "c", 6, 9)])
check("la foto suma por grupo y deja fuera lo que no es C&D de la planilla",
      fs["X1"]["kg"] == kg(10, g=5) and "X2" not in fs, fs)

# Reportes
semanas = R.por_semana([dict(fila, fecha="2026-12-14"), dict(fila, fecha="2026-12-15")])
check("la semana suma sus días", len(semanas) == 1 and semanas[0]["semana"] == "2026-12-14"
      and semanas[0]["fino"] == 2 * (8228 + 1414 + 4709 + 10037), semanas)

print("\n%s" % ("TODO OK" if not fallos else "%d FALLOS" % fallos))
sys.exit(1 if fallos else 0)
