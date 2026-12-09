"""
protocolo_detalle.py
--------------------
El tipo de criterio «detalle» del Protocolo de cubicación (9-dic, SPECS §5.3): un Detalle de armadura dibujado
(el hormigón por piezas y sus barras) donde se elige la figura de cada barra. Lo dibuja el componente común
static/js/shared/detalle_armadura.js; acá están las reglas: qué es un detalle válido en la base, qué es una
respuesta válida y la base v2, que cambia los croquis «Tipo 1-4» de Muros por los casos dibujados.

  El detalle (en la base): {vista, phi, rec, ventana, piezas, barras, sugeridos}. Medidas en cm, y hacia arriba.
      piezas     los rectángulos del hormigón [x0, y0, x1, y1]
      barras     {id, nombre, caja, rumbo h|v, lado 1|-1, remate ini|fin, ver?}: dónde va cada barra
      sugeridos  {id, texto, figuras {barra: código}, ajustes? {barra: {caja, lado}}}: las soluciones de la base
  La respuesta: {modo: 'sugerido', sugerido, figuras} (las figuras se copian de la base al guardar, para que la
  respuesta diga sola qué figura lleva cada barra: la auditoría la comparará con lo cubicado) o
  {modo: 'especial', figuras: {barra: código}} con una figura del catálogo para cada barra.

Los CASOS MÍNIMOS (usuario 9-dic: «estos mínimos siempre están») son obligatorios y no se quitan de la base: un
protocolo no se marca revisado ni se cierra mientras falte uno. Funciones puras: tests/test_protocolo.py.
"""

import copy
import json
import math
import os
import re
from typing import Optional

CASOS_MINIMOS = ("figuras_mh", "figuras_mh_l", "figuras_mh_t", "figuras_mv", "figuras_mv_excentrico",
                 "figuras_mv_concentrico")
VISTAS = ("planta", "elevacion")
MAX_PIEZAS, MAX_BARRAS, MAX_SUGERIDOS, LIMITE = 12, 8, 8, 2000
ARCHIVO = os.path.join(os.path.dirname(__file__), "data", "protocolo_detalles.json")

# De qué criterios de Muros de la base v1 salen los croquis que quedan como referencia de cada caso (en la base, no
# en el protocolo). Los mismos índices usa la migración 194.
REFERENCIAS_V1 = {"figuras_mh": ["mh_muro_simple"], "figuras_mh_l": ["mh_encuentro_l"],
                  "figuras_mh_t": ["mh_encuentro_t"],
                  "figuras_mv": ["mv_remate_superior", "mv_remate_inferior_perimetral", "mv_remate_inferior_interior"],
                  "figuras_mv_excentrico": ["muro_espesor_excentrico"],
                  "figuras_mv_concentrico": ["muro_espesor_concentrico"]}
# Las tablas de Losas se dibujan con su figura: traba de muro y soporte de losa (silla). Cada columna dice qué lados
# de la figura mide (la fila se dibuja con esas medidas); α y β quedan como dato de la fila.
FIGURAS_LOSAS = {"trabas_muro": "103B", "soportes_losa": "105A"}
LADOS_LOSAS = {"trabas_muro": {"b": ["B"]}, "soportes_losa": {"a": ["A", "E"], "b": ["B", "D"], "c": ["C"]}}
FECHAS_V1 = ("ciclos_subterraneo_entrega", "ciclos_torre_entrega")


def _slug(v) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(v or "").strip().lower()).strip("_")[:20]


def _txt(v, largo: int) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:largo]


def _num(v) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or abs(v) > LIMITE:
        return None
    return int(v) if v == int(v) else round(float(v), 2)


def rect(v) -> Optional[list]:
    """[x0, y0, x1, y1] con x0 < x1 e y0 < y1, en cm; None si no lo es."""
    if not isinstance(v, (list, tuple)) or len(v) != 4:
        return None
    r = [_num(x) for x in v]
    return r if None not in r and r[0] < r[2] and r[1] < r[3] else None


def codigo(v) -> str:
    """El código de una figura del catálogo («104B»), en mayúsculas; vacío si no parece un código."""
    v = str(v or "").strip().upper()
    return v if re.fullmatch(r"[A-Z0-9][A-Z0-9_\-]{0,19}", v) else ""


def _norm_barra(b: dict, ids: set, donde: str, errores: list) -> Optional[dict]:
    bid, caja = _slug(b.get("id")), rect(b.get("caja"))
    if not bid or bid in ids or not caja:
        errores.append(f"{donde}: cada barra necesita un id único y su caja.")
        return None
    ids.add(bid)
    out = {"id": bid, "nombre": _txt(b.get("nombre"), 60), "caja": caja, "rumbo": "v" if b.get("rumbo") == "v" else "h",
           "lado": -1 if b.get("lado") == -1 else 1, "remate": b.get("remate") if b.get("remate") in ("ini", "fin") else ""}
    if rect(b.get("ver")):
        out["ver"] = rect(b.get("ver"))
    return out


