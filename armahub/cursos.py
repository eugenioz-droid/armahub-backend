# -*- coding: utf-8 -*-
"""
CURSOS (28-nov, SPECS §17) — la lógica. Sin rutas ni fastapi: las rutas están en cursos_api.py.

EL CONTENIDO VIVE EN ARCHIVOS (armahub/contenido_cursos/*.json, uno por curso), versionados en el
repo: un curso nuevo es un archivo nuevo, sin migración. Se leen una vez y se validan; un curso
mal armado no se muestra (y queda en el registro por qué). Lo de cada persona (láminas vistas e
intentos de evaluación) va en la base: curso_vista y curso_intento (migración 187).

Un curso (28-nov tarde: un curso de verdad, no un glosario): objetivo, a quién va dirigido y
bibliografía; materias (unidades) con sus objetivos → láminas (una idea por lámina: título, una
explicación breve, un esquema, términos con su definición, tabla o puntos, un ejemplo y la
clave), y evaluaciones de práctica. Una evaluación tiene sus preguntas (cada una dice qué lámina
repasar), o «mezcla: n» (un repaso que sortea n preguntas de todo el curso cada vez).

LAS RESPUESTAS CORRECTAS NO VIAJAN A LA PANTALLA antes de rendir: se quitan del contenido que se
entrega y el servidor corrige.
"""
import copy
import json
import logging
import os

log = logging.getLogger("armahub.cursos")
CARPETA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "contenido_cursos")
# Los esquemas de las láminas: static/images/cursos/<curso>/<archivo> (se sirven en /static/...).
IMAGENES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "images", "cursos")
_cache = {"cursos": None}


class ErrorCurso(Exception):
    """Lo que la persona puede corregir (400)."""


# ---------------------------------------------------------------------------
# Leer y validar el contenido (puro)
# ---------------------------------------------------------------------------
def _ids(curso: dict) -> list:
    ids = [m["id"] for m in curso.get("materias", [])]
    ids += [l["id"] for m in curso.get("materias", []) for l in m.get("laminas", [])]
    ids += [e["id"] for e in curso.get("evaluaciones", [])]
    ids += [p["id"] for e in curso.get("evaluaciones", []) for p in e.get("preguntas", [])]
    return ids


def _problemas_pregunta(p: dict, laminas: set) -> list:
    out = []
    if len(p.get("opciones") or []) < 2:
        out.append("%s: menos de dos alternativas" % p.get("id"))
    if not isinstance(p.get("correcta"), int) or not 0 <= p["correcta"] < len(p.get("opciones") or []):
        out.append("%s: la respuesta correcta no es una de las alternativas" % p.get("id"))
    if p.get("lamina") and p["lamina"] not in laminas:
        out.append("%s: la lámina %s no existe" % (p.get("id"), p["lamina"]))
    return out


def _problemas_evaluacion(e: dict, materias: set, laminas: set) -> list:
    out = []
    if e.get("materia") and e["materia"] not in materias:
        out.append("%s: la materia %s no existe" % (e["id"], e["materia"]))
    if not e.get("preguntas") and not e.get("mezcla"):
        out.append("%s: sin preguntas" % e["id"])
    for p in e.get("preguntas", []):
        out += _problemas_pregunta(p, laminas)
    return out


def _problemas_figuras(curso: dict) -> list:
    """Cada esquema nombrado en una lámina existe en static/images/cursos/<curso>/."""
    out = []
    for m in curso.get("materias", []):
        for l in m.get("laminas", []):
            archivo = (l.get("figura") or {}).get("archivo")
            if "figura" in l and not (archivo and os.path.isfile(os.path.join(IMAGENES, str(curso.get("id")), archivo))):
                out.append("%s: falta la figura %s" % (l.get("id"), archivo))
    return out


def _problemas_fuentes(curso: dict) -> list:
    """Cada fuente que cita una lámina está en la bibliografía del curso (usuario 28-nov: se citan
    todas las fuentes; no se toma conocimiento sin atribuirlo)."""
    biblio = {b.get("id") for b in curso.get("bibliografia", []) if isinstance(b, dict)}
    return ["%s: la fuente %s no está en la bibliografía" % (l.get("id"), f)
            for m in curso.get("materias", []) for l in m.get("laminas", []) for f in l.get("fuentes", []) if f not in biblio]


