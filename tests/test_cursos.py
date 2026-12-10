# -*- coding: utf-8 -*-
"""CURSOS (28-nov, SPECS §17) — el contenido y la lógica.

Lo que se congela:
  · TODO curso de armahub/contenido_cursos está bien armado: ids únicos, unidades con láminas,
    preguntas con su respuesta dentro de las alternativas y la lámina que conviene repasar, y
    cada esquema existe;
  · TODO curso es un curso y no un glosario (usuario 28-nov tarde): objetivo, bibliografía,
    unidades con objetivos, y cada lámina explica (texto breve) antes de listar términos;
    láminas cortas (una idea: a lo más 8 términos); la correcta repartida entre las posiciones
    y que no sea casi siempre la alternativa más larga (que no se adivine);
  · lo que va a la pantalla no trae las respuestas;
  · la corrección: todas las preguntas respondidas; el repaso acepta tantas preguntas del curso
    como pide, y nada de fuera; cada respuesta dice qué lámina repasar;
  · el avance de una persona.

Correr con: python tests/test_cursos.py
"""
import collections
import copy
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("JWT_SECRET", "test-local-secret-que-no-vale-en-produccion")

fallos = 0


def check(nombre, cond):
    global fallos
    print(("  OK  " if cond else "  XX  ") + nombre)
    if not cond:
        fallos += 1


from armahub import cursos as C  # noqa: E402


def laminas_de_todo(c):
    return [l for m in c["materias"] for l in m["laminas"]]


def la_mas_larga(p):
    largos = [len(o) for o in p["opciones"]]
    return largos.count(max(largos)) == 1 and largos[p["correcta"]] == max(largos)


print("El contenido de todos los cursos")
archivos = [f for f in os.listdir(C.CARPETA) if f.endswith(".json")]
todos = C.cargar()
check("todos los archivos de cursos se cargan (ninguno queda fuera por mal armado)", len(todos) == len(archivos) > 0)
for c in todos:
    preguntas = C.todas_las_preguntas(c)
    laminas = laminas_de_todo(c)
    check("%s: sin problemas de armado (ids, respuestas, láminas y esquemas)" % c["id"], C.problemas(c) == [])
    check("%s: tiene objetivo, a quién va dirigido y bibliografía" % c["id"],
          bool(c.get("objetivo") and c.get("dirigido") and c.get("bibliografia")))
    check("%s: cada unidad tiene sus objetivos" % c["id"], all(m.get("objetivos") for m in c["materias"]))
    citadas = {f for l in laminas for f in l.get("fuentes", [])}
    check("%s: cada lámina cita sus fuentes, y toda la bibliografía se cita en alguna lámina" % c["id"],
          all(l.get("fuentes") for l in laminas) and citadas == {b["id"] for b in c["bibliografia"]})
    check("%s: cada lámina explica (texto de 1 a 3 párrafos breves)" % c["id"],
          all(1 <= len(l.get("texto") or []) <= 3 and all(len(p) <= 450 for p in l["texto"]) for l in laminas))
    check("%s: una idea por lámina (a lo más 8 términos o 12 filas de tabla)" % c["id"],
          all(len(l.get("items", [])) <= 8 and len((l.get("tabla") or {}).get("filas", [])) <= 12 for l in laminas))
    pos = collections.Counter(p["correcta"] for p in preguntas.values())
    check("%s: la correcta repartida entre las alternativas (ninguna posición con más de un tercio)" % c["id"],
          not preguntas or max(pos.values()) <= len(preguntas) / 3)
    check("%s: la correcta no es casi siempre la más larga (a lo más un tercio)" % c["id"],
          sum(1 for p in preguntas.values() if la_mas_larga(p)) <= len(preguntas) / 3)
    check("%s: cada pregunta con su explicación y la lámina que conviene repasar" % c["id"],
          all(p.get("explicacion") and p.get("lamina") for p in preguntas.values()))
    check("%s: el repaso no pide más preguntas de las que hay" % c["id"],
          all(e.get("mezcla", 0) <= len(preguntas) for e in c.get("evaluaciones", [])))
    figuras = [l["figura"] for l in laminas if l.get("figura")]
    check("%s: cada esquema con su pie" % c["id"], all(f.get("pie") for f in figuras))
    # Esquemas (SVG) y capturas de pantalla (WebP o PNG, SPECS §17.1.6): nada más.
    check("%s: cada figura es un esquema SVG o una captura WebP/PNG" % c["id"],
          all(f["archivo"].lower().endswith((".svg", ".webp", ".png")) for f in figuras))
    capturas = [os.path.join(C.IMAGENES, c["id"], f["archivo"]) for f in figuras if not f["archivo"].lower().endswith(".svg")]
    check("%s: cada captura pesa a lo más 300 KB" % c["id"], all(os.path.getsize(p) <= 300 * 1024 for p in capturas))
    svgs = [open(os.path.join(C.IMAGENES, c["id"], f["archivo"]), encoding="utf-8").read() for f in figuras
            if f["archivo"].lower().endswith(".svg")]
    check("%s: cada esquema sigue la guía (SPECS §17.1.6): accesible, 760 de ancho, Arial, sin imágenes ni enlaces de fuera"
          % c["id"], all('role="img"' in s and "aria-label=" in s and 'viewBox="0 0 760 ' in s and "Arial" in s
                         and "<image" not in s and "@import" not in s and not re.search(r'href="https?:', s) for s in svgs))
    check("%s: ninguna letra bajo 11,5 px en los esquemas" % c["id"],
          all(float(t) >= 11.5 for s in svgs for t in re.findall(r"font-size:\s*([\d.]+)px", s)))