def _norm_ajustes(s: dict, ids: list) -> dict:
    out = {}
    for bid, a in (s.get("ajustes") or {}).items() if isinstance(s.get("ajustes"), dict) else []:
        if bid in ids and isinstance(a, dict):
            ajuste = {"caja": rect(a.get("caja"))} if rect(a.get("caja")) else {}
            if a.get("lado") in (1, -1):
                ajuste["lado"] = a["lado"]
            if ajuste:
                out[bid] = ajuste
    return out


def _norm_sugerido(s: dict, ids: list, usados: set, donde: str, errores: list) -> Optional[dict]:
    texto, figuras = _txt(s.get("texto"), 60), s.get("figuras") if isinstance(s.get("figuras"), dict) else {}
    limpias = {b: codigo(figuras.get(b)) for b in ids}
    sid = _slug(s.get("id")) or f"s{len(usados) + 1}"
    if not texto or sid in usados or not all(limpias.values()):
        errores.append(f"{donde}: cada sugerido necesita su texto y una figura para cada barra.")
        return None
    usados.add(sid)
    out = {"id": sid, "texto": texto, "figuras": limpias}
    if _norm_ajustes(s, ids):
        out["ajustes"] = _norm_ajustes(s, ids)
    return out


def _lista(d: dict, k: str, maximo: int) -> list:
    return [x for x in (d.get(k) or [])[:maximo] if isinstance(x, dict)] if isinstance(d.get(k), list) else []


def _norm_piezas(d: dict, donde: str, errores: list) -> list:
    piezas = [rect(p) for p in (d.get("piezas") or [])[:MAX_PIEZAS]] if isinstance(d.get("piezas"), list) else []
    if not piezas or None in piezas:
        errores.append(f"{donde}: el hormigón son rectángulos [x0, y0, x1, y1].")
    return [p for p in piezas if p]


def _medidas(d: dict) -> dict:
    """La vista, el diámetro y el recubrimiento del dibujo (fuera de rango, los de siempre)."""
    phi, rec = _num(d.get("phi")), _num(d.get("rec"))
    return {"vista": d.get("vista") if d.get("vista") in VISTAS else "planta", "phi": phi if phi and 6 <= phi <= 36 else 10,
            "rec": rec if rec and 1 <= rec <= 10 else 2.5}


def _norm_ventana(d: dict, donde: str, errores: list) -> list:
    if not rect(d.get("ventana")):
        errores.append(f"{donde}: falta la ventana del dibujo.")
    return rect(d.get("ventana")) or [0, 0, 100, 100]


def lados_de(columna: dict) -> dict:
    """{"lados": [...]} si la columna de una tabla mide lados de la figura del criterio (letras A a I), si no {}."""
    lados = columna.get("lados") if isinstance(columna.get("lados"), list) else []
    limpios = list(dict.fromkeys(L for L in (str(x).strip().upper() for x in lados[:9]) if re.fullmatch(r"[A-I]", L)))
    return {"lados": limpios} if limpios else {}


def norm_detalle(c: dict, donde: str, errores: list) -> dict:
    """El detalle de un criterio de la base, sólo con lo conocido. Anota en `errores` lo que falta."""
    d = c.get("detalle") if isinstance(c.get("detalle"), dict) else {}
    ventana, piezas = _norm_ventana(d, donde, errores), _norm_piezas(d, donde, errores)
    ids_usados, sug_usados = set(), set()
    barras = [x for x in (_norm_barra(b, ids_usados, donde, errores) for b in _lista(d, "barras", MAX_BARRAS)) if x]
    ids = [b["id"] for b in barras]
    sugeridos = [x for x in (_norm_sugerido(s, ids, sug_usados, donde, errores)
                             for s in _lista(d, "sugeridos", MAX_SUGERIDOS)) if x]
    if not barras or not sugeridos:
        errores.append(f"{donde}: el detalle necesita barras y al menos un sugerido.")
    return dict(_medidas(d), ventana=ventana, piezas=piezas, barras=barras, sugeridos=sugeridos)


def referencias(c: dict, clave_croquis) -> list:
    """Los croquis de referencia de un caso (los del Excel), validados como cualquier croquis."""
    return [k for k in (clave_croquis(x) for x in (c.get("referencias") or [])[:12]) if k] \
        if isinstance(c.get("referencias"), list) else []


def obligatorio(c: dict, clave: str) -> bool:
    return bool(c.get("obligatorio")) or clave in CASOS_MINIMOS


# ══════ La respuesta ══════

def _sugerido(det: dict, sid) -> Optional[dict]:
    return next((s for s in det.get("sugeridos", []) if s["id"] == sid), None)


def _limpiar_sugerido(det: dict, valor: dict) -> tuple:
    s = _sugerido(det, valor.get("sugerido"))
    if not s:
        return None, "solución desconocida"
    return {"modo": "sugerido", "sugerido": s["id"], "figuras": dict(s["figuras"])}, None