def _problemas_ejercicios(curso: dict) -> list:
    """Un ejercicio de redacción trae su consigna, la respuesta modelo y con qué revisarla."""
    return ["%s: el ejercicio no trae consigna, respuesta modelo y criterios" % l.get("id")
            for m in curso.get("materias", []) for l in m.get("laminas", [])
            if "ejercicio" in l and not all((l["ejercicio"] or {}).get(k) for k in ("consigna", "modelo", "criterios"))]


def problemas(curso: dict) -> list:
    """Lo que está mal armado en un curso (vacío si está bien)."""
    out = ["falta «%s»" % campo for campo in ("id", "titulo", "materias") if not curso.get(campo)]
    ids = _ids(curso)
    out += ["id repetido: %s" % i for i in sorted({i for i in ids if ids.count(i) > 1})]
    out += ["la materia %s no tiene láminas" % m["id"] for m in curso.get("materias", []) if not m.get("laminas")]
    out += _problemas_figuras(curso)
    out += _problemas_fuentes(curso)
    out += _problemas_ejercicios(curso)
    materias = {m["id"] for m in curso.get("materias", [])}
    laminas = {l["id"] for m in curso.get("materias", []) for l in m.get("laminas", [])}
    for e in curso.get("evaluaciones", []):
        out += _problemas_evaluacion(e, materias, laminas)
    return out


def cargar(carpeta: str = CARPETA) -> list:
    """Los cursos de la carpeta que están bien armados, en su orden."""
    cursos = []
    for nombre in sorted(os.listdir(carpeta)) if os.path.isdir(carpeta) else []:
        if not nombre.endswith(".json"):
            continue
        try:
            c = json.load(open(os.path.join(carpeta, nombre), encoding="utf-8"))
        except ValueError as e:
            log.error("Cursos: %s no es un JSON válido (%s)", nombre, e)
            continue
        malos = problemas(c)
        if malos:
            log.error("Cursos: %s no se muestra: %s", nombre, "; ".join(malos[:5]))
            continue
        cursos.append(c)
    return sorted(cursos, key=lambda c: (c.get("orden", 999), c["titulo"]))


def todos() -> list:
    if _cache["cursos"] is None:
        _cache["cursos"] = cargar()
    return _cache["cursos"]


def uno(curso_id: str) -> dict:
    c = next((x for x in todos() if x["id"] == curso_id), None)
    if not c:
        raise ErrorCurso("Ese curso no existe.")
    return c


def laminas_de(curso: dict) -> list:
    return [l["id"] for m in curso["materias"] for l in m["laminas"]]


def todas_las_preguntas(curso: dict) -> dict:
    return {p["id"]: p for e in curso.get("evaluaciones", []) for p in e.get("preguntas", [])}


def sin_respuestas(curso: dict) -> dict:
    """El curso como se entrega a la pantalla: sin la respuesta correcta ni la explicación."""
    c = copy.deepcopy(curso)
    for e in c.get("evaluaciones", []):
        for p in e.get("preguntas", []):
            p.pop("correcta", None)
            p.pop("explicacion", None)
    return c


# ---------------------------------------------------------------------------
# Corregir (puro)
# ---------------------------------------------------------------------------
def _preguntas_rendibles(curso: dict, ev: dict, respuestas: dict) -> dict:
    """Las preguntas que corresponden a lo respondido: las de la evaluación (todas), o en un
    repaso, las que la pantalla sorteó (tantas como pide, todas del curso)."""
    if ev.get("mezcla"):
        pool = todas_las_preguntas(curso)
        if len(respuestas) != ev["mezcla"] or any(k not in pool for k in respuestas):
            raise ErrorCurso("El repaso no calza con las preguntas del curso. Vuelve a empezarlo.")
        return {k: pool[k] for k in respuestas}
    propias = {p["id"]: p for p in ev["preguntas"]}
    if set(respuestas) != set(propias):
        raise ErrorCurso("Responde todas las preguntas antes de revisar.")
    return propias


