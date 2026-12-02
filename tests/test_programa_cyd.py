"""PROGRAMA C&D (2-dic, SPECS §18): las reglas que no se pueden perder.

  · el grupo de cada diámetro (fino por diámetro, grueso desde 18 mm);
  · el tipo de cada día (ajuste > feriado/domingo > sábado > hábil) y la capacidad con margen;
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
import armahub.programa_cyd_reportes as R  # noqa: E402

fallos = 0


def check(nombre, cond, detalle=""):
    global fallos
    print(("  OK  " if cond else "  XX  ") + nombre + (("  -- " + str(detalle)[:200]) if not cond else ""))
    if not cond:
        fallos += 1


def kg(k8=0, k10=0, k12=0, k16=0, g=0):
    return {"8": k8, "10": k10, "12": k12, "16": k16, "g": g}


print("TEST: Programa C&D")

# Grupos
check("8 a 16 mm van por diámetro", [P.grupo_de(d) for d in (8, 10, 12, 16)] == ["8", "10", "12", "16"])
check("18 mm y más es grueso", all(P.grupo_de(d) == "g" for d in (18, 22, 25, 28, 32, 36)))
check("un diámetro raro no entra", P.grupo_de(6) == "" and P.grupo_de(0) == "")

# Tipo de día y capacidad
FER = frozenset({date(2026, 12, 8)})
check("lunes hábil", P.tipo_del_dia(date(2026, 12, 7), FER, {}) == "habil")
check("feriado cerrado", P.tipo_del_dia(date(2026, 12, 8), FER, {}) == "cerrado")
check("sábado y domingo", P.tipo_del_dia(date(2026, 12, 5), FER, {}) == "sabado"
      and P.tipo_del_dia(date(2026, 12, 6), FER, {}) == "cerrado")
AJ = {date(2026, 12, 24): {"tipo": "reducido", "kg": {}}, date(2026, 12, 8): {"tipo": "habil", "kg": {}}}
check("el ajuste manda sobre el calendario (feriado trabajado, 24-dic reducido)",
      P.tipo_del_dia(date(2026, 12, 8), FER, AJ) == "habil" and P.tipo_del_dia(date(2026, 12, 24), FER, AJ) == "reducido")
PL = {"habil": kg(16000, 12000, 16000, 10500, 47000)}
check("capacidad sin margen = plantilla", P.capacidad("habil", PL, None, 0) == kg(16000, 12000, 16000, 10500, 47000))
check("margen de 10 % rebaja todo", P.capacidad("habil", PL, None, 10) == kg(14400, 10800, 14400, 9450, 42300))
check("día cerrado = 0", P.capacidad("cerrado", PL, None, 0) == kg())
check("día manual usa sus kilos", P.capacidad("manual", PL, {"tipo": "manual", "kg": kg(1, 2, 3, 4, 5)}, 0) == kg(1, 2, 3, 4, 5))

# Ocupación
check("porcentaje", P.porcentaje(50, 100) == 50 and P.porcentaje(0, 0) is None and P.porcentaje(5, 0) == 999)
check("nivel ok / alto / lleno", P.nivel([10, 50], 85) == "ok" and P.nivel([86, 0], 85) == "alto"
      and P.nivel([101, None], 85) == "lleno")
fila = P.fila_dia(date(2026, 12, 15), "habil", kg(16000, 12000, 16000, 10500, 47000),
                  kg(8228, 1414, 4709, 10037, 11209), kg(), 85)
check("15-dic de la planilla: libre 8 mm 7.772 y grueso 35.791",
      fila["libre"]["8"] == 7772 and fila["libre"]["g"] == 35791, fila["libre"])
check("15-dic: fino 45 % y grueso 24 %", fila["pct_fino"] == 45 and fila["pct_grueso"] == 24, fila)

# Cabe
check("cabe si todos los grupos caben", P.cabe(fila, kg(7000, 0, 0, 0, 30000)))
check("no cabe si un grupo no cabe", not P.cabe(fila, kg(7000, 0, 0, 1000, 0)))
check("un pedido sin kilos no cabe", not P.cabe(fila, kg()))
check("nunca un día cerrado", not P.cabe(dict(fila, tipo="cerrado"), kg(1)))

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