def _limpiar_especial(det: dict, valor: dict) -> tuple:
    figuras = valor.get("figuras") if isinstance(valor.get("figuras"), dict) else {}
    limpias = {b["id"]: codigo(figuras.get(b["id"])) for b in det.get("barras", [])}
    if not limpias or not all(limpias.values()):
        return None, "falta la figura de una barra"
    return {"modo": "especial", "figuras": limpias}, None


_MODOS = {"sugerido": _limpiar_sugerido, "especial": _limpiar_especial}


def limpiar(c: dict, valor) -> tuple:
    """(respuesta limpia, error) de un criterio de tipo detalle."""
    modo = valor.get("modo") if isinstance(valor, dict) else None
    if modo not in _MODOS:
        return None, "se elige una solución o «Especial»"
    return _MODOS[modo](c.get("detalle") or {}, valor)


def en_texto(c: dict, valor) -> str:
    """«2 × 104B» o «Especial: 1 104B · 2 105B»."""
    if valor.get("modo") == "sugerido":
        return (_sugerido(c.get("detalle") or {}, valor.get("sugerido")) or {}).get("texto", "")
    barras = (c.get("detalle") or {}).get("barras", [])
    return "Especial: " + " · ".join(f"{i} {valor['figuras'].get(b['id'], '—')}" for i, b in enumerate(barras, 1))


def figuras_de(c: dict) -> set:
    """Los códigos que usan los sugeridos del detalle."""
    return {f for s in (c.get("detalle") or {}).get("sugeridos", []) for f in s["figuras"].values()}


def figuras_de_respuestas(criterios: dict, respuestas: dict) -> list:
    """Los códigos elegidos en «Especial» (tienen que existir en el catálogo)."""
    out = set()
    for clave, r in (respuestas or {}).items():
        v = isinstance(r, dict) and r.get("valor")
        if (criterios.get(clave) or {}).get("tipo") == "detalle" and isinstance(v, dict) and v.get("modo") == "especial":
            out |= {x for x in (v.get("figuras") or {}).values() if codigo(x)}
    return sorted(codigo(x) for x in out)


def faltan_obligatorios(contenido, respuestas) -> list:
    """Los textos de los criterios obligatorios sin responder."""
    respuestas = respuestas or {}
    return [c["texto"] for s in (contenido or {}).get("secciones", []) for c in s.get("criterios", [])
            if c.get("obligatorio") and (respuestas.get(c["clave"]) or {}).get("valor") is None]


def minimos_quitados(antes, despues) -> list:
    """Los casos mínimos que estaban en la base y ya no están."""
    def claves(cont):
        return {c.get("clave") for s in (cont or {}).get("secciones", []) for c in s.get("criterios", [])}
    return [k for k in CASOS_MINIMOS if k in claves(antes) and k not in claves(despues)]


# ══════ La base v2 ══════

def casos() -> list:
    """Los casos mínimos dibujados (data/protocolo_detalles.json)."""
    with open(ARCHIVO, encoding="utf-8") as f:
        return json.load(f)["casos"]


def _croquis_de(criterios: list, claves: list) -> list:
    por_clave = {c.get("clave"): c for c in criterios}
    return [o["croquis"] for k in claves for o in (por_clave.get(k) or {}).get("opciones", []) if o.get("croquis")]


def _seccion(contenido: dict, titulo: str) -> Optional[dict]:
    return next((s for s in contenido.get("secciones", []) if s.get("titulo") == titulo), None)


def base_v2(contenido: dict, casos_listos: list) -> dict:
    """La base v1 con los cambios del 9-dic: en Muros, los casos dibujados (`casos_listos`, ya normalizados) en lugar
    de los croquis «Tipo 1-4» (que quedan como referencia de cada caso) y los ángulos α y β al final; las fechas de
    entrega, de tipo fecha; y las tablas de trabas y soportes de Losas, con su figura."""
    nuevo = copy.deepcopy(contenido)
    muros = _seccion(nuevo, "Muros")
    viejos = muros["criterios"]
    angulos = [c for c in viejos if c.get("clave") in ("mh_gancho_alfa", "mh_gancho_beta")]
    muros["criterios"] = [dict(caso, referencias=_croquis_de(viejos, REFERENCIAS_V1[caso["clave"]]))
                          for caso in casos_listos] + angulos
    for c in _seccion(nuevo, "Datos de la obra")["criterios"]:
        if c.get("clave") in FECHAS_V1:
            c["tipo"] = "fecha"
    for c in _seccion(nuevo, "Losas")["criterios"]:
        if c.get("clave") in FIGURAS_LOSAS:
            c["figura"] = FIGURAS_LOSAS[c["clave"]]
            for k in c["columnas"]:
                k.update({"lados": LADOS_LOSAS[c["clave"]][k["id"]]} if k["id"] in LADOS_LOSAS[c["clave"]] else {})
    return nuevo