def corregir(curso: dict, ev_id: str, respuestas: dict) -> dict:
    """{correctas, total, pct, detalle: [{id, elegida, correcta, ok, explicacion, lamina}]} (la lámina
    es la que conviene repasar)."""
    ev = next((e for e in curso.get("evaluaciones", []) if e["id"] == ev_id), None)
    if not ev:
        raise ErrorCurso("Esa evaluación no existe.")
    try:
        respuestas = {str(k): int(v) for k, v in (respuestas or {}).items()}
    except (TypeError, ValueError):
        raise ErrorCurso("Respuestas no válidas.")
    preguntas = _preguntas_rendibles(curso, ev, respuestas)
    detalle = [{"id": k, "elegida": respuestas[k], "correcta": p["correcta"], "ok": respuestas[k] == p["correcta"],
                "explicacion": p.get("explicacion", ""), "lamina": p.get("lamina")} for k, p in preguntas.items()]
    bien = sum(1 for d in detalle if d["ok"])
    return {"correctas": bien, "total": len(detalle), "pct": round(100 * bien / len(detalle)) if detalle else 0,
            "detalle": detalle}


# ---------------------------------------------------------------------------
# Lo de cada persona (base)
# ---------------------------------------------------------------------------
def _email(e: str) -> str:
    return (e or "").strip().lower()


def vistas(cur, email: str) -> dict:
    """{curso: {lámina, …}} de una persona."""
    cur.execute("SELECT curso, lamina FROM curso_vista WHERE email = %s", (_email(email),))
    out = {}
    for curso, lamina in cur.fetchall():
        out.setdefault(curso, set()).add(lamina)
    return out


def marcar_vista(cur, email: str, curso_id: str, lamina_id: str):
    if lamina_id not in laminas_de(uno(curso_id)):
        raise ErrorCurso("Esa lámina no es de este curso.")
    cur.execute("""INSERT INTO curso_vista (email, curso, lamina) VALUES (%s, %s, %s)
                   ON CONFLICT (email, curso, lamina) DO NOTHING""", (_email(email), curso_id, lamina_id))


def intentos(cur, email: str) -> dict:
    """{curso: {evaluación: {n, ultimo, mejor, ultimo_el}}} (en %) de una persona."""
    cur.execute("""SELECT curso, evaluacion, COUNT(*), MAX(ROUND(100.0 * correctas / NULLIF(total, 0))),
                          (ARRAY_AGG(ROUND(100.0 * correctas / NULLIF(total, 0)) ORDER BY creado_el DESC, id DESC))[1],
                          MAX(creado_el)
                     FROM curso_intento WHERE email = %s GROUP BY curso, evaluacion""", (_email(email),))
    out = {}
    for curso, ev, n, mejor, ultimo, cuando in cur.fetchall():
        out.setdefault(curso, {})[ev] = {"n": n, "mejor": int(mejor or 0), "ultimo": int(ultimo or 0),
                                         "ultimo_el": cuando.isoformat() if cuando else None}
    return out