print("Lo que detecta la validación")
malo = {"id": "x", "titulo": "X", "materias": [{"id": "m1", "laminas": []}],
        "evaluaciones": [{"id": "e1", "materia": "m9", "preguntas": [{"id": "p1", "opciones": ["a"], "correcta": 3}]},
                         {"id": "e1"}]}
pr = C.problemas(malo)
check("materia sin láminas, materia inexistente, alternativas y respuesta fuera de rango, id repetido",
      any("no tiene láminas" in x for x in pr) and any("m9" in x for x in pr) and any("menos de dos" in x for x in pr)
      and any("correcta no es" in x for x in pr) and any("repetido: e1" in x for x in pr))
curso = next(c for c in todos if c["id"] == "bim-hormigon-armado")
roto = copy.deepcopy(curso)
roto["materias"][0]["laminas"][0]["figura"]["archivo"] = "no-existe.svg"
roto["evaluaciones"][0]["preguntas"][0]["lamina"] = "m9-l9"
roto["materias"][0]["laminas"][1]["fuentes"] = ["inventada"]
pr = C.problemas(roto)
check("un esquema que no existe, una pregunta que apunta a una lámina inexistente y una fuente fuera de la bibliografía",
      any("falta la figura no-existe.svg" in x for x in pr) and any("m9-l9" in x for x in pr)
      and any("la fuente inventada no está en la bibliografía" in x for x in pr))
roto["materias"][0]["laminas"][1]["ejercicio"] = {"consigna": "Redacte…", "criterios": ["algo"]}
check("un ejercicio de redacción sin respuesta modelo", any("el ejercicio no trae" in x for x in C.problemas(roto)))

print("Lo que va a la pantalla")
s = C.sin_respuestas(curso)
check("sin la respuesta ni la explicación", all("correcta" not in p and "explicacion" not in p
                                                for e in s["evaluaciones"] for p in e.get("preguntas", [])))
check("...y el original queda intacto", all("correcta" in p for p in C.todas_las_preguntas(curso).values()))

print("Corregir")
e1 = next(e for e in curso["evaluaciones"] if e["id"] == "e1")
bien = {p["id"]: p["correcta"] for p in e1["preguntas"]}
r = C.corregir(curso, "e1", bien)
check("todo bien: 100 %", (r["correctas"], r["total"], r["pct"]) == (len(bien), len(bien), 100))
una_mal = dict(bien, **{e1["preguntas"][0]["id"]: (e1["preguntas"][0]["correcta"] + 1) % 4})
r = C.corregir(curso, "e1", una_mal)
d0 = next(d for d in r["detalle"] if d["id"] == e1["preguntas"][0]["id"])
check("una mal: la marca, con la correcta, la explicación y la lámina que conviene repasar",
      r["correctas"] == len(bien) - 1 and not d0["ok"] and d0["correcta"] == e1["preguntas"][0]["correcta"]
      and d0["explicacion"] and d0["lamina"] == e1["preguntas"][0]["lamina"])
for nombre, resp in (("sin responder todas", dict(list(bien.items())[:2])), ("una pregunta de otra evaluación", dict(bien, **{"e2-p1": 0}))):
    try:
        C.corregir(curso, "e1", resp)
        check("rechaza " + nombre, False)
    except C.ErrorCurso:
        check("rechaza " + nombre, True)
pool = C.todas_las_preguntas(curso)
quince = {k: pool[k]["correcta"] for k in list(pool)[:15]}
check("el repaso: 15 preguntas cualesquiera del curso", C.corregir(curso, "final", quince)["total"] == 15)
for nombre, resp in (("un repaso con 14", dict(list(quince.items())[:14])), ("un repaso con una pregunta inventada",
                                                                                dict(list(quince.items())[:14], zz=0))):
    try:
        C.corregir(curso, "final", resp)
        check("rechaza " + nombre, False)
    except C.ErrorCurso:
        check("rechaza " + nombre, True)

print("El avance")
ls = C.laminas_de(curso)
res = C.resumen(curso, set(ls[:13]), {"e1": {"mejor": 80}, "e2": {"mejor": 60}})
check("láminas vistas en %, evaluaciones rendidas y el promedio de los mejores",
      res["vistas"] == 13 and res["avance"] == round(100 * 13 / len(ls)) and res["rendidas"] == 2 and res["mejor"] == 70)
check("sin nada: 0 % y sin promedio", C.resumen(curso, set(), {})["avance"] == 0 and C.resumen(curso, None, None)["mejor"] is None)


class Cursor:
    def __init__(self):
        self.sql = None

    def execute(self, sql, params=None):
        self.sql, self.params = sql, params


cur = Cursor()
C.marcar_vista(cur, "Ana@Armacero.cl", "bim-hormigon-armado", ls[0])
check("marcar una lámina vista: con el correo en minúsculas", cur.params == ("ana@armacero.cl", "bim-hormigon-armado", ls[0]))
try:
    C.marcar_vista(Cursor(), "a@b", "bim-hormigon-armado", "inventada")
    check("una lámina que no es del curso: no", False)
except C.ErrorCurso:
    check("una lámina que no es del curso: no", True)

print("\nFALLOS: %d" % fallos if fallos else "\nTODO OK")
sys.exit(1 if fallos else 0)