def rendir(cur, email: str, curso_id: str, ev_id: str, respuestas: dict) -> dict:
    """Corrige y guarda el intento."""
    curso = uno(curso_id)
    r = corregir(curso, ev_id, respuestas)
    cur.execute("""INSERT INTO curso_intento (email, curso, evaluacion, version, correctas, total, respuestas)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (_email(email), curso_id, ev_id, curso.get("version"), r["correctas"], r["total"],
                 json.dumps({d["id"]: d["elegida"] for d in r["detalle"]})))
    return r


# ---------------------------------------------------------------------------
# Lo que pide la pantalla
# ---------------------------------------------------------------------------
def resumen(curso: dict, vistas_curso: set, intentos_curso: dict) -> dict:
    """Una fila del catálogo: el curso y el avance de la persona."""
    laminas = laminas_de(curso)
    vistas_n = len(set(laminas) & (vistas_curso or set()))
    mejores = [i["mejor"] for i in (intentos_curso or {}).values()]
    return {"id": curso["id"], "orden": curso.get("orden"), "titulo": curso["titulo"], "area": curso.get("area"),
            "resumen": curso.get("resumen"), "minutos": curso.get("minutos"), "materias": len(curso["materias"]),
            "laminas": len(laminas), "evaluaciones": len(curso.get("evaluaciones", [])),
            "vistas": vistas_n, "avance": round(100 * vistas_n / len(laminas)) if laminas else 0,
            "rendidas": len(intentos_curso or {}), "mejor": round(sum(mejores) / len(mejores)) if mejores else None}


def catalogo(cur, email: str) -> list:
    v, i = vistas(cur, email), intentos(cur, email)
    return [resumen(c, v.get(c["id"]), i.get(c["id"])) for c in todos()]


def detalle(cur, email: str, curso_id: str) -> dict:
    """El curso para estudiarlo (sin respuestas), con lo visto y lo rendido por la persona."""
    c = uno(curso_id)
    return {"curso": sin_respuestas(c), "vistas": sorted(vistas(cur, email).get(curso_id, set())),
            "intentos": intentos(cur, email).get(curso_id, {})}


# ---------------------------------------------------------------------------
# Seguimiento (sólo admin, 30-nov): quién avanzó cuánto en cada curso.
# ---------------------------------------------------------------------------
def _vistas_por_persona(cur) -> dict:
    """{(email, curso): (láminas vistas, última vez)}."""
    cur.execute("SELECT email, curso, lamina, visto_el FROM curso_vista")
    out = {}
    for email, curso, lamina, cuando in cur.fetchall():
        vistas_, ultima = out.get((email, curso), (set(), None))
        vistas_.add(lamina)
        out[(email, curso)] = (vistas_, max(ultima, cuando) if ultima and cuando else (ultima or cuando))
    return out


def _intentos_por_persona(cur) -> dict:
    """{(email, curso): ({evaluación: mejor %}, último intento)}."""
    cur.execute("""SELECT email, curso, evaluacion, MAX(ROUND(100.0 * correctas / NULLIF(total, 0))), MAX(creado_el)
                     FROM curso_intento GROUP BY email, curso, evaluacion""")
    out = {}
    for email, curso, ev, mejor, cuando in cur.fetchall():
        mejores, ultimo = out.get((email, curso), ({}, None))
        mejores[ev] = int(mejor or 0)
        out[(email, curso)] = (mejores, max(ultimo, cuando) if ultimo and cuando else (ultimo or cuando))
    return out


def _nombres(cur) -> dict:
    cur.execute("SELECT LOWER(email), nombre, apellido FROM users")
    return {e: " ".join(x for x in (n, a) if x) or e for e, n, a in cur.fetchall()}


def _fila_seguimiento(email, curso, nombres, vistas_, intentos_):
    laminas = laminas_de(curso)
    vistas_curso, ultima_vista = vistas_.get((email, curso["id"]), (set(), None))
    mejores, ultimo_intento = intentos_.get((email, curso["id"]), ({}, None))
    vistas_n = len(set(laminas) & vistas_curso)
    fechas = [f for f in (ultima_vista, ultimo_intento) if f]
    return {"email": email, "persona": nombres.get(email, email), "curso": curso["id"], "titulo": curso["titulo"],
            "laminas": len(laminas), "vistas": vistas_n,
            "avance": round(100 * vistas_n / len(laminas)) if laminas else 0,
            "evaluaciones": len(curso.get("evaluaciones", [])), "rendidas": len(mejores),
            "mejor": round(sum(mejores.values()) / len(mejores)) if mejores else None,
            "ultima": max(fechas).isoformat() if fechas else None}


def seguimiento(cur) -> list:
    """Una fila por persona y curso que haya empezado, la actividad más reciente primero."""
    vistas_, intentos_, nombres = _vistas_por_persona(cur), _intentos_por_persona(cur), _nombres(cur)
    cursos_ = {c["id"]: c for c in todos()}
    claves = {k for k in list(vistas_) + list(intentos_) if k[1] in cursos_}
    filas = [_fila_seguimiento(e, cursos_[c], nombres, vistas_, intentos_) for e, c in claves]
    return sorted(filas, key=lambda f: f["ultima"] or "", reverse=True)
