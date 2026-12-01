"""
asistente.py — ASISTENTE IA DE ENFIERRADO (SPECS_ARMAHUB.md §12) · Fase F1.

Chat del Template Editor que arma la RECETA de un muro conversando. El modelo
NUNCA genera geometría (§12.2.1): llena una ficha simple de muro (tool use
forzado por schema) y ESTE módulo construye la receta determinísticamente con
el patrón canónico verificado por tests/test_muro_orientaciones.js (d).

  POST /asistente/chat
    body:  { historial: [{rol:'user'|'asistente', texto}],   ← incluye el último
             receta_actual: dict|null,                          mensaje del usuario
             elemento: 'muro', obra: str|null }
    resp:  { texto, receta|null, resumen: [{seccion,label,valor,origen}]|null }

Decisiones §12 que este archivo implementa:
  · Respuesta EN BLOQUE (opción A, decisión 14) — sin streaming.
  · Historial completo viaja del cliente en cada POST (sin tabla en BD).
  · La salida pasa por modelador._validar_receta; si falla, UN reintento con el
    error como feedback; si vuelve a fallar, texto sin receta.
  · Unidades: cm / φ mm — fijadas en el system prompt.
  · Permiso: el MISMO del Template Editor (_check_permiso_templates).
  · Sin crédito → mensaje claro «avisa al administrador» (decisión 9).
  · Modelo: Sonnet (decisión 12) — override con env ASISTENTE_MODEL.
  · Conocimiento (§12.8 capa 1): armahub/data/conocimiento_asistente.md,
    catalogado por elemento; se inyecta GENERAL + la sección del elemento.

La API key vive en env ANTHROPIC_API_KEY (Render); el navegador nunca habla
directo con Anthropic. `import anthropic` es LAZY: si la librería falta, la app
arranca igual y el endpoint contesta 503 con el motivo.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional, List
from datetime import date
import os, json, logging, math

from .db import get_conn
from .auth import get_current_user

log = logging.getLogger("armahub")
router = APIRouter()

ASISTENTE_MODEL = os.getenv("ASISTENTE_MODEL", "claude-sonnet-5")

# Freno de loops (auditoría 30-ago): tope simple de llamadas por usuario y día.
# En memoria a propósito — el daño real lo acota el tope de crédito de la cuenta;
# esto solo corta un frontend con un bucle pegado. Se reinicia con cada deploy.
_MAX_LLAMADAS_DIA = 200
_llamadas: dict = {}


# ---------------------------------------------------------------------------
# CONOCIMIENTO (§12.8 capa 1) — data editable, catalogada por elemento
# ---------------------------------------------------------------------------
_CONOCIMIENTO_PATH = os.path.join(os.path.dirname(__file__), "data",
                                  "conocimiento_asistente.md")


def _conocimiento(elemento: str) -> str:
    """Sección GENERAL + la del elemento. Si el archivo falta, string vacío
    (el asistente funciona igual, solo menos afinado)."""
    try:
        with open(_CONOCIMIENTO_PATH, encoding="utf-8") as f:
            texto = f.read()
    except OSError:
        return ""
    # GENERAL y FIGURAS valen para todos los elementos; el resto de las secciones
    # son del elemento que se esta armando (catalogado por elemento, SPECS 12.8).
    partes, quedarse = [], False
    for linea in texto.splitlines():
        if linea.startswith("## "):
            # Se compara la PRIMERA PALABRA del titulo: los encabezados llevan
            # aclaraciones entre parentesis ("## FIGURAS (codigos del catalogo)")
            # y comparar la linea entera dejaba la seccion fuera del prompt en
            # silencio — que es peor que no tenerla, porque parece cargada.
            titulo = linea[3:].strip().split("(")[0].strip().upper()
            # RECORTES vale para todos los elementos, igual que GENERAL: leer
            # una foto del plano no depende de que se este armando.
            quedarse = titulo in ("GENERAL", "FIGURAS", "RECORTES", elemento.upper())
        if quedarse:
            partes.append(linea)
    return "\n".join(partes)


# ---------------------------------------------------------------------------
# FICHA DE MURO — lo ÚNICO que el modelo llena (tool use con schema estricto).
# Campos simples de dominio; la receta la arma _construir_receta_muro abajo.
# ---------------------------------------------------------------------------
_ORIGENES = ["leido", "config", "asumido"]

# ---------------------------------------------------------------------------
# GANCHO SISMICO — NCh 211 tabla 7 (135°), columna H: el DESARROLLO del gancho
# ---------------------------------------------------------------------------
# Es lo que miden los lados A y C de una traba. Verificado contra la norma: los
# valores del usuario (11 / 12 / 13 cm para ø8 / ø10 / ø12) son esa columna
# redondeada. OJO con no confundirla con la EXTENSION recta despues del doblez
# (columna K: 6·φ con minimo 75 mm), que es otra medida y esta en el documento de
# conocimiento — las dos son correctas porque miden cosas distintas.
# El ø6 no esta: no se usa en obra (usuario 1-sep).
_GANCHO_NCH211 = {8: 10.8, 10: 12.1, 12: 13.5, 16: 17.7, 18: 19.9, 22: 24.4, 25: 27.7}


def _gancho_sismico(diam_mm) -> float:
    """Largo del gancho (lados A y C de la traba), en cm. Tres escalones, en el
    orden que el usuario pidió: la tabla de la NCh 211 si el diámetro está tabulado;
    si no, 10·φ; y si el plano da una medida propia, esa manda y ni se llama acá."""
    d = _num(diam_mm)
    if d <= 0:
        return 0.0
    if d in _GANCHO_NCH211:
        return _GANCHO_NCH211[d]
    return _r1(10.0 * d / 10.0)          # 10·φ, con φ en mm → cm


# CONDICION DEL MURO: si ARRANCA (nace en este piso) y si CORONA (muere en este
# piso). No es un adorno: de estos dos booleanos cuelgan la figura del cabezal, la
# figura de la malla vertical, hacia donde mira la pata y si la barra lleva empalme.
_COND = {"": (False, False), "inicia": (True, False), "termina": (False, True),
         "inicia_y_termina": (True, True)}

# Hacia donde apunta la pata de un cabezal 102A. `giro_patas` -> orient.spin.
# ES UN SOLO NUMERO POR SI HAY QUE DARLO VUELTA: si en pantalla sale al reves,
# se intercambian los dos valores y no se toca nada mas.
_SPIN_PATA = {"abajo": 0, "arriba": 180}

# Separacion entre capas de cabezales cuando el usuario no la dicta. 15 cm es lo
# usual (usuario 2-sep); antes eran 4, que no era lo usual de nada.
_SEP_CAPAS_DEF = 15.0


def _condicion(spec):
    """(inicia, termina) de la ficha. Tolera que el modelo escriba cualquier cosa."""
    return _COND.get(str((spec or {}).get("condicion") or "").strip().lower(),
                     (False, False))


# LA MALLA VERTICAL, CASO POR CASO (usuario 3-sep). Solo tiene mas de un tramo
# cuando el muro INICIA o TERMINA; en cualquier otro caso es una recta.
#   (inicia, termina) -> (figura cortina 1, figura cortina 2 si es ASIMETRICA)
_MV_POR_CONDICION = {
    (False, False): ("101A", "101A"),   # intermedio: recta y punto
    (True,  False): ("103C", "102C"),   # naciente: pata y gancho ABAJO
    (False, True):  ("103C", "102C"),   # corona:   pata y gancho ARRIBA, sin empalme
    (True,  True):  ("104B", "104B"),   # muro de un piso: default 104B (no 105C)
}

# EL LADO QUE CORRE de la MV, por figura. NO es el que el motor elige solo: su cascada
# por defecto toma B, y en la 103C B es LA PATA -- la que cruza el espesor. Sin
# decirselo, el motor estira la pata a lo largo de la altura, que es exactamente lo
# que el usuario vio en pantalla.
#
# ES EL LADO A, Y ME COSTO LLEGAR PORQUE MEDI CONTRA EL CATALOGO EQUIVOCADO.
# La plataforma dibuja la figura como viene del catalogo: `tramosDeFigura` usa
# `geometria.tramos`, el trazo del Diseñador, que es el mismo que muestra la caluga
# del catalogo -- A recto, 90 grados, B, 45 grados, C el gancho. Mi banco de pruebas,
# en cambio, corre contra la tabla de RESPALDO de catalogo_figuras.js, que no trae
# geometria: ahi el trazo se DERIVA de `angulos` y sale otra figura, con el doblez de
# 45 en la primera esquina en vez de la ultima. O sea que todo lo que medi de la 103C
# era de una figura que no existe en produccion.
# MEDIDO con la geometria real: dominante 'A' se ACEPTA · dominante 'C' se RECHAZA
# («el lado C es DIAGONAL»), asi que mi override anterior caia en silencio a B, la
# pata. Con 'A' sale A=376 (306 utiles + 70 de empalme) · B=16 (la pata cruzando el
# espesor, sola en AUTO) · C=13 (el gancho), de y=-153 a y=223: asoma 68 cm arriba y
# los dos quiebres abajo. El dibujo del usuario.
# La 102C no lleva override: ahi el motor ya sabe cual es el cuerpo (con un solo
# doblez el otro tramo ES el gancho).
_MV_LADO_CORRE = {"103C": "A"}


def _figura_mv(inicia, termina, asimetrica=False):
    """(figura cortina 1, figura cortina 2) de la malla vertical."""
    f1, f2 = _MV_POR_CONDICION.get((bool(inicia), bool(termina)), ("101A", "101A"))
    return (f1, f2 if asimetrica else f1)


def _figura_cabezal(inicia, termina):
    """(figura, pata_hacia, anida) del cabezal segun donde vive el muro (usuario
    2-sep):

      · arranca Y corona -> 103A, pata abajo y arriba. Es el muro de un piso, y
        AHI LAS CAPAS VAN ANIDADAS («un muro de 1 piso tendra cabezales 103A en los
        4 costados»).
      · solo arranca     -> 102A con la pata ABAJO (entra en la fundacion/losa).
      · solo corona      -> 102A con la pata ARRIBA (remata, no arranca).
      · ninguna de las dos (muro intermedio) -> 101A recta, como siempre."""
    if inicia and termina:
        return "103A", None, True
    if inicia:
        return "102A", "abajo", False
    if termina:
        return "102A", "arriba", False
    return "101A", None, False


def _empalme_auto(diam_mm) -> float:
    """El traslapo de la casa hacia arriba: 60·φ + 10, en cm."""
    d = _num(diam_mm)
    return _r1(6.0 * d + 10.0) if d > 0 else 0.0


def _lleva_empalme(inicia, termina) -> bool:
    """EL EMPALME ES EL ARRANQUE DEL PISO DE ARRIBA, asi que depende de si el muro
    SIGUE SUBIENDO -- no de si nace aca (usuario 2-sep: «se hormigona teniendo el
    piso hecho, lo que obliga a dejar arranque si el muro sigue subiendo; si el muro
    corona necesita pata, no arranque»). Un muro que corona no empalma con nada.
    Los tres casos que dicto el usuario caen solos: arranca -> si · corona -> no ·
    arranca y corona -> no. Y el cuarto, el muro intermedio, tambien sigue subiendo."""
    return not termina


def _gancho_90(diam_mm) -> float:
    """Pata del gancho NORMAL de 90°, en cm. Es la del ARRANQUE que entra en la
    fundacion (el lado corto de un cabezal 102A/103A), y NO es el gancho sismico de
    135° de la traba: aquella sale de la NCh 211 tabla 7, esta es la extension recta
    de 12·φ de ACI 318 / NCh 430.

    Y SE SUBE AL MULTIPLO DE 5 (usuario 2-sep: «si pide 19, vas a 20; si pide 27,
    vas a 30»). Siempre hacia arriba: acortar una pata normativa la deja bajo norma,
    alargarla solo gasta fierro. φ16 → 19,2 → 20 · φ22 → 26,4 → 30.

    El usuario recordaba 40·φ; eso es la longitud de anclaje/traslapo, otra medida."""
    d = _num(diam_mm)
    if d <= 0:
        return 0.0
    return float(int(math.ceil(12.0 * d / 10.0 / 5.0)) * 5)


def _modular_trabas(sep_mv, sep_mh, por_m2=6.0):
    """Pasos de la grilla de trabas, en cm: (sx, sy).

    LA REGLA (usuario 1-sep): «lo usual son 6 trabas por m2 … repartidas de forma que
    calcen en los CRUCES entre MV y MH». Eso amarra las dos cosas a la vez:
      · el paso de cada eje tiene que ser MULTIPLO del espaciamiento de esa malla —
        si no, la traba cae entre dos barras y no hay nada que enganchar;
      · y el producto de los dos pasos tiene que dar ~6 trabas por metro cuadrado.
    Asi que no es una formula: es elegir los dos enteros k que mejor aproximan la
    densidad. Con malla @20 sale 40×40 (6,25/m²), que es el caso tipico del usuario.
    Con @15, 45×45 se queda corto (4,9) y 30×30 se pasa (11,1): la combinacion
    45×30 da 7,4 y es la que gana — por eso los dos pasos PUEDEN SER DISTINTOS
    («cada 45 y cada 30 en cada eje»), y por eso no se fuerza el modulo cuadrado.
    Se prefiere el mas parejo solo para desempatar: a igual error, se ve mejor."""
    a, b = _num(sep_mv), _num(sep_mh)
    if a <= 0 or b <= 0:
        return 40.0, 40.0                # sin malla que respetar, el tipico de la casa
    objetivo = por_m2 / 10000.0          # trabas por cm²
    mejor, mejor_p = None, None
    for kx in range(1, 9):
        for ky in range(1, 9):
            sx, sy = a * kx, b * ky
            puntaje = _puntaje_grilla(sx, sy, objetivo)
            if puntaje is None:
                continue
            if mejor_p is None or puntaje < mejor_p:
                mejor, mejor_p = (sx, sy), puntaje
    return (_r1(mejor[0]), _r1(mejor[1])) if mejor else (40.0, 40.0)


def _puntaje_grilla(sx, sy, objetivo):
    """(densidad, desnivel) de una grilla de trabas, o None si no sirve."""
    if sx > 120 or sy > 120:     # mas alla no es una grilla, es nada
        return None
    # EL MODULO NO PUEDE SER UNA TIRA. Sin este tope, con malla @15 ganaba
    # 15×105 -- densidad correcta (6,35/m²) y un dibujo absurdo: una traba
    # cada 15 cm en un eje y cada 105 en el otro. El 2 sale de que el propio
    # usuario propuso 45 y 30 (razon 1,5) como el caso feo aceptable.
    if max(sx, sy) > 2.0 * min(sx, sy):
        return None
    dens = 1.0 / (sx * sy)
    # POR ARRIBA, NUNCA POR ABAJO. No se busca la densidad MAS CERCANA a 6:
    # se busca la menor que llegue a 6. Quedarse corto de trabas es un defecto
    # de obra; pasarse es fierro de mas. El usuario lo dijo asi: «si consideras
    # cada 45 te quedas corto con los 6 por m2, por lo que bien podria ser cada
    # 45 y cada 30». Con @15 eso descarta 45×45 (4,9/m²) y elige 45×30 (7,4),
    # que es exactamente lo que el nombro.
    if dens < objetivo * 0.999:
        return None
    desnivel = abs(sx - sy) / max(sx, sy)
    return (round(dens, 9), round(desnivel, 6))   # menor exceso primero

# Figura y jerarquia SON PARTE DE LA FICHA (feedback del usuario 31-ago: le pidio
# al asistente "malla horizontal 104B, jerarquia 1" y este contesto que no estaban
# en su ficha, mandandolo a reportar un bug que no existia). El cubicador conoce
# los codigos del catalogo y tiene que poder dictarlos; van OPCIONALES (null = el
# default de la plataforma). Los parciales y angulos de la figura NO se inventan
# aca: salen del catalogo real (ver _construir_receta_muro).
# LOS OPCIONALES NO SON ANULABLES (31-ago). La API topa en 16 parametros con
# union (anyOf/nullable) por herramienta —"exponential compilation cost"— y esta
# ficha llego a 33: el asistente dejo de responder con un 400. Cada escalar
# opcional usa ahora un VALOR VACIO en vez de null: "" en textos, 0 en numeros
# (ningun diametro, separacion ni largo real vale 0), -1 donde el 0 es un valor
# legitimo. Solo quedan anulables los OBJETOS que pueden no existir (trabas,
# bordes, estribo), que son 3.
_FIGURA_PROP = {
    "type": "string",
    "description": "codigo de figura del catalogo (101A recta, 103B traba con "
                   "ganchos, 106A estribo de la casa...). \"\" = default de la "
                   "plataforma",
}
_JERARQUIA_PROP = {
    "type": "integer",
    "description": "orden de apilado: 1 = pegada a la cara, 2 = se apoya sobre la "
                   "de nivel 1. 0 = default",
}
_EMPALME_PROP = {
    "type": "number",
    "description": "traslapo en CM que se SUMA al largo de corte del lado que corre "
                   "(el Δ del editor). «60 de empalme» = 60. 0 = sin empalme",
}
_PATA_PROP = {
    "type": "number",
    "description": "largo en CM de la pata/gancho (los lados que NO corren). Solo "
                   "aplica a figuras de 2 o mas tramos. 0 = gancho normativo",
}
# COLORES POR NOMBRE. El editor guarda `c.color` como #rrggbb y, SIN ese campo,
# pinta con el color de la TIPOLOGIA (template_editor.js:3543 `_colorComp` ->
# COL2D). O sea el default ya es el sugerido por tipologia y no hay que escribirlo:
# esto es solo para cuando el usuario pide otro ("pinta las trabas de rojo").
_COLORES = {
    "rojo": "#c62828", "azul": "#1565c0", "verde": "#2e7d32", "naranjo": "#e65100",
    "naranja": "#e65100", "morado": "#7b1fa2", "violeta": "#7b1fa2",
    "amarillo": "#f9a825", "celeste": "#42a5f5", "gris": "#607d8b",
    "negro": "#212121", "blanco": "#fafafa", "rosado": "#ad1457",
    "cafe": "#5d4037", "café": "#5d4037", "turquesa": "#00897b",
}
_COLOR_PROP = {
    "type": "string",
    "description": "color de esa barra: nombre en castellano (rojo, azul, verde, "
                   "naranjo, morado, amarillo, celeste, gris...) o hex #rrggbb. "
                   "\"\" = el color de su tipologia, que es el default",
}
_TRAMOS_PROP = {
    "type": "array",
    "items": {"type": "object", "additionalProperties": False,
              "required": ["long", "sep"],
              "properties": {
                  "long": {"type": "number", "description": "largo del tramo en cm"},
                  "sep": {"type": "number", "description": "@ de ESE tramo en cm"},
              }},
    "description": "reparto por TRAMOS a lo largo del rango, en orden ('@10 los "
                   "primeros 80, @20 el resto'). Lista vacia = un solo @ parejo",
}
_DOMINANTE_PROP = {
    "type": "string",
    "description": "letra del lado que manda en la figura (A, B, C...). \"\" = lo "
                   "decide el motor",
}
_GIRO_PATAS_PROP = {
    "type": "integer",
    "description": "hacia donde apuntan las patas: 0, 90, 180 o 270 grados. -1 = "
                   "como nace (el 0 es un giro valido, por eso el vacio es -1)",
}
_MALLA_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["diam", "sep"],
    "properties": {
        "diam": {"type": "number",
                 "description": "φ en mm. 0 = el muro NO lleva esta malla "
                                "(el usuario pidió solo otras armaduras)"},
        "sep": {"type": "number", "description": "@ en cm"},
        "figura": _FIGURA_PROP,
        "jerarquia": _JERARQUIA_PROP,
        "empalme": _EMPALME_PROP,
        "pata": _PATA_PROP,
        "holgura": {
            "type": "number",
            "description": "cm libres entre el cabezal y la PRIMERA barra de esta "
                           "malla («el primer vertical a 10 cm del cabezal»). 0 = "
                           "lo decide la plataforma",
        },
        "tramos": _TRAMOS_PROP,
        "lado_dominante": _DOMINANTE_PROP,
        "giro_patas": _GIRO_PATAS_PROP,
        "color": _COLOR_PROP,
    },
}

TOOL_MURO = {
    "name": "proponer_muro",
    "description": (
        "Propone la ficha del muro. El usuario puede pedir el muro COMPLETO o SOLO "
        "UNA PARTE (por ejemplo solo los cabezales): las armaduras que no pida van "
        "vacías —diámetro 0 en las mallas, null en trabas y bordes— y NO se le "
        "preguntan. Lo único imprescindible son las dimensiones del muro y que haya "
        "al menos UNA armadura. Los campos que asumas, márcalos 'asumido' en "
        "origenes y dilo en tu respuesta."),
    # SIN `strict` (31-ago). Con strict la API COMPILA una gramatica con el schema
    # y esta ficha la hizo reventar: "The compiled grammar is too large, which would
    # cause performance issues". El schema se sigue mandando entero —el modelo lo
    # respeta— pero deja de ser una garantia dura, asi que la ficha que llega se
    # NORMALIZA antes de construir (ver _normalizar_ficha): tipos coercionados,
    # opcionales con su vacio, y los datos criticos que falten cortan la receta en
    # vez de inventarse.
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        # SIN strict, `required` solo declara lo IMPRESCINDIBLE. Listarlo todo
        # obligaba al modelo a escribir 74 campos en cada llamada —verborrea que
        # gasta tokens y multiplica las chances de que la respuesta se corte a la
        # mitad—. Lo que no viene, lo pone _normalizar_ficha.
        "required": ["geometria"],
        "properties": {
            "rehacer": {
                "type": "integer",
                "description": "1 SOLO si el usuario pidio expresamente rehacer el "
                               "muro completo. Con barras en el editor, proponer_muro "
                               "sin rehacer=1 se rechaza: para cambios puntuales usa "
                               "operar_barras.",
            },
            # EL HORMIGON LO PONE EL FORMULARIO, NO LA FICHA (usuario, 1-sep: «que el
            # muro y rec lo tome siempre del formulario inicial, ya esta en la
            # plataforma creado eso»). El modelo YA VE las medidas —el inventario que
            # recibe empieza con «Muro 600x250x20 rec 2.5»— y aun asi se le exigian de
            # vuelta: el usuario tenia que repetir cuatro numeros que la plataforma ya
            # sabia, y si el modelo no los repetia la ficha se rechazaba con «me falta
            # largo y alto» sobre un muro que estaba a la vista.
            # Por eso NO son `required`: si vienen, mandan (el usuario dijo otra
            # medida en el chat); si no, se rellenan del editor en _normalizar_ficha.
            "geometria": {
                "type": "object", "additionalProperties": False,
                "properties": {
                    "largo": {"type": "number", "description":
                              "cm. Solo si el usuario pide OTRA medida; si no, se toma del editor"},
                    "alto": {"type": "number", "description": "cm. Idem: solo si la cambia"},
                    "espesor": {"type": "number", "description": "cm. Idem: solo si lo cambia"},
                    "recubrimiento": {"type": "number", "description": "cm. Idem: solo si lo cambia"},
                },
            },
            "malla_vertical": _MALLA_SCHEMA,
            "malla_horizontal": _MALLA_SCHEMA,
            "doble_malla": {"type": "boolean"},
            "mv_asimetrica": {
                "type": "boolean",
                "description": "true SOLO si el usuario dice que la malla vertical "
                               "es asimetrica (las dos cortinas distintas). No "
                               "preguntes cual figura va en cada una: eso lo pone "
                               "la plataforma",
            },
            "condicion": {
                "type": "string",
                "enum": ["", "inicia", "termina", "inicia_y_termina"],
                "description": "donde vive el muro en la altura del edificio. "
                               "\"inicia\" = arranca aqui (naciente, nace en "
                               "fundacion o losa) · \"termina\" = corona aqui, no "
                               "sigue subiendo · \"inicia_y_termina\" = muro de un "
                               "solo piso · \"\" = intermedio o no lo dijo. De esto "
                               "salen la figura del cabezal y de la malla vertical, "
                               "hacia donde mira la pata y si llevan empalme",
            },
            "bordes": {
                "anyOf": [
                    {"type": "null"},
                    {"type": "object", "additionalProperties": False,
                     "required": ["barras"],
                     "properties": {
                         "donde": {
                             "type": "array",
                             "items": {"type": "string",
                                       "enum": ["laterales", "inferior", "superior"]},
                             "description": "en que bordes van los cabezales. Vacio "
                                            "= laterales (los dos costados), que es "
                                            "lo usual. \"inferior\" y \"superior\" "
                                            "solo si el usuario los pide",
                         },
                         "barras": {
                             "type": "object", "additionalProperties": False,
                             "required": ["diam"],
                             "properties": {
                                 "diam": {"type": "number", "description": "φ cabezal en mm"},
                                 "barras_capa": {"type": "integer", "description": "barras por capa (a lo ancho)"},
                                 "n_capas": {"type": "integer", "description": "capas hacia el interior del muro"},
                                 "figura": _FIGURA_PROP,
                                 "empalme": _EMPALME_PROP,
                                 "pata": _PATA_PROP,
                                 "jerarquia": _JERARQUIA_PROP,
                                 "sep_capas": {
                                     "type": "number",
                                     "description": "separacion entre capas de "
                                                    "cabezales, eje a eje, en cm. "
                                                    "0 = default (15)",
                                 },
                                 "empalmes": {
                                     "type": "array",
                                     "items": {"type": "number"},
                                     "description": "LARGOS DE EMPALME DISTINTOS en "
                                                    "cm, uno por cada largo que el "
                                                    "usuario nombre («2 capas con "
                                                    "longitudes distintas»). La "
                                                    "plataforma parte eso en varios "
                                                    "componentes y los intercala "
                                                    "sola: tu solo pones n_capas "
                                                    "TOTAL y la lista de largos. "
                                                    "Vacio = un solo largo",
                                 },
                                 "color": _COLOR_PROP,
                             }},
                         "estribo": {
                             "anyOf": [
                                 {"type": "null"},
                                 {"type": "object", "additionalProperties": False,
                                  "required": ["diam"],
                                  "properties": {
                                      "diam": {"type": "number", "description": "φ estribo en mm"},
                                      "sep": {"type": "number", "description": "@ en cm (usual ≤6φ y ≤½ espesor)"},
                                      "capas": {
                                          "type": "array",
                                          "items": {"type": "array",
                                                    "items": {"type": "integer"}},
                                          "description": "QUE CAPAS TOMA CADA "
                                                         "ESTRIBO, como pares. "
                                                         "[[1,4]] = uno solo de la "
                                                         "capa 1 a la 4 (default). "
                                                         "[[1,2],[3,4]] = dos "
                                                         "estribos. Las trabas EMH "
                                                         "salen SOLAS de aqui: no "
                                                         "las calcules",
                                      },
                                      "figura": _FIGURA_PROP,
                                      "tramos": _TRAMOS_PROP,
                                      "anidar": {
                                          "type": "integer",
                                          "description": "ajustar capas anidadas: "
                                                         "1 si, 0 no, -1 default",
                                      },
                                      "color": _COLOR_PROP,
                                  }},
                             ]},
                         "largo": {"type": "number",
                                   "description": "largo del ESTRIBO por punta, cm. "
                                                  "Solo importa si hay estribo; sin "
                                                  "estribo no se pregunta (0 = 40)"},
                     }},
                ],
            },
            "trabas": {
                "anyOf": [
                    {"type": "null"},
                    {"type": "object", "additionalProperties": False,
                     "required": ["diam"],
                     "properties": {
                         "diam": {"type": "number", "description": "φ en mm"},
                         "sx": {"type": "number", "description": "grilla horizontal cm"},
                         "sy": {"type": "number", "description": "grilla vertical cm"},
                         "figura": _FIGURA_PROP,
                         "jerarquia": _JERARQUIA_PROP,
                         "tramos": _TRAMOS_PROP,
                         "anidar": {
                             "type": "integer",
                             "description": "ajustar capas anidadas (cada capa "
                                            "interior se acorta un phi): 1 si, 0 no, "
                                            "-1 el default de la plataforma",
                         },
                         "color": _COLOR_PROP,
                     }},
                ],
            },
            "origenes": {
                "type": "object", "additionalProperties": False,
                "required": [],
                "properties": {k: {"type": "string", "enum": _ORIGENES}
                               for k in ("geometria", "recubrimiento",
                                         "malla_vertical", "malla_horizontal",
                                         "doble_malla", "trabas", "bordes")},
            },
        },
    },
}


# ---------------------------------------------------------------------------
# CONSTRUCTOR DETERMINÍSTICO ficha → receta (patrón del test canónico de muro)
# ---------------------------------------------------------------------------
def _r1(v):
    return round(float(v), 1)


def _hex_color(v):
    """Nombre en castellano o hex -> #rrggbb. Devuelve None si no se entiende: sin
    color escrito, el editor pinta con el color de la TIPOLOGIA, que es el default
    correcto (template_editor.js:3543). Un color mal puesto seria peor que ninguno."""
    if not v:
        return None
    t = str(v).strip().lower()
    if t in _COLORES:
        return _COLORES[t]
    if t.startswith("#") and len(t) == 7:
        try:
            int(t[1:], 16)
            return t
        except ValueError:
            return None
    return None


def _spec_figura(figuras, codigo, parciales_def, angulos_def):
    """(parciales, angulos) de una figura. Salen del CATALOGO cuando se pudo leer
    (`figuras` = CatalogoFiguras del endpoint); si no, de la tabla de respaldo del
    llamador. Nunca se inventan: una figura pedida por el usuario puede tener 2, 3
    o 4 lados y de eso dependen las dims que hay que escribir."""
    if figuras is not None:
        # Un dict plano {codigo: {parciales, angulos}} sirve igual que el snapshot
        # del catalogo: asi los tests pueden medir el constructor sin BD.
        if isinstance(figuras, dict):
            f = figuras.get(codigo)
        else:
            from .catalogo import get_figura
            f = get_figura(figuras, codigo)
        if f:
            return (list(f.get("parciales") or parciales_def),
                    list(f.get("angulos") or []))
    return list(parciales_def), list(angulos_def)


_CRITICOS_FALTAN = "faltan datos criticos del muro"


def _num(v, porDefecto=0.0):
    """Numero tolerante: el modelo puede mandar '20', 20.0 o nada."""
    try:
        n = float(str(v).replace(",", ".").strip())
    except (TypeError, ValueError):
        return porDefecto
    return n


def _geo_del_editor(receta_actual) -> dict:
    """Las medidas del hormigon que YA tiene la plataforma (el formulario del editor).

    El usuario las escribe UNA vez, arriba, antes de abrir el chat: «que el muro y rec
    lo tome siempre del formulario inicial, ya esta en la plataforma creado eso»
    (1-sep). Pedirselas de nuevo al chat es hacerle escribir dos veces el mismo dato."""
    g = (receta_actual or {}).get("geometria") or {}
    return {"largo": _num(g.get("largo")), "alto": _num(g.get("alto")),
            # el motor guarda el espesor como `ancho`; la ficha lo llama `espesor`
            "espesor": _num(g.get("ancho") if g.get("ancho") is not None else g.get("espesor")),
            "recubrimiento": _num(g.get("recub_lat") if g.get("recub_lat") is not None
                                  else g.get("recubrimiento"))}


def _geometria_ficha(spec, receta_actual) -> dict:
    """El hormigon de la ficha, completado con el del editor (ver _normalizar_ficha)."""
    g = spec.get("geometria") if isinstance(spec.get("geometria"), dict) else {}
    geo = {k: _num(g.get(k)) for k in ("largo", "alto", "espesor", "recubrimiento")}
    del_editor = _geo_del_editor(receta_actual)
    for k in ("largo", "alto", "espesor", "recubrimiento"):
        if geo[k] <= 0 and del_editor.get(k, 0) > 0:
            geo[k] = del_editor[k]
    faltan = [n for n, k in (("largo", "largo"), ("alto", "alto"),
                             ("espesor", "espesor")) if geo[k] <= 0]
    if faltan:
        raise ValueError("me falta " + " y ".join(faltan) + " del muro, y tampoco "
                         "estan en el formulario de arriba")
    if geo["recubrimiento"] <= 0:
        geo["recubrimiento"] = 2.5          # default declarado de la plataforma
    return geo


def _anidar_ficha(v):
    # El booleano tambien vale: el schema lo pide como entero (-1/0/1) pero
    # un true/false del modelo significa lo mismo y no se va a descartar.
    if v is True:
        return 1
    if v is False:
        return 0
    return int(_num(v, -1))


def _armadura_ficha(d, con_sep=True):
    d = d if isinstance(d, dict) else {}
    out = {
        "diam": _num(d.get("diam")),
        "figura": str(d.get("figura") or "").strip().upper(),
        "jerarquia": int(_num(d.get("jerarquia"))),
        "empalme": _num(d.get("empalme")),
        "pata": _num(d.get("pata")),
        "holgura": _num(d.get("holgura")),
        "color": str(d.get("color") or "").strip(),
        "lado_dominante": str(d.get("lado_dominante") or "").strip(),
        "giro_patas": int(_num(d.get("giro_patas"), -1)),
        "tramos": [{"long": _num(t.get("long")), "sep": _num(t.get("sep"))}
                   for t in (d.get("tramos") or []) if isinstance(t, dict)],
        "anidar": _anidar_ficha(d.get("anidar")),
    }
    if con_sep:
        out["sep"] = _num(d.get("sep"))
    return out


# LAS MALLAS SON OPCIONALES (31-ago). Antes eran obligatorias, asi que un
# «hazme SOLO los cabezales» no cabia en la ficha: el asistente se veia forzado a
# pedir diametro y separacion de unas mallas que el usuario no queria, y la
# conversacion se trababa ahi. Un elemento con solo cabezales es perfectamente
# valido — el cubicador arma su template por partes.
def _malla_ficha(spec, clave):
    m = _armadura_ficha(spec.get(clave))
    return m if (m["diam"] > 0 and m["sep"] > 0) else None


def _la_invento(orig, clave):
    # NO BASTA CON DESCARTAR 'asumido' (1-sep). Ese gate se puso el 31-ago y el
    # usuario volvio a ver trabas que no pidio: el modelo las marcaba 'config' -y
    # 'config' pasaba-, asi que la puerta tenia un hueco del tamano de una etiqueta.
    #
    # LA RAIZ es que `origenes` mezclaba dos preguntas distintas: de donde salieron
    # los NUMEROS de esa armadura, y quien decidio que esa armadura EXISTA. Para lo
    # segundo solo hay una respuesta valida: la pidio el usuario.
    # Por eso ahora una armadura solo se crea si su origen es 'leido'. Si el usuario
    # la pide sin dar el diametro, sigue siendo 'leido' -el la pidio- aunque el
    # numero venga de la config; eso lo dice el prompt.
    return str((orig or {}).get(clave) or "").strip().lower() != "leido"


def _trabas_ficha(tr, mv, mh):
    """La traba de la ficha ya normalizada, o None si queda sin diametro."""
    t = _armadura_ficha(tr, con_sep=False)
    # EL DIAMETRO DE LA TRABA SALE DE LA MALLA (usuario 1-sep): «el φ de la traba
    # si no se indica debe ser el mismo φ de MH y/o MV; en caso de ser distintos,
    # tomamos el menor». Antes se exigia que el modelo lo trajera, asi que pedir
    # «ponle trabas» a secas no producia nada — o el modelo inventaba un numero.
    if t["diam"] <= 0:
        dm = [m["diam"] for m in (mv, mh) if m and m["diam"] > 0]
        t["diam"] = min(dm) if dm else 0
    # LA GRILLA SE MODULA CONTRA LA MALLA, no se asume 40×40: las trabas tienen
    # que caer en los CRUCES de MV y MH y dar ~6 por m². Ver _modular_trabas.
    t["sx"], t["sy"] = _grilla_trabas(tr, mv, mh)
    # LOS GANCHOS: NCh 211 tabla 7 si el usuario no dio medida propia.
    if _num(tr.get("pata")) <= 0:
        t["pata"] = _gancho_sismico(t["diam"])
    return t if t["diam"] > 0 else None


def _grilla_trabas(tr, mv, mh):
    sx, sy = _num(tr.get("sx")), _num(tr.get("sy"))
    if sx <= 0 or sy <= 0:
        mx, my = _modular_trabas(mv["sep"] if mv else 0, mh["sep"] if mh else 0)
        if sx <= 0:
            sx = mx
        if sy <= 0:
            sy = my
    return sx, sy


def _capas_estribo(est):
    return [[int(_num(x)) for x in par[:2]]
            for par in (est.get("capas") or [])
            if isinstance(par, (list, tuple)) and len(par) >= 2]


def _estribo_ficha(est, mv, mh):
    if not isinstance(est, dict):
        return None
    # EL DIAMETRO DEL CONFINAMIENTO SALE DE LA MH (usuario 6-sep), asi
    # que un estribo pedido SIN diametro ya no se descarta: se hereda.
    # `null` sigue significando «no lleva» -- eso es lo que distingue
    # «no lo pidio» de «lo pidio y no dio el numero».
    estribo = _armadura_ficha(est)
    estribo["capas"] = _capas_estribo(est)
    if estribo["diam"] <= 0:
        estribo["diam"] = (mh or {}).get("diam") or (mv or {}).get("diam") or 0
    if estribo["sep"] <= 0:
        estribo["sep"] = (mh or {}).get("sep") or 10.0
    return estribo


def _bordes_ficha(bo, mv, mh):
    """Los cabezales de la ficha ya normalizados, o None si no hay con diametro."""
    if not (isinstance(bo, dict) and isinstance(bo.get("barras"), dict)):
        return None
    bb = bo["barras"]
    if _num(bb.get("diam")) <= 0:
        return None
    barras = _armadura_ficha(bb, con_sep=False)
    barras["barras_capa"] = max(1, int(_num(bb.get("barras_capa"), 2)))
    barras["n_capas"] = max(1, int(_num(bb.get("n_capas"), 1)))
    barras["sep_capas"] = _num(bb.get("sep_capas")) or _SEP_CAPAS_DEF
    barras["empalmes"] = [_num(e) for e in (bb.get("empalmes") or [])
                          if _num(e) > 0]
    estribo = _estribo_ficha(bo.get("estribo"), mv, mh)
    donde = [d for d in (bo.get("donde") or [])
             if str(d).strip().lower() in _PILA_CB]
    return {"barras": barras, "estribo": estribo,
            "donde": [str(d).strip().lower() for d in donde]
                     or ["laterales"],
            # 0 = no lo dicto: el largo confinado se DERIVA del
            # paquete de cabezales (ver _confinamiento_de_punta).
            # Un default fijo de 40 dejaba el estribo mas corto que
            # lo que tiene que abrazar en cuanto hay 4 capas.
            "largo": _num(bo.get("largo"))}


def _normalizar_ficha(spec: dict, receta_actual=None) -> dict:
    """La ficha que llega del modelo, con los tipos y vacios en su lugar.

    Existe porque el schema dejo de ser `strict` (la gramatica compilada topaba en
    tamano): sin esa garantia el modelo puede omitir un opcional o mandar un numero
    como texto, y el constructor no puede caerse por eso.

    EL HORMIGON SALE DEL EDITOR (1-sep). Ya no es un dato que la ficha tenga que
    traer: el usuario lo escribio en el formulario antes de abrir el chat, y hacerselo
    repetir era pedirle dos veces lo mismo -- y rechazarle la ficha («me falta largo y
    alto») sobre un muro que estaba a la vista. Ahora manda lo que diga la ficha SI lo
    dice (el usuario puede cambiar la medida conversando) y, si no, se toma del
    editor. Solo se pregunta cuando no hay ninguna de las dos, que es el unico caso en
    que de verdad nadie sabe cuanto mide el muro."""
    if not isinstance(spec, dict):
        raise ValueError("no entendi la propuesta")
    geo = _geometria_ficha(spec, receta_actual)
    mv, mh = _malla_ficha(spec, "malla_vertical"), _malla_ficha(spec, "malla_horizontal")
    out = _ficha_base(spec, geo, mv, mh)

    # UNA ARMADURA COMPLETA QUE EL MODELO MARCA 'asumido' NO SE CREA (31-ago: el
    # usuario pidio mallas y cabezales, y aparecieron trabas que nadie pidio). El
    # origen lo declara el propio modelo: 'asumido' sobre la armadura ENTERA
    # significa «la agregue yo», y agregar barras no pedidas es justamente lo
    # prohibido. Asumir VALORES sigue permitido; inventar barras, no.
    orig = out["origenes"]
    tr = None if _la_invento(orig, "trabas") else spec.get("trabas")
    if isinstance(tr, dict):
        out["trabas"] = _trabas_ficha(tr, mv, mh)
    bo = None if _la_invento(orig, "bordes") else spec.get("bordes")
    out["bordes"] = _bordes_ficha(bo, mv, mh)

    _exigir_alguna_armadura(out)
    return out


def _ficha_base(spec, geo, mv, mh):
    cond = str(spec.get("condicion") or "").strip().lower()
    return {"geometria": geo, "malla_vertical": mv, "malla_horizontal": mh,
            "doble_malla": bool(spec.get("doble_malla", True)),
            "condicion": cond if cond in _COND else "",
            "mv_asimetrica": bool(spec.get("mv_asimetrica")),
            "trabas": None, "bordes": None,
            "origenes": spec.get("origenes") if isinstance(spec.get("origenes"), dict) else {}}


def _exigir_alguna_armadura(out):
    # Una ficha sin NINGUNA armadura no es un muro a medias: es un muro vacio, y de
    # eso no sale ninguna barra. Ahi si corresponde volver a preguntar.
    if not (out["malla_vertical"] or out["malla_horizontal"]
            or out["trabas"] or out["bordes"]):
        raise ValueError("no me quedó ninguna armadura con diámetro y separación "
                         "válidos")



# ---------------------------------------------------------------------------
# FABRICAS POR ARMADURA — un solo lugar que sabe armar cada tipologia.
# Las usan _construir_receta_muro (muro de cero) y _aplicar_cambios (operar
# barras sueltas): dos puertas, UNA fabrica, para que no diverjan.
# ---------------------------------------------------------------------------
def _mk_lin(sep, eje, lo, hi, tramos=None):
    d = {"modo": "linear", "activa": True, "sep": _r1(sep),
         "zonas": [{"long": 0, "sep": _r1(sep)}], "start_offset": 4,
         "rango": {"eje": eje, "from": _r1(lo), "to": _r1(hi), "sep": _r1(sep)}}
    if tramos:
        d["rango"]["tramos"] = [{"long": _r1(t["long"]), "sep": _r1(t["sep"])}
                                for t in tramos if t.get("long") and t.get("sep")]
    return d


def _mk_base(tip, figura, diam, angulos, modo, cara, lado, rumbo,
             orientacion, volteado, dims, jer, dist):
    return {"tipologia": tip, "figura": figura, "diam": float(diam),
            "suf_tipo": "", "recub_override": None, "angulos": list(angulos),
            "comp_id": None, "modo": modo,
            "pose": {"cara": cara, "lado": lado, "rumbo": rumbo, "espejo": False},
            "cara": cara, "lado": lado,
            "plano_pieza": {"orientacion": orientacion, "volteado": volteado},
            "arreglo": {"n_capas": 1, "sep_capas": 20, "rango": None},
            "dims": dims, "jerarquia": jer, "distribucion": dist, "pos_hint": {}}


def _lado_que_corre(parciales):
    return "B" if "B" in parciales else (parciales[0] if parciales else None)


def _corre_de(figura, parciales):
    """EL LADO QUE CORRE, en UN solo lugar.

    La convencion del catalogo -- «A y C son patas, B es el cuerpo» -- no vale para
    todas las figuras: en la 103C de una malla vertical el cuerpo es el A y B es la
    pata que cruza el espesor (ver _MV_LADO_CORRE). Esto ya estaba resuelto en la
    fabrica, pero `_editar_comp` seguia preguntandoselo a `_lado_que_corre` a secas,
    asi que EDITAR una barra le devolvia el empalme a B y le borraba el dominante --
    el usuario vio exactamente eso: «la letra B se esta desarrollando en la altura y
    el empalme se lo estas poniendo a B».
    Es la tercera vez que un mismo criterio vive en un solo camino de los varios que
    existen (paso con el estribo y con la traba de confinamiento). Por eso ahora es
    una funcion y no una linea repetida."""
    return (_MV_LADO_CORRE.get(str(figura or "").strip().upper())
            or _lado_que_corre(parciales))


def _mk_dims(parciales, empalme=None, pata=None, phi=None, patas_fijas=False,
             corre=None, extremo="fin"):
    """Cuerpo en auto, patas fijas si corresponde, empalme como Delta del lado que
    CORRE (B cuando existe, salvo que el llamador diga otro). Las patas de un
    CABEZAL siempre van fijas: en su pose el auto las resuelve contra el largo del
    muro (medido: 508 cm)."""
    dims = {L: {"modo": "auto"} for L in parciales}
    corre = corre if (corre in parciales) else _lado_que_corre(parciales)
    if pata or patas_fijas:
        # SIN PATA DICTADA MANDA LA NORMA, NO UNA CASUALIDAD DE UNIDADES. El valor
        # de antes -- max(7.5, φ) con φ en mm leido como cm -- daba 10·φ de puro
        # accidente. El gancho normal de 90° es 12·φ subido al multiplo de 5.
        largo_pata = _r1(pata) if pata else _gancho_90(phi or 8)
        for L in parciales:
            if L != corre:
                dims[L] = {"modo": "fija", "valor": largo_pata}
    if empalme and corre:
        dims[corre]["delta"] = _r1(empalme)
        dims[corre]["extremo"] = extremo
    return dims


def _mk_extras(comp, d):
    dom = (d or {}).get("lado_dominante")
    if dom:
        comp["lado_dominante"] = str(dom).strip().upper()
    giro = (d or {}).get("giro_patas")
    if giro in (0, 90, 180, 270):
        comp["orient"] = {"spin": int(giro)}
    anid = (d or {}).get("anidar")
    if anid in (0, 1, True, False):
        comp["distribucion"]["anidar"] = bool(anid)
    col = _hex_color((d or {}).get("color"))
    if col:
        comp["color"] = col
    return comp


def _pedido(d, clave, porDefecto):
    v = (d or {}).get(clave)
    return v if v not in (None, "", 0) else porDefecto


def _dictado(d, clave):
    """True si el usuario puso ESE campo (el vacio de la ficha es 0 / '')."""
    return (d or {}).get(clave) not in (None, "", 0)


def _marcar_jer(comp, p):
    """Deja constancia de que la jerarquia vino DICTADA, para que la regla de
    jerarquias se abstenga. Sin esto no habia como distinguir «el usuario pidio
    jer.1» de «nadie dijo nada y el default es 1» — y la regla pisaba al usuario."""
    if _dictado(p, "jerarquia"):
        comp["_jer_dictada"] = True
    return comp


def _geo_de(receta_o_ficha):
    g = receta_o_ficha.get("geometria") or {}
    esp = g.get("ancho", g.get("espesor"))
    rec = g.get("recub_lat", g.get("recubrimiento"))
    return {"largo": _num(g.get("largo")), "alto": _num(g.get("alto")),
            "esp": _num(esp), "rec": _num(rec, 2.5) or 2.5}


# EJE POR EL QUE SE APILAN LAS CAPAS, segun donde vive el cabezal. Es tambien el
# eje por el que se recorta el hormigon cuando un componente arranca mas adentro.
_PILA_CB = {"laterales": "x", "inferior": "y", "superior": "y"}


def _componentes_cabezal(bb):
    """Un pedido de cabezales -> la lista de COMPONENTES que hay que fabricar.

    EL USUARIO NO HABLA DE COMPONENTES (2-sep). Dice «2 capas de cabezales con
    longitudes distintas»: nombra el TOTAL de capas y cuantos largos distintos hay.
    Traducir eso es trabajo de la plataforma, y esta es la traduccion.

    POR QUE SON VARIOS COMPONENTES: un componente es UNA definicion de barra, y una
    barra no puede tener dos largos. Dos empalmes distintos son dos componentes.
    (El calculista los pide para que los traslapos no caigan todos en la misma
    linea.)

    COMO SE INTERCALAN, para que el resultado se vea como UNA sola pila pareja a la
    separacion `s` que el usuario nombro:
      · cada componente se apila con gap = N·s  (N = cuantos largos distintos hay)
      · el componente k arranca a k·s del testero
      · el componente k se lleva ceil((total-k)/N) capas
    Con total=4, N=2, s=15: dos componentes de 2 capas @30, el segundo arrancando a
    15 -> capas en 0, 15, 30 y 45. Cuatro capas @15 con dos empalmes. Con total=2 y
    N=2 salen dos componentes de UNA capa, en 0 y 15, que es el caso que el usuario
    describio.

    EL ARRANQUE NO ES UN pos_hint: es `off_caras`, el recorte del hormigon que el
    motor ya tiene. El componente se expande contra un testero recortado k·s y
    aterriza donde corresponde CON EL ANCLA VIVA. Medir con el ancla y escribir en
    el hint son dos regimenes distintos y ya nos costo una vez."""
    emps = [_num(e) for e in (bb.get("empalmes") or []) if _num(e) > 0]
    total = max(1, int(_num(bb.get("n_capas"), 1)))
    s = _num(bb.get("sep_capas")) or _SEP_CAPAS_DEF
    if len(emps) <= 1:
        c = dict(bb, n_capas=total, sep_capas=s)
        if emps:
            c["empalme"] = emps[0]
        return [c]
    n = len(emps)
    out = []
    for k, e in enumerate(emps):
        capas = -(-(total - k) // n)          # ceil((total-k)/n)
        if capas <= 0:
            continue
        out.append(dict(bb, n_capas=capas, sep_capas=_r1(s * n), empalme=e,
                        arranque=_r1(k * s)))
    return out


def _ancho_confinado(geo) -> float:
    """Ancho de los elementos de confinamiento, en cm: ESPESOR MENOS DOS
    RECUBRIMIENTOS (usuario 6-sep). Vale igual para el estribo EC y para la traba
    TC, porque los dos abrazan el cabezal y no la malla."""
    return max(1.0, _num(geo.get("esp")) - 2.0 * _num(geo.get("rec"), 2.5))


def _fab_malla_vertical(clase, p, geo, figuras, lados, rx, ry):
    fig = _pedido(p, "figura", "101A")
    par, ang = _spec_figura(figuras, fig, ["A"], [])
    corre = _MV_LADO_CORRE.get(fig)   # None = manda la convencion del catalogo
    comps = []
    for lado in lados:
        c = _mk_extras(_mk_base(
            "MV", fig, p["diam"], ang, "lineal", "lateral", lado, "y",
            "de_pie", False,
            _mk_dims(par, p.get("empalme"), p.get("pata"), p["diam"],
                     corre=corre, extremo=("ini" if corre else "fin")),
            int(_pedido(p, "jerarquia", 1)),
            _mk_lin(p["sep"], "x", -rx, rx, p.get("tramos"))), p)
        _marcar_jer(c, p)
        if corre:
            # El motor no elegiria este lado solo (ver _MV_LADO_CORRE): se lo
            # dice el componente, que es quien sabe COMO se usa la figura.
            c["lado_dominante"] = corre
        if _num(p.get("holgura")) > 0:
            c["_holgura"] = _num(p.get("holgura"))   # lo lee la regla del borde
        _espejo_mv(c, p, lado, par)
        comps.append(c)
    return comps


def _espejo_mv(c, p, lado, par):
    # EL ESPEJO DE LA MV NO ES POR CORTINA (3-sep). Medido: en una MV el
    # espejo da vuelta la barra de CABEZA -- los quiebres pasan de abajo a
    # arriba. La regla "la cortina opuesta va en espejo" es de la MH, donde
    # cruza los ganchos en el testero y es correcta; aca dejaria una cortina
    # con la pata abajo y la otra con la pata arriba, en el mismo muro.
    # La simetria de la MV entre cortinas la da el `lado` (+-1, el espesor).
    # Asi que el espejo lo manda la CONDICION: un muro que corona lleva los
    # quiebres arriba, y eso es la misma figura volteada.
    if p.get("volteada"):
        # ESPEJO = los quiebres ABAJO (medido con la geometria real). Con el
        # Δ al INICIO del lado que corre, el espejo deja la pata y el gancho
        # en el borde inferior y el empalme asomando por arriba, que es el
        # muro naciente. Sin espejo quedan arriba, que es el que corona.
        c["pose"]["espejo"] = True
        c["espejo"] = True
    elif lado == -1 and len(par) >= 4:
        # SOLO EL MARCO DE 4 (la 104B del muro de un piso): esa figura sigue
        # la logica de la MH -- cada lado corto cruza el espesor y los ganchos
        # quedan simetricos opuestos -- y para eso la cortina opuesta va
        # rotada. Una 102C/103C NO: ahi el espejo la voltearia de cabeza y
        # dejaria una cortina con la pata abajo y la otra con la pata arriba.
        c["pose"]["espejo"] = True
        c["espejo"] = True


def _fab_malla_horizontal(clase, p, geo, figuras, lados, rx, ry):
    # EL DEFAULT DE LA MH ES LA 104B, NO LA RECTA (usuario 2-sep: pidio «crea
    # malla horizontal fi8@20» y salio 101A). La regla estaba escrita en el
    # conocimiento desde el 1-sep pero el codigo seguia en 101A, y manda el
    # codigo. La 104B trae ganchos en las dos puntas, que es lo que hace que la
    # cortina opuesta se cruce con esta en el testero.
    fig = _pedido(p, "figura", "104B")
    par, ang = _spec_figura(figuras, fig, ["A", "B", "C", "D"], [45, 45])
    comps = []
    for lado in lados:
        c = _mk_extras(_mk_base(
            "MH", fig, p["diam"], ang, "lineal", "lateral", lado, "x",
            "acostada", False,
            _mk_dims(par, p.get("empalme"), p.get("pata"), p["diam"]),
            int(_pedido(p, "jerarquia", 1)),
            _mk_lin(p["sep"], "y", -ry, ry, p.get("tramos"))), p)
        _marcar_jer(c, p)
        if lado == -1 and len(par) > 1:
            c["pose"]["espejo"] = True
            c["espejo"] = True
        comps.append(c)
    return comps


def _fab_trabas(clase, p, geo, figuras, lados, rx, ry):
    # TR = traba de MURO (cose las dos cortinas de la malla corriente).
    # TC = traba de CONFINAMIENTO (va dentro del borde, con la separacion
    # apretada del estribo). Son barras distintas y la plataforma las pinta
    # distinto: confundirlas fue un error del generador (usuario 31-ago).
    tip = "TR" if clase == "trabas" else "TC"
    fig = _pedido(p, "figura", "103B")
    par, ang = _spec_figura(figuras, fig, ["A", "B", "C"], [45, 45])
    dist = _mk_lin(p.get("sx", 40), "x", -rx, rx, p.get("tramos"))
    dist["modo"] = "arreglo"
    m_gancho = 6.0 * float(p["diam"]) / 10.0 + 5.0
    dist["rango2"] = {"eje": "y", "from": _r1(-(ry - m_gancho)), "to": _r1(ry),
                      "sep": _r1(p.get("sy", 40))}
    # LA TRABA ENGANCHA LAS DOS BARRAS: su cuerpo mide el espesor util MAS un
    # sobrelargo, porque tiene que pasar por fuera del eje de cada cortina para
    # agarrarlas (regla de la casa, usuario 31-ago: «2 cm mas en su lado B»).
    dims_tr = {L: {"modo": "auto"} for L in par}
    cuerpo = _lado_que_corre(par)
    if tip == "TC":
        # LA TC NO MIDE LO MISMO QUE LA TR (usuario 6-sep). La traba de MURO
        # engancha la malla, asi que su cuerpo pasa por FUERA del eje de las dos
        # cortinas y por eso lleva sobrelargo. La de CONFINAMIENTO engancha el
        # CABEZAL, que vive por dentro de la malla, asi que es mas corta: su
        # ancho es el del estribo de confinamiento, ESPESOR MENOS DOS
        # RECUBRIMIENTOS, y nada de sobrelargo.
        # Hasta hoy las dos se fabricaban IDENTICAS y solo cambiaba el nombre.
        # (Puede coincidir que TR y TC midan igual, pero es lo inusual.)
        if cuerpo:
            dims_tr[cuerpo] = {"modo": "fija",
                               "valor": _r1(_ancho_confinado(geo))}
    else:
        sobre = _num(p.get("sobrelargo"), 2) if p.get("sobrelargo") is not None else 2
        if cuerpo and sobre:
            dims_tr[cuerpo]["delta"] = _r1(sobre)
            dims_tr[cuerpo]["extremo"] = "centro"   # crece por las dos puntas
    return [_marcar_jer(_mk_extras(_mk_base(
        tip, fig, p["diam"], ang, "arreglo", "sup", 1, "z", "volteada",
        True, dims_tr,
        int(_pedido(p, "jerarquia", 2)), dist), p), p)]


def _pose_cabezal(donde):
    """(cara, rumbo, orientacion) del cabezal segun donde vive."""
    if donde == "inferior":
        return "inf", "x", "acostada"
    if donde == "superior":
        return "sup", "x", "acostada"
    return "extremo", "y", "de_pie"


def _dist_cabezal(p):
    dist = {"modo": "layered",
            "n_capas": max(1, int(_num(p.get("n_capas"), 1))),
            "barras_capa": max(1, int(_num(p.get("barras_capa"), 2))),
            "gap": _r1(p.get("sep_capas") or _SEP_CAPAS_DEF),
            "sentido": "nucleo", "justify": "repartir"}
    if p.get("anidar_capas"):
        # 103A = muro de un piso: las capas van ANIDADAS. Para una figura
        # ABIERTA con patas el motor pide opt-in explicito (anidar === true),
        # justamente para no cambiarle las dims a recetas que ya existen.
        dist["anidar"] = True
    return dist


def _arranque_cabezal(c, p, donde, lado):
    arr = _num(p.get("arranque"))
    if arr > 0:
        # ARRANQUE = recorte del hormigon por la cara en la que se apoya.
        # Asi el componente escalonado nace k·s mas adentro sin tocar el
        # ancla ni la pila (ver _componentes_cabezal).
        eje = _PILA_CB.get(donde, "x")
        ref = "max" if (lado >= 0 if eje == "x" else donde == "superior")                     else "min"
        c["off_caras"] = {eje: {ref: _r1(arr)}}


def _fab_cabezales(clase, p, geo, figuras, lados, rx, ry):
    # DONDE VIVE: los dos costados (default) o el borde inferior / de coronacion.
    # SON LA MISMA PIEZA GIRADA 90° DENTRO DEL PLANO DEL MURO, no otra tipologia:
    # el lateral corre en la altura (rumbo y, de pie) apoyado en el testero; el
    # inferior corre a lo largo (rumbo x, acostada) apoyado en el borde de abajo,
    # con el lado dominante paralelo a ese borde y las patas A y C paralelas a
    # los costados -- de frente en elevacion se ve una C (usuario 2-sep).
    # El resto -- capas hacia el nucleo, 2 barras por capa a lo ancho del
    # espesor -- es identico, porque `_marcoCara` reparte por el espesor tanto
    # en la cara 'extremo' como en la 'inf'/'sup'.
    donde = str(p.get("donde") or "laterales").strip().lower()
    cara, rumbo, orient = _pose_cabezal(donde)
    fig = _pedido(p, "figura", "101A")
    par, ang = _spec_figura(figuras, fig, ["A"], [])
    comps = []
    for lado in lados:
        dist = _dist_cabezal(p)
        c = _mk_extras(_mk_base(
            "CB", fig, p["diam"], ang, "puntual", cara, lado, rumbo,
            orient, False,
            _mk_dims(par, p.get("empalme"), p.get("pata"), p["diam"],
                     patas_fijas=True), int(_pedido(p, "jerarquia", 2)),
            dist), p)
        if p.get("pata_hacia") in _SPIN_PATA:
            c["orient"] = {"spin": _SPIN_PATA[p["pata_hacia"]]}
        _arranque_cabezal(c, p, donde, lado)
        comps.append(c)
    return comps


def _fab_estribo(clase, p, geo, figuras, lados, rx, ry):
    fig = _pedido(p, "figura", "106A")
    par, ang = _spec_figura(figuras, fig,
                            ["A", "B", "C", "D", "E", "F"], [45, 45])
    lconf = _num(p.get("largo"), 40) or 40
    comps = []
    for lado in lados:
        dims = {L: {"modo": "auto"} for L in par}
        if "B" in dims:
            dims["B"] = {"modo": "fija", "valor": _r1(lconf),
                         "extremo": "centro"}
        ec = _mk_base("EC", fig, p["diam"], ang, "lineal", "lateral", 1,
                      "y", "de_pie", False, dims,
                      int(_pedido(p, "jerarquia", 1)),
                      _mk_lin(p.get("sep", 10), "y", -ry, ry,
                              p.get("tramos")))
        ec["pos_hint"] = {"x": _r1(lado * (geo["largo"] / 2.0 - geo["rec"]
                                           - lconf / 2.0))}
        comps.append(_mk_extras(ec, p))
    return comps


_FABRICAS = {"malla_vertical": _fab_malla_vertical,
             "malla_horizontal": _fab_malla_horizontal,
             "trabas": _fab_trabas, "trabas_confinamiento": _fab_trabas,
             "cabezales": _fab_cabezales, "estribo": _fab_estribo}


def _fabricar(clase, p, geo, figuras, lados):
    """Los componentes de UNA armadura: clase en malla_vertical / malla_horizontal /
    trabas / cabezales / estribo. `p` ya viene normalizado; `lados` dice en que
    cortina(s) o punta(s)."""
    rx = geo["largo"] / 2.0 - geo["rec"]
    ry = geo["alto"] / 2.0 - geo["rec"]
    fabrica = _FABRICAS.get(clase)
    if fabrica is None:
        return []
    return fabrica(clase, p, geo, figuras, lados, rx, ry)


def _paso_real(lo, hi, sep):
    """El paso que el motor va a usar DE VERDAD dentro de [lo, hi] con esa separacion.

    No es `sep`: el reparto mete N barras dentro del rango y reparte, asi que el paso
    sale de la division. Medido y verificado en dos casos independientes -- span 246
    con sep 20 da 14 barras a 18,92, y span 226 da 13 a 18,83.
    Hace falta saberlo para MOVER un reparto sin desfasarlo (ver _tc)."""
    span = float(hi) - float(lo)
    if span <= 0 or sep <= 0:
        return 0.0
    n = int(math.ceil(span / sep)) + 1
    return span / (n - 1) if n > 1 else 0.0


def _rangos_estribo(pedidos, capas):
    """Qué capas toma cada estribo, como lista de pares (a, b) en base 1.

    Default: UN estribo de la capa 1 a la última. Con una sola capa no hay paquete
    que abrazar, así que no va estribo y la lista queda vacía.
    Lo que el usuario dicte manda: «uno en 1-2 y otro en 3-4» son dos estribos."""
    if capas <= 1:
        return []
    out = []
    for par in (pedidos or []):
        if not isinstance(par, (list, tuple)) or len(par) < 2:
            continue
        a, b = int(_num(par[0])), int(_num(par[1]))
        a, b = max(1, min(a, b)), min(capas, max(a, b))
        if b > a:                       # un estribo de una sola capa no abraza nada
            out.append((a, b))
    return out or [(1, capas)]


def _diam_sep_confinamiento(est, bb, diam_mh, sep_mh):
    # El diametro del confinamiento es el de la MH, salvo que se dicte (usuario 6-sep).
    diam = _num(est.get("diam")) or _num(diam_mh) or _num(bb.get("diam"))
    sep = _num(est.get("sep")) or _num(sep_mh) or 20.0
    return diam, sep


def _confinamiento_de_punta(bo, geo, figuras, sep_mh, diam_mh, lado):
    """EC + TC de UNA punta del muro (usuario 6-sep).

    DOS ZONAS a lo largo de la altura, con la separacion de la MH y desfasadas media
    separacion entre si:
      · JMH — «junto a la malla horizontal»: en la MISMA linea que la MH.
      · EMH — «entre la malla horizontal»: en el hueco que queda entre dos de ellas.

    QUE VA EN CADA UNA, y por que no es lo mismo: en la linea de la MH la propia
    malla YA confina la capa 1 del cabezal, asi que sobra con una traba por cada capa
    SUCESIVA. Entre medio no hay nada que ayude, asi que va un ESTRIBO que toma de la
    capa 1 a la ultima, mas una traba por cada capa INTERMEDIA que el estribo no
    agarra. Con 2 capas de 2 barras -- el caso usual -- eso da una traba en JMH y un
    estribo en EMH, y las 4 barras quedan confinadas en las dos lineas. Con 3 capas:
    dos trabas en JMH, y en EMH el estribo largo (capa 1 a 3) mas una traba.

      JMH:  n-1 trabas          EMH:  1 estribo (capa 1..n)  +  n-2 trabas

    EL ESTRIBO DE 1 A n ES EL DEFAULT, NO LA UNICA FORMA. Con 4 capas se podria pedir
    dos estribos (1-2 y 3-4); cuando el usuario dicte que capas toma cada estribo,
    esto es lo que hay que variar.

    El confinamiento va en TODA la altura del muro."""
    bb = bo["barras"]
    est = bo.get("estribo") or {}
    capas = max(1, int(_num(bb.get("n_capas"), 1)))
    gap = _num(bb.get("sep_capas")) or _SEP_CAPAS_DEF
    diam, sep = _diam_sep_confinamiento(est, bb, diam_mh, sep_mh)
    ry = geo["alto"] / 2.0 - geo["rec"]
    rx = geo["largo"] / 2.0 - geo["rec"]
    cbs_jer = bo.get("_jer_cabezal") or 2
    # LARGO DEL ESTRIBO A LO LARGO DEL MURO: la distancia entre los EJES de la capa 1
    # y la ultima, MAS lo que necesita para pasar por FUERA de esas barras en vez de
    # quedar montado sobre su eje (usuario 7-sep). Ese margen es medio diametro de
    # cabezal + medio de estribo por punta, o sea la suma de los dos diametros.
    # ANTES eran (capas-1)*gap + 30, un margen inventado: con 2 capas @15 daba 45, y
    # el usuario lo leyo tal cual -- «asumiria que los cabezales son de separacion 45
    # y 3 capas, pero en este caso tenemos 2».
    # EL MARGEN SON DOS DIAMETROS DE ESTRIBO, NO UNO (medido 7-sep). El calculo
    # geometrico -- medio cabezal + medio estribo por punta, o sea φcab + φest -- daba
    # 18,2 y el estribo salia MORDIENDO la capa 2: medido contra el motor, el trazo
    # cubria 17,2 de los 18,2 escritos, asi que dejaba 1,6 de holgura en la punta de
    # afuera y solo 0,6 en la de adentro. El centimetro que falta se lo comen los
    # dobleces del marco. Se compensa con un φest mas, y las dos holguras quedan en
    # 1,6. (Es una correccion MEDIDA sobre el trazo real, no una formula nueva.)
    rangos = _rangos_estribo(est.get("capas"), capas)
    comps = []

    def _largo_estribo(a, b):
        """Lo que mide un estribo que va de la capa `a` a la `b`, en cm."""
        return _num(bo.get("largo")) or _r1((b - a) * gap
                                            + (_num(bb.get("diam")) + 2 * diam) / 10.0)

    # LA FASE SE CORRE EN LOS DOS EXTREMOS, NO EN UNO (medido en el motor 7-sep).
    # El reparto mete N barras DENTRO del rango, asi que mover solo `from` acorta el
    # tramo y cambia el PASO: con from=-143/to=153 el estribo arrancaba 10 cm mas
    # abajo pero avanzaba de a 19,7 contra los 19,1 de la MH, y a la tercera barra ya
    # se le habia montado encima -- por eso el usuario lo vio JUNTO a la malla y no
    # entre medio. Corriendo los dos extremos el paso es IDENTICO y el desfase se
    # mantiene parejo. Y se corre HACIA ADENTRO en los dos, no hacia arriba: correr
    # los dos extremos en el mismo sentido sacaba el ultimo estribo fuera del
    # hormigon (lo cazo el test de motor: y=160,5 con el muro terminando en 155).
    # Metido por las dos puntas, la zona EMH queda estrictamente ENTRE las barras
    # extremas de la MH, que es donde tiene que estar.
    # LA MEDIA SEPARACION QUE SEPARA LAS DOS ZONAS ES MEDIO PASO REAL, no medio `sep`.
    # Con sep/2 el estribo quedaba a 18,83 contra los 18,92 de la malla y se corria un
    # centimetro a lo largo de la altura; con paso/2 el paso queda IDENTICO y el
    # estribo cae exactamente entre dos barras de malla en todo el muro.
    paso_zona = _paso_real(-ry, ry, sep)

    def _zona(emh, tramos=None):
        f = (paso_zona / 2.0) if emh else 0.0
        return _mk_lin(sep, "y", -ry + f, ry - f, tramos)

    # DONDE ESTA DE VERDAD LA PRIMERA CAPA (medido 7-sep). No esta en la linea de
    # recubrimiento: el motor apoya el cabezal en su cara descontando (a) las barras
    # de los niveles de jerarquia que tiene por debajo y (b) su propio radio. Con
    # jerarquia 2 debajo va la malla, asi que la capa 0 queda en
    #     rx - φmalla - φcabezal/2
    # Verificado: muro de 400 rec 2, φ22 sobre malla φ10 -> 198 - 1,0 - 1,1 = 195,9,
    # que es exactamente donde el motor la puso.
    # SIN ESTO EL ESTRIBO SALIA CORRIDO 2,1 CM HACIA AFUERA -- el usuario lo vio: "el
    # EC me lo desplazo un poco". Las holguras quedaban 3,70 por fuera y -0,50 por
    # dentro, o sea mordiendo la capa 2 de nuevo, y asomaba 1,6 cm de la linea de
    # recubrimiento.
    pila = (_num(diam_mh) / 10.0) if int(_num(cbs_jer, 2)) > 1 else 0.0
    x0 = rx - pila - _num(bb.get("diam")) / 20.0

    def _x_de_capa(k):
        """cm del eje de la capa k (0 = la de mas afuera), medidos desde el testero."""
        return _r1(lado * (x0 - k * gap))

    def _ec(a, b):
        """El estribo que abraza de la capa `a` a la `b` (base 1)."""
        lconf = _largo_estribo(a, b)
        e = dict(est, diam=diam, sep=sep, largo=lconf)
        c = _fabricar("estribo", e, geo, figuras, [lado])[0]
        # El reparto se REESCRIBE para desfasarlo a EMH, asi que lo que el usuario
        # haya dictado (multi-@ por tramos, anidado) tiene que viajar: si no, moverlo
        # media separacion se lo comeria en silencio.
        anid = (c.get("distribucion") or {}).get("anidar")
        c["distribucion"] = _zona(True, est.get("tramos"))
        if anid is not None:
            c["distribucion"]["anidar"] = anid
        # DONDE SE CENTRA. Con el largo DERIVADO se centra entre las dos capas que
        # abraza -- asi la holgura queda pareja en las dos puntas (medido: 1,6 y 1,6)
        # y, con varios estribos, el de mas adentro se corre solo hacia el nucleo.
        # Con el largo DICTADO por el usuario manda la lectura clasica: ese numero es
        # el LARGO CONFINADO medido desde el testero, asi que el estribo arranca en la
        # linea de recubrimiento y crece hacia adentro. Centrarlo sobre el paquete con
        # un largo dictado mucho mayor lo sacaba del hormigon -- lo cazo el test de
        # motor con un `largo` de 40 sobre un paquete de 15 (x hasta -267 en un muro
        # que termina en -255).
        c["pos_hint"] = {"x": _r1(lado * (x0 - (a - 1) * gap - lconf / 2.0
                                          + _num(bb.get("diam")) / 20.0))
                         if _num(bo.get("largo")) else
                         _r1(lado * (x0 - ((a - 1) + (b - 1)) / 2.0 * gap))}
        c["_zona"] = "EMH"
        c["_capas"] = [a, b]
        return c

    def _tc(k, emh):
        """Una traba de confinamiento sentada en la capa k, subiendo por la altura.

        POSE: CARA 'extremo' RUMBO z -- la logica del cabezal, girada al plano
        horizontal. Es el TERCER intento y esta medido contra la geometria REAL del
        gancho sismico (135/135), porque los dos anteriores se midieron contra la
        tabla de respaldo (dobleces de 45) y por eso engañaron:
          . reparto lineal con la pose de la traba de muro -> el ancla en Y anulaba
            el reparto: salia UNA barra pegada arriba.
          . arreglo con orient.spin=90 -> el spin gira SOLO los ganchos sobre el eje
            del cuerpo, no la figura entera: con los arcos reales del gancho la
            pieza quedaba TORCIDA (medido: Δy=8,8 y Δz=8,8 A LA VEZ -- la "figura
            incoherente en un plano inclinado" del JSON del usuario, 8-sep).
        Con cara 'extremo' la figura queda PLANA en el plano horizontal (Δy=0 con
        TODOS los puntos), el cuerpo cruza el espesor (Δz=14) y los ganchos abren
        hacia el nucleo: la forma se ve en la SECCION, que es lo que pidio el
        usuario. El ancla vive en X y el reparto en Y, asi que no pelean.

        LA CAPA SE ALCANZA CON off_caras, no con pos_hint: el ancla de una cara no
        es un dato libre (mismo criterio que el cabezal escalonado). El cuerpo
        natural cae en rx - φ/2 (medido: 197,0 con rx 197,5 y φ10) y el recorte lo
        corre exacto a su capa (off 16,6 -> cuerpo en 180,4, clavado).

        Y CON LOS GANCHOS EN HORIZONTAL YA NO CUELGA NADA HACIA ABAJO: la traba JMH
        arranca en la MISMA linea que la malla, sin margen de gancho ni saltos de
        paso. El desfase que reporto el usuario ("parte bien arriba y se va
        corriendo") muere aqui de raiz.

        El ANCHO es el del estribo -- espesor menos dos recubrimientos -- porque los
        dos abrazan el cabezal y no la malla."""
        fig = _pedido(est, "figura_traba", "103B")
        par, ang = _spec_figura(figuras, fig, ["A", "B", "C"], [45, 45])
        dims = {L: {"modo": "auto"} for L in par}
        cuerpo = _lado_que_corre(par)
        if cuerpo:
            dims[cuerpo] = {"modo": "fija", "valor": _r1(_ancho_confinado(geo))}
        c = _mk_base("TC", fig, diam, ang, "lineal", "extremo", lado, "z",
                     "volteada", True, dims, 1, _zona(emh))
        off = _r1((rx - diam / 20.0) - (x0 - k * gap))
        c["off_caras"] = {"x": {("max" if lado > 0 else "min"): off}}
        c["_zona"] = "EMH" if emh else "JMH"
        c["_capa"] = k + 1
        return c

    # --- JMH: en la linea de la MH. La malla ya confina la capa 1, asi que va una
    #     traba por cada capa SIGUIENTE. Esta columna no mira los estribos.
    for k in range(1, capas):
        comps.append(_tc(k, False))

    # --- EMH: los estribos, y las trabas que ellos NO cubren.
    #
    # AQUI NO HAY RAMAS, Y ESE ES EL PUNTO (usuario 7-sep). Los dos casos que planteo
    # -- 4 capas con estribos 1-2 y 3-4 (sin trabas) contra un estribo 1-4 con trabas
    # en 2 y 3 -- no son dos reglas: son la MISMA consecuencia de donde quedaron los
    # estribos. UN ESTRIBO CONFINA LAS CAPAS DE SUS DOS EXTREMOS, asi que:
    #
    #     trabas EMH = las capas que no son extremo de ningun estribo
    #
    # Con eso la configuracion la dicta el usuario poniendo estribos y las trabas se
    # DEDUCEN, sin agregar una rama por cada forma nueva. Y el caso de una sola capa
    # deja de ser la excepcion escrita a mano que era hasta hoy: sin estribo no hay
    # ninguna capa tomada, asi que sale su traba sola.
    tomadas = set()
    for (a, b) in rangos:
        tomadas.add(a)
        tomadas.add(b)
        comps.append(_ec(a, b))
    for k in range(capas):
        if (k + 1) not in tomadas:
            comps.append(_tc(k, True))
    return comps


# ---------------------------------------------------------------------------
# REGLAS DE ARMADO — la inteligencia del sistema, con override (31-ago)
# ---------------------------------------------------------------------------
# Son relaciones ENTRE armaduras que ninguna ficha puede expresar por separado:
# la malla vertical depende de si hay cabezales, la grilla de trabas depende de
# las separaciones de las mallas, la jerarquia depende de que cortina va primero.
#
# CONTRATO DE CADA REGLA: mira la receta entera, y toca SOLO lo que el usuario no
# fijo. Cada una lleva escrita su condicion de «no lo toco el usuario»; si el dato
# vino dictado, la regla se abstiene. Asi el sistema es inteligente por defecto y
# obediente cuando se le manda.
def _por_tip(comps, *tips):
    return [c for c in comps if c.get("tipologia") in tips]


def _regla_jerarquias(comps):
    """MH contra la cara, MV replegada dentro, trabas sobre las dos.

    LA MH CONTIENE A LA MV (regla de la casa, usuario 1-sep). Hasta hoy esto estaba
    AL REVES en el codigo -MV 1 y MH 2- y el documento de conocimiento tambien lo
    decia mal, asi que el asistente tendia a poner la MH en jerarquia 2 y el usuario
    lo notaba muro tras muro. Se invierte en el MURO PERIMETRAL, pero la plataforma
    no sabe si un muro lo es: eso lo dicta el usuario y entonces manda su jerarquia.

    NO TOCA si las mallas ya vienen con jerarquias DISTINTAS entre si: eso es
    senal de que alguien las diferencio a proposito (el usuario dicta cual cortina
    va contra la cara — es decision de proyecto, no nuestra)."""
    mv, mh = _por_tip(comps, "MV"), _por_tip(comps, "MH")
    if not (mv and mh):
        return None
    jers = {c.get("jerarquia", 1) for c in mv} | {c.get("jerarquia", 1) for c in mh}
    dictadas = any(c.get("_jer_dictada") for c in mv + mh) or len(jers) > 1
    if not dictadas:
        for c in mh:
            c["jerarquia"] = 1
        for c in mv:
            c["jerarquia"] = 2
        jers = {1, 2}
    # LA TRABA VA SOBRE LAS DOS MALLAS SIEMPRE, tambien cuando el usuario dicto
    # las jerarquias de las cortinas: su nivel se DERIVA del de ellas (una traba
    # que se apoye por debajo de una malla no amarra nada). Se abstiene solo si el
    # usuario dicto la jerarquia de la traba misma.
    for c in _por_tip(comps, "TR"):
        if not c.get("_jer_dictada"):
            c["jerarquia"] = max(jers) + 1
    if dictadas:
        return None
    return "malla horizontal contra la cara (jer.1), vertical replegada dentro (jer.2)"


def _regla_cabezal_borde_en_la_mv(comps, geo):
    """EL CABEZAL DE CORONACION Y EL DE BORDE INFERIOR VAN DENTRO DE LA MV.

    Dictado por el usuario (3-sep) como dos numeros -- "jerarquia 2 si es perimetral
    y jerarquia 3 si es un muro usual" -- pero es UNA sola regla, y conviene
    escribirla asi porque los dos numeros SALEN de ella: el cabezal de borde se apoya
    un nivel MAS ADENTRO que la malla vertical.
      . muro usual   -> MH=1, MV=2  ->  cabezal 3
      . perimetral   -> MV=1, MH=2  ->  cabezal 2
    Escrita con los numeros a mano habria que volver a preguntar si el muro es
    perimetral en un segundo lugar, y los dos podrian desincronizarse. Derivandola de
    la MV no: si manana cambia la jerarquia de las cortinas, el cabezal la sigue.

    NO TOCA los cabezales LATERALES (esos se quedan en 2) ni los que traigan la
    jerarquia dictada por el usuario."""
    bordes = [c for c in _por_tip(comps, "CB") if c.get("_cb_borde")]
    mvs = _por_tip(comps, "MV")
    if not (bordes and mvs):
        return None
    nivel = max(int(_num(c.get("jerarquia"), 1)) for c in mvs) + 1
    tocado = False
    for c in bordes:
        if c.get("_jer_dictada") or int(_num(c.get("jerarquia"))) == nivel:
            continue
        c["jerarquia"] = nivel
        tocado = True
    return ("el cabezal de borde quedo en jerarquia %d, dentro de la malla vertical"
            % nivel) if tocado else None


def _zona_de_borde(comps):
    """Cuanto ocupa el paquete de cabezales medido desde el testero hacia adentro:
    las capas se apilan hacia el nucleo separadas por su gap."""
    cbs = _por_tip(comps, "CB")
    if not cbs:
        return 0.0
    z = 0.0
    for c in cbs:
        d = c.get("distribucion") or {}
        z = max(z, (max(1, int(_num(d.get("n_capas"), 1))) - 1) * _num(d.get("gap"), 4))
    return z


def _margen_borde(comps, geo, holgura=0.0):
    """Desde donde puede empezar la malla: la punta util menos el paquete de
    cabezales, menos la holgura pedida (o una separacion si no se pidio)."""
    zona = _zona_de_borde(comps)
    if not zona:
        return None
    rx = geo["largo"] / 2.0 - geo["rec"]
    return rx - zona - holgura


def _regla_mv_esquiva_cabezales(comps, geo):
    """La malla vertical no reparte barras sobre los cabezales.

    El abanico de la MV corre a lo largo del muro; donde hay cabezales esa zona ya
    esta armada, y repetir malla ahi es fierro de mas (reportado por el usuario).
    Se recorta el rango por ambas puntas la profundidad del paquete + una
    separacion, para que la primera barra de malla caiga limpia al lado.

    NO TOCA si no hay cabezales."""
    zona = _zona_de_borde(comps)
    mvs = _por_tip(comps, "MV")
    if not (zona and mvs):
        return None
    rx = geo["largo"] / 2.0 - geo["rec"]
    recorte = None
    for c in mvs:
        d = (c.get("distribucion") or {}).get("rango")
        if not isinstance(d, dict) or d.get("eje") != "x":
            continue
        # La HOLGURA la manda el usuario cuando la dicta («el primer vertical a 10
        # cm del cabezal»); si no dice nada, se usa una separacion de malla.
        holgura = _num(c.get("_holgura")) or _num(d.get("sep"), 20)
        lim = _r1(max(rx * 0.25, rx - zona - holgura))   # nunca colapsar el abanico
        d["from"], d["to"] = -lim, lim
        recorte = _r1(rx - lim)
    return ("la malla vertical arranca a %g cm de cada punta para no repetirse "
            "sobre los cabezales" % recorte) if recorte else None


def _tramo_libre(comps, mvs, geo):
    # el tramo libre ya calculado para la MV manda; si no hay MV, se calcula igual
    lim = None
    for c in mvs:
        r = (c.get("distribucion") or {}).get("rango")
        if isinstance(r, dict) and r.get("eje") == "x":
            lim = _num(r.get("to"))
            break
    if lim is None:
        m = _margen_borde(comps, geo, 0.0)
        lim = _r1(m) if m else None
    return lim


def _regla_traba_entre_cabezales(comps, geo):
    """La traba de MURO solo cose la malla corriente: el borde tiene su propio
    confinamiento, asi que la traba no se mete sobre los cabezales (usuario
    31-ago). Su abanico se acota al mismo tramo libre que la malla vertical.

    NO TOCA si no hay cabezales."""
    trs = _por_tip(comps, "TR")
    mvs = _por_tip(comps, "MV")
    if not (trs and _zona_de_borde(comps)):
        return None
    lim = _tramo_libre(comps, mvs, geo)
    if not lim:
        return None
    tocada = False
    for c in trs:
        r = (c.get("distribucion") or {}).get("rango")
        if isinstance(r, dict) and r.get("eje") == "x" and _num(r.get("to")) > lim:
            r["from"], r["to"] = -lim, lim
            tocada = True
    return "las trabas de muro quedaron entre los cabezales" if tocada else None


def _multiplo_cercano(valor, base, mini):
    """El multiplo de `base` mas cercano a `valor`, nunca bajo `mini`."""
    if base <= 0:
        return valor
    n = max(1, int(round(valor / base)))
    while n * base < mini:
        n += 1
    return _r1(n * base)


def _regla_trabas_en_los_cruces(comps):
    """La traba amarra donde la malla se cruza: su grilla cae en multiplos de las
    separaciones de MV (horizontal) y MH (vertical), y arranca donde arrancan las
    mallas.

    NO TOCA si la grilla pedida YA es multiplo de esas separaciones (es decir, si
    el usuario dio numeros que cuadran, se respetan tal cual)."""
    # SOLO la traba de MURO: la de confinamiento sigue la separacion apretada del
    # estribo del borde, no la trama de la malla (correccion del usuario 31-ago).
    tcs = _por_tip(comps, "TR")
    mv, mh = _por_tip(comps, "MV"), _por_tip(comps, "MH")
    if not tcs or not (mv or mh):
        return None
    sep_mv = _num(_rango_del_primero(mv).get("sep")) if mv else 0
    sep_mh = _num(_rango_del_primero(mh).get("sep")) if mh else 0
    r_mv = _rango_del_primero(mv)
    ajustada = False
    for c in tcs:
        ajustada = _alinear_traba(c, sep_mv, sep_mh, r_mv) or ajustada
    return "las trabas se alinearon con los cruces de la malla" if ajustada else None


def _rango_del_primero(comps):
    return ((comps[0].get("distribucion") or {}).get("rango") or {}) if comps else {}


def _al_multiplo(r, sep_malla):
    """Lleva el paso del rango al multiplo de la malla. True si lo cambio."""
    nuevo = _multiplo_cercano(_num(r.get("sep"), 40), sep_malla, sep_malla)
    if nuevo != _num(r.get("sep")):
        r["sep"] = nuevo
        return True
    return False


def _alinear_traba(c, sep_mv, sep_mh, r_mv):
    ajustada = False
    d = c.get("distribucion") or {}
    r1, r2 = d.get("rango"), d.get("rango2")
    if isinstance(r1, dict) and sep_mv:
        ajustada = _al_multiplo(r1, sep_mv)
        if r_mv.get("from") is not None:      # arrancar donde arranca la MV
            r1["from"], r1["to"] = r_mv["from"], r_mv["to"]
    if isinstance(r2, dict) and sep_mh:
        ajustada = _al_multiplo(r2, sep_mh) or ajustada
    return ajustada


def _aplicar_reglas(receta):
    """Todas las reglas sobre la receta ya armada. Devuelve los avisos de las que
    hicieron algo, para que el asistente lo cuente y el usuario pueda mandar lo
    contrario."""
    comps = receta.get("componentes") or []
    if not comps:
        return []
    geo = _geo_de(receta)
    avisos = []
    for regla in (lambda: _regla_jerarquias(comps),
                  lambda: _regla_cabezal_borde_en_la_mv(comps, geo),
                  lambda: _regla_mv_esquiva_cabezales(comps, geo),
                  lambda: _regla_traba_entre_cabezales(comps, geo),
                  lambda: _regla_trabas_en_los_cruces(comps)):
        try:
            msg = regla()
        except Exception as exc:          # una regla nunca puede romper el muro
            log.warning("asistente: regla de armado fallo: %s", exc)
            msg = None
        if msg:
            avisos.append(msg)
    for c in comps:
        c.pop("_jer_dictada", None)      # marcadores internos: no viajan
        c.pop("_holgura", None)
    return avisos


def _cortinas_mv(spec, mv, inicia, termina):
    """(cortina 1, cortina 2) de la malla vertical.

    LA MV DEPENDE DE DONDE VIVE EL MURO, y las dos cortinas pueden ser DISTINTAS."""
    f1, f2 = _figura_mv(inicia, termina, bool(spec.get("mv_asimetrica")))
    mv1, mv2 = dict(mv), dict(mv)
    if not _dictado(mv, "figura"):
        mv1["figura"], mv2["figura"] = f1, f2
    if not _dictado(mv, "empalme") and _lleva_empalme(inicia, termina):
        mv1["empalme"] = mv2["empalme"] = _empalme_auto(mv.get("diam"))
    # LOS QUIEBRES VAN ABAJO POR DEFECTO, y solo el muro que CORONA los sube
    # (usuario 7-sep: «debiera priorizar que vayan abajo, salvo que el usuario le
    # diga que es muro de termino»). Antes se lo exigia al naciente EXPLICITO, asi
    # que una MV con la figura dictada y sin condicion salia como si coronara.
    # Es la MISMA condicion que decide el empalme -- el que no corona, empalma y
    # lleva los quiebres abajo -- y por eso se escribe igual.
    # En el muro de un piso da False, que es lo que corresponde: ahi la figura es
    # la 104B y manda la regla de la MH (la cortina opuesta rotada).
    mv1["volteada"] = mv2["volteada"] = not termina
    return mv1, mv2


def _mallas_y_trabas(spec, geo, figuras, inicia, termina):
    doble = bool(spec.get("doble_malla", True))
    comps = []
    mv, mh = spec["malla_vertical"], spec["malla_horizontal"]
    mv1 = mv2 = mv
    if mv:
        mv1, mv2 = _cortinas_mv(spec, mv, inicia, termina)
    for lado in ([1, -1] if doble else [1]):
        if mv:
            comps += _fabricar("malla_vertical", mv1 if lado == 1 else mv2,
                               geo, figuras, [lado])
        if mh:
            comps += _fabricar("malla_horizontal", mh, geo, figuras, [lado])
    return comps + _trabas_receta(spec, geo, figuras, doble)


def _trabas_receta(spec, geo, figuras, doble):
    mv, mh = spec["malla_vertical"], spec["malla_horizontal"]
    tr = spec.get("trabas")
    if doble and tr and (mv or mh):
        return _fabricar("trabas", tr, geo, figuras, [1])
    return []


def _partes_cabezal(bo, inicia, termina):
    # LA FIGURA Y LA PATA SALEN DE DONDE VIVE EL MURO, no de un default suelto:
    # 103A si arranca y corona (y ahi las capas anidan), 102A con la pata abajo
    # si solo arranca, 102A con la pata arriba si solo corona, 101A recta si es
    # intermedio. Lo que el usuario dicte manda sobre todo esto.
    fig_cb, pata_hacia, anida = _figura_cabezal(inicia, termina)
    partes = []
    for parte in _componentes_cabezal(bo["barras"]):
        if not _dictado(parte, "figura"):
            parte["figura"] = fig_cb
            parte["pata_hacia"] = pata_hacia
            parte["anidar_capas"] = anida
        if not _dictado(parte, "empalme") and _lleva_empalme(inicia, termina):
            parte["empalme"] = _empalme_auto(parte.get("diam"))
        partes.append(parte)
    return partes


def _cabezal_de_borde(bo, parte, donde):
    """El cabezal de coronacion o de borde inferior NO es el lateral girado y
    ya: corre ACOSTADO a lo largo del muro, asi que la logica del arranque no
    le aplica. Dos diferencias, las dos dictadas por el usuario (3-sep):
      . SIN EMPALME. El empalme es el arranque del piso de arriba y lo lleva
        el que sigue subiendo; este corre horizontal y no sube a ninguna
        parte -- igual que la MH.
      . FIGURA 103A por default, que es la que CIERRA el muro por ese borde.
    La jerarquia no se toca aca: la fija _regla_cabezal_borde_en_la_mv, que
    necesita ver en que nivel quedo la malla vertical."""
    p2 = dict(parte, donde=donde)
    p2.pop("empalme", None)
    p2.pop("pata_hacia", None)
    if not _dictado(bo["barras"], "figura"):
        p2["figura"] = "103A"
        p2["anidar_capas"] = False
    return p2


def _cabezales_laterales(bo, partes, geo, figuras, mh):
    # laterales = los dos testeros, y el estribo de borde va con ELLOS (el orden
    # CB/EC por punta es el que ve el usuario en el listado). inferior y
    # superior son un solo borde cada uno y no llevan estribo.
    est = bo.get("estribo")
    comps = []
    for lado in (1, -1):
        for parte in partes:
            comps += _fabricar("cabezales", dict(parte, donde="laterales"),
                               geo, figuras, [lado])
        if est:
            comps += _confinamiento_de_punta(
                bo, geo, figuras,
                (mh or {}).get("sep"), (mh or {}).get("diam"), lado)
    return comps


def _cabezales_de_borde(bo, partes, dondes, geo, figuras):
    comps = []
    for donde in dondes:
        if donde == "laterales":
            continue
        lado = -1 if donde == "inferior" else 1
        for parte in partes:
            c0 = len(comps)
            comps += _fabricar("cabezales", _cabezal_de_borde(bo, parte, donde),
                               geo, figuras, [lado])
            for c in comps[c0:]:
                c["_cb_borde"] = True
    return comps


def _cabezales_receta(bo, geo, figuras, mh, inicia, termina):
    partes = _partes_cabezal(bo, inicia, termina)
    dondes = bo.get("donde") or ["laterales"]
    comps = []
    if "laterales" in dondes:
        comps += _cabezales_laterales(bo, partes, geo, figuras, mh)
    comps += _cabezales_de_borde(bo, partes, dondes, geo, figuras)
    return comps


def _construir_receta_muro(spec: dict, figuras=None, receta_actual=None) -> dict:
    """Ficha normalizada -> receta, delegando cada armadura a _fabricar.

    `receta_actual` es el muro abierto en el editor: de ahi sale el hormigon
    cuando la ficha no lo trae (ver _normalizar_ficha)."""
    spec = _normalizar_ficha(spec, receta_actual)
    geo = _geo_de({"geometria": spec["geometria"]})
    inicia, termina = _condicion(spec)
    comps = _mallas_y_trabas(spec, geo, figuras, inicia, termina)
    bo = spec.get("bordes")
    if bo:
        comps += _cabezales_receta(bo, geo, figuras, spec["malla_horizontal"],
                                   inicia, termina)
    receta = {
        "tipo": "muro",
        "geometria": {"largo": _r1(geo["largo"]), "alto": _r1(geo["alto"]),
                      "ancho": _r1(geo["esp"]),
                      "recub_sup": _r1(geo["rec"]), "recub_inf": _r1(geo["rec"]),
                      "recub_lat": _r1(geo["rec"])},
        "componentes": comps,
    }
    receta["_avisos_reglas"] = _aplicar_reglas(receta)
    return receta


# ---------------------------------------------------------------------------
# OPERAR BARRAS — la 2a herramienta: el asistente deja de ser solo un generador
# de muros y pasa a OPERAR los controles del editor (exigencia del usuario
# 31-ago: acceso a todos los controles, modificarlos segun se le pida).
# Schema PLANO y sin uniones: los dos topes de la API ya mordieron una vez
# (16 uniones · gramatica compilada) y el test los vigila.
# ---------------------------------------------------------------------------
TOOL_OPERAR = {
    "name": "operar_barras",
    "description": (
        "Opera sobre el muro que YA esta en el editor: agrega, edita o quita "
        "barras puntuales. Usala cuando el usuario pida cambios sobre lo "
        "existente (cambia, agrega, quita, sube, esa barra...). El listado "
        "numerado de barras viene al final del mensaje del usuario: `barra` es "
        "ese numero. En los campos, 0 o \"\" = no tocar; -1 = quitar el valor. "
        "Para armar un muro completo desde cero usa proponer_muro."),
    "input_schema": {
        "type": "object", "additionalProperties": False,
        "required": ["cambios"],
        "properties": {
            "cambios": {
                "type": "array",
                "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["accion", "barra"],
                    "properties": {
                        "accion": {"type": "string",
                                   "enum": ["agregar", "editar", "quitar"]},
                        "barra": {"type": "integer",
                                  "description": "numero del listado (editar/"
                                                 "quitar); 0 al agregar"},
                        "armadura": {"type": "string",
                                     "description": "solo al agregar: "
                                                    "malla_vertical, malla_horizontal, "
                                                    "trabas (de muro), "
                                                    "trabas_confinamiento (del borde), "
                                                    "cabezales o estribo"},
                        "lados": {"type": "string",
                                  "description": "al agregar: 'ambas' (las dos "
                                                 "cortinas/puntas), '1' o '-1'. "
                                                 "\"\" = ambas"},
                        "diam": {"type": "number", "description": "phi mm; 0 = no tocar"},
                        "sep": {"type": "number", "description": "@ cm (sx en trabas); 0 = no tocar"},
                        "sep2": {"type": "number", "description": "sy de trabas; 0 = no tocar"},
                        "figura": {"type": "string", "description": "codigo del catalogo; \"\" = no tocar"},
                        "jerarquia": {"type": "integer", "description": "0 = no tocar"},
                        "empalme": {"type": "number", "description": "cm al lado que corre; 0 = no tocar, -1 = quitar"},
                        "pata": {"type": "number", "description": "cm; 0 = no tocar, -1 = volver a auto"},
                        "color": {"type": "string", "description": "nombre o hex; \"\" = no tocar"},
                        "suf": {"type": "string", "description": "sufijo de marca; \"\" = no tocar"},
                        "recub": {"type": "number", "description": "recubrimiento propio cm; 0 = no tocar, -1 = quitar"},
                        "giro_patas": {"type": "integer", "description": "0/90/180/270; -1 = no tocar"},
                        "espejo": {"type": "integer",
                                   "description": "1 = reflejar la barra (media "
                                                  "vuelta: los ganchos quedan en "
                                                  "espejo, p.ej. «rotala en torno a "
                                                  "Z»); 0 = quitar el espejo; -1 = "
                                                  "no tocar"},
                        "lado_dominante": {"type": "string", "description": "letra; \"\" = no tocar"},
                        "anidar": {"type": "integer", "description": "1 si, 0 no, -1 no tocar"},
                        "barras_capa": {"type": "integer", "description": "0 = no tocar"},
                        "n_capas": {"type": "integer", "description": "0 = no tocar"},
                        "sep_capas": {"type": "number", "description": "cm entre capas (gap); 0 = no tocar"},
                        "largo": {"type": "number", "description": "largo del estribo de borde cm; 0 = no tocar"},
                        "tramos": {"type": "array",
                                   "items": {"type": "object",
                                             "additionalProperties": False,
                                             "required": ["long", "sep"],
                                             "properties": {
                                                 "long": {"type": "number"},
                                                 "sep": {"type": "number"}}},
                                   "description": "reparto multi-@; [] = no tocar"},
                    },
                },
            },
        },
    },
}

_CLASE_DE_TIP = {"MV": "malla_vertical", "MH": "malla_horizontal",
                 "TR": "trabas", "TC": "trabas_confinamiento",
                 "CB": "cabezales", "EC": "estribo"}


def _cambiar_figura(c, fig, figuras, dims, corre):
    """La figura nueva con sus dims en auto; el empalme del lado que corre viaja.
    Devuelve (dims, corre) de la figura nueva."""
    par, ang = _spec_figura(figuras, fig, list(dims.keys()) or ["A"], [])
    c["figura"], c["angulos"] = fig, ang
    viejo = dims.get(corre, {}) if corre else {}
    dims = c["dims"] = {L: {"modo": "auto"} for L in par}
    corre = _corre_de(fig, par)
    if corre and viejo.get("delta"):
        dims[corre]["delta"] = viejo["delta"]
        dims[corre]["extremo"] = viejo.get("extremo", "fin")
    # Y EL DOMINANTE VIAJA CON LA FIGURA. Sin esto el motor vuelve a su cascada
    # -- que en la 103C elige B, la pata -- y la estira a lo largo de la altura.
    if _MV_LADO_CORRE.get(fig):
        c["lado_dominante"] = _MV_LADO_CORRE[fig]
    elif c.get("lado_dominante"):
        del c["lado_dominante"]
    return dims, corre


def _editar_reparto(c, d, cb):
    if _num(cb.get("diam")) > 0:
        c["diam"] = _num(cb.get("diam"))
    if _num(cb.get("sep")) > 0:
        sep = _r1(cb.get("sep"))
        d["sep"] = sep
        if isinstance(d.get("rango"), dict):
            d["rango"]["sep"] = sep
        if d.get("zonas"):
            d["zonas"][0]["sep"] = sep
    if _num(cb.get("sep2")) > 0 and isinstance(d.get("rango2"), dict):
        d["rango2"]["sep"] = _r1(cb.get("sep2"))
    if int(_num(cb.get("jerarquia"))) > 0:
        c["jerarquia"] = int(_num(cb.get("jerarquia")))
        c["_jer_dictada"] = True


def _editar_empalme(dims, cb, corre):
    emp = _num(cb.get("empalme"))
    if emp > 0 and corre:
        dims.setdefault(corre, {"modo": "auto"})
        dims[corre]["delta"] = _r1(emp)
        dims[corre]["extremo"] = "fin"
    elif emp == -1 and corre and isinstance(dims.get(corre), dict):
        dims[corre].pop("delta", None)
        dims[corre].pop("extremo", None)


def _editar_patas(dims, cb, corre):
    pata = _num(cb.get("pata"))
    if pata > 0:
        for L in dims:
            if L != corre:
                dims[L] = {"modo": "fija", "valor": _r1(pata)}
    elif pata == -1:
        for L in dims:
            if L != corre:
                dims[L] = {"modo": "auto"}


def _editar_aspecto(c, cb):
    esp = int(_num(cb.get("espejo"), -1))
    if esp in (0, 1):
        # «Rotar en torno a Z» / «ganchos en espejo» = el bit espejo de la POSE,
        # no el giro de patas (el modelo confundio los dos el 31-ago y roto las
        # mallas sobre su propio eje).
        c.setdefault("pose", {})["espejo"] = bool(esp)
        c["espejo"] = bool(esp)
    col = _hex_color(cb.get("color"))
    if col:
        c["color"] = col
    if str(cb.get("suf") or "").strip():
        c["suf_tipo"] = str(cb["suf"]).strip()
    rec = _num(cb.get("recub"))
    if rec > 0:
        c["recub_override"] = _r1(rec)
    elif rec == -1:
        c["recub_override"] = None


def _anidar_del_cambio(cb):
    return (int(_num(cb.get("anidar"), -1))
            if int(_num(cb.get("anidar"), -1)) in (0, 1) else None)


def _editar_capas(d, cb):
    if int(_num(cb.get("barras_capa"))) > 0:
        d["barras_capa"] = int(_num(cb.get("barras_capa")))
    if int(_num(cb.get("n_capas"))) > 0:
        d["n_capas"] = int(_num(cb.get("n_capas")))
    if _num(cb.get("sep_capas")) > 0:
        d["gap"] = _r1(cb.get("sep_capas"))


def _editar_largo_ec(c, cb, dims, geo):
    if _num(cb.get("largo")) > 0 and c.get("tipologia") == "EC":
        lconf = _num(cb.get("largo"))
        if "B" in dims:
            dims["B"] = {"modo": "fija", "valor": _r1(lconf), "extremo": "centro"}
        signo = 1 if _num((c.get("pos_hint") or {}).get("x"), c.get("lado", 1)) >= 0 else -1
        c["pos_hint"] = {"x": _r1(signo * (geo["largo"] / 2.0 - geo["rec"] - lconf / 2.0))}


def _editar_tramos(d, cb):
    tramos = [t for t in (cb.get("tramos") or []) if isinstance(t, dict)]
    if tramos and isinstance(d.get("rango"), dict):
        d["rango"]["tramos"] = [{"long": _r1(t.get("long")), "sep": _r1(t.get("sep"))}
                                for t in tramos if _num(t.get("long")) and _num(t.get("sep"))]


def _editar_comp(c, cb, geo, figuras):
    """Aplica al componente los campos no-vacios del cambio, escribiendo lo MISMO
    que escribiria el panel (dims/distribucion/orient), no campos inventados."""
    d = c.setdefault("distribucion", {})
    dims = c.setdefault("dims", {})
    corre = _corre_de(c.get("figura"), list(dims.keys()))

    fig = str(cb.get("figura") or "").strip().upper()
    if fig:
        dims, corre = _cambiar_figura(c, fig, figuras, dims, corre)

    _editar_reparto(c, d, cb)
    _editar_empalme(dims, cb, corre)
    _editar_patas(dims, cb, corre)
    _editar_aspecto(c, cb)

    _mk_extras(c, {"lado_dominante": cb.get("lado_dominante"),
                   "giro_patas": int(_num(cb.get("giro_patas"), -1)),
                   "anidar": _anidar_del_cambio(cb),
                   "color": ""})

    _editar_capas(d, cb)
    _editar_largo_ec(c, cb, dims, geo)
    _editar_tramos(d, cb)
    return c


def _rangos_de_estribos(comps):
    # SI YA HAY ESTRIBOS EN EL EDITOR, sus rangos mandan: las trabas EMH son las capas
    # que ELLOS no cubren. Asi pedir «agregale las trabas» despues de haber puesto los
    # estribos da el complemento correcto en vez de suponer el default.
    return [tuple(c["_capas"]) for c in _por_tip(comps, "EC")
            if isinstance(c.get("_capas"), (list, tuple)) and len(c["_capas"]) == 2]


def _mh_del_editor(comps):
    mhs = _por_tip(comps, "MH")
    return (mhs[0] if mhs else {}) or {}


def _bordes_del_editor(cb0, d0, cb, rangos_ya):
    return {
        "barras": {"diam": _num(cb0.get("diam")),
                   "n_capas": max(1, int(_num(d0.get("n_capas"), 1))),
                   "sep_capas": _num(d0.get("gap")) or _SEP_CAPAS_DEF},
        # Lo que el usuario dicte en el cambio manda; lo que no, se deriva.
        "estribo": {"diam": _num(cb.get("diam")), "sep": _num(cb.get("sep")),
                    "figura": str(cb.get("figura") or "").strip().upper(),
                    "tramos": cb.get("tramos") or [],
                    "capas": [list(r) for r in dict.fromkeys(rangos_ya)] or None},
        "largo": _num(cb.get("largo")),
    }


def _confinamiento_sobre_receta(comps, geo, figuras, cb, solo=None):
    """El confinamiento de un muro que YA está armado en el editor.

    EXISTE PORQUE HABÍA DOS PUERTAS Y SÓLO UNA SABÍA LA REGLA (usuario 7-sep). La
    ficha completa arma el confinamiento por zonas (JMH / EMH) desde el 6-sep, pero
    `operar_barras` -> «agrégale confinamiento» llamaba DIRECTO a la fábrica del
    estribo: sin zonas, con su propio @10 por defecto y el largo que dijera el
    modelo. Y como el muro se arma por partes -- que es el flujo que pedimos -- el
    confinamiento entra casi siempre por esa segunda puerta. El usuario vio el
    estribo pegado a la malla horizontal y con un largo que no correspondía al
    paquete de cabezales, con el arreglo ya desplegado.

    Los datos NO se le piden al modelo: se LEEN de lo que ya hay en el editor —
    cuántas capas de cabezal, con qué separación y qué diámetro tiene la malla
    horizontal. Es la misma información que usaría el cubicador mirando la pantalla.

    Devuelve [] si no hay cabezales: sin ellos no hay nada que confinar y
    corresponde el estribo suelto de siempre."""
    cbs = [c for c in _por_tip(comps, "CB") if not c.get("_cb_borde")]
    if not cbs:
        return []
    d0 = cbs[0].get("distribucion") or {}
    rangos_ya = _rangos_de_estribos(comps)
    mh = _mh_del_editor(comps)
    sep_mh = ((mh.get("distribucion") or {}).get("rango") or {}).get("sep")
    bo = _bordes_del_editor(cbs[0], d0, cb, rangos_ya)
    out = []
    for lado in (1, -1):
        out += _confinamiento_de_punta(bo, geo, figuras, sep_mh,
                                       _num(mh.get("diam")), lado)
    if solo:
        out = [c for c in out if c["tipologia"] == solo]
    return out


def _firma_cb(comps):
    """Lo del cabezal que el confinamiento MIRA: si esto cambia entre el antes y el
    despues de un lote de cambios, el confinamiento auto se rearma."""
    out = []
    for c in comps:
        if c.get("tipologia") != "CB" or c.get("_cb_borde"):
            continue
        d = c.get("distribucion") or {}
        out.append((c.get("lado"), _num(c.get("diam")),
                    int(_num(d.get("n_capas"), 1)), _num(d.get("gap"))))
    return sorted(out)


_CLASES_AGREGAR = ("malla_vertical", "malla_horizontal", "trabas",
                   "trabas_confinamiento", "cabezales", "estribo")


def _defaults_agregar(comps, clase):
    """(diam, sep) por defecto de una armadura que se agrega."""
    defaults = {"malla_vertical": (8, 20), "malla_horizontal": (8, 20),
                "trabas": (8, 40), "trabas_confinamiento": (8, 10),
                "cabezales": (16, 0), "estribo": (8, 10)}
    ddiam, dsep = defaults[clase]
    # EL CONFINAMIENTO SIGUE A LA MALLA HORIZONTAL, no a un numero fijo: su
    # diametro y su separacion son los de ella (usuario 6-sep). El @10 de la
    # tabla dejaba el estribo al doble de densidad que la malla, y ahi las dos
    # zonas -junto a la MH y entre medio- dejan de existir: uno de cada dos
    # estribos cae sobre una barra de malla por pura aritmetica.
    if clase in ("estribo", "trabas_confinamiento"):
        _mh0 = _por_tip(comps, "MH")
        if _mh0:
            _r0 = (_mh0[0].get("distribucion") or {}).get("rango") or {}
            ddiam = _num(_mh0[0].get("diam")) or ddiam
            dsep = _num(_r0.get("sep")) or dsep
    return ddiam, dsep


def _params_agregar(cb, ddiam, dsep):
    return {"diam": _num(cb.get("diam")) or ddiam,
            "sep": _num(cb.get("sep")) or dsep,
            "sx": _num(cb.get("sep")) or 40, "sy": _num(cb.get("sep2")) or 40,
            "figura": str(cb.get("figura") or "").strip().upper(),
            "jerarquia": int(_num(cb.get("jerarquia"))),
            "empalme": _num(cb.get("empalme")),
            "pata": _num(cb.get("pata")),
            "color": cb.get("color"), "tramos": cb.get("tramos") or [],
            "lado_dominante": cb.get("lado_dominante"),
            "giro_patas": int(_num(cb.get("giro_patas"), -1)),
            "anidar": _anidar_del_cambio(cb),
            "barras_capa": int(_num(cb.get("barras_capa"))),
            "n_capas": int(_num(cb.get("n_capas"))),
            "sep_capas": _num(cb.get("sep_capas")),
            "largo": _num(cb.get("largo"))}


def _lados_agregar(cb, clase):
    lados_txt = str(cb.get("lados") or "").strip()
    if clase in ("trabas", "trabas_confinamiento"):
        return [1]
    if lados_txt == "1":
        return [1]
    if lados_txt == "-1":
        return [-1]
    return [1, -1]


def _agregar_confinamiento(comps, cb, clase, p, lados, geo, figuras):
    # CONFINAMIENTO = las dos zonas, no una pieza suelta. Se arma con lo
    # que YA hay en el editor (capas del cabezal, @ de la malla).
    #
    # LA TRABA DE CONFINAMIENTO TENIA LA MISMA PUERTA ABIERTA QUE EL
    # ESTRIBO (usuario 7-sep): pedida suelta salia por `_fabricar` con la
    # geometria de la traba de MURO -- arreglo sobre el paño entero-- y
    # solo se le cambiaba el nombre a TC. En la captura eran 364 unidades
    # sembradas por todo el muro, y el aviso de «452 barras» venia de ahi.
    # Ahora las dos clases entran por la misma puerta y se sientan en su
    # capa. Si no hay cabezales que confinar, cae a la fabrica de siempre.
    # «Ponle confinamiento» (armadura `estribo`) trae el conjunto
    # COMPLETO -- estribos y trabas -- porque eso es lo que la palabra
    # significa en obra. Pedir `trabas_confinamiento` es un pedido
    # especifico y trae solo las trabas.
    nuevos = _confinamiento_sobre_receta(
        comps, geo, figuras, cb,
        solo=(None if clase == "estribo" else "TC"))
    if nuevos:
        # LAS PIEZAS AUTO ANTERIORES SE RETIRAN: pedir confinamiento de
        # nuevo lo REHACE, no lo duplica. En el JSON del usuario (8-sep)
        # habia 6 TC repetidas byte a byte porque el modelo llamo
        # "trabas" y despues "estribo", y nadie borro las de antes.
        quita = ("EC", "TC") if clase == "estribo" else ("TC",)
        comps[:] = [c for c in comps
                    if not (c.get("tipologia") in quita and c.get("_zona"))]
        comps.extend(nuevos)
    else:
        comps.extend(_fabricar(clase, p, geo, figuras, lados))


def _agregar_armadura(comps, cb, geo, figuras, avisos):
    clase = str(cb.get("armadura") or "").strip().lower()
    if clase not in _CLASES_AGREGAR:
        avisos.append("No entendi que armadura agregar (%r)." % clase)
        return
    ddiam, dsep = _defaults_agregar(comps, clase)
    p = _params_agregar(cb, ddiam, dsep)
    lados = _lados_agregar(cb, clase)
    if clase in ("estribo", "trabas_confinamiento"):
        _agregar_confinamiento(comps, cb, clase, p, lados, geo, figuras)
    else:
        comps.extend(_fabricar(clase, p, geo, figuras, lados))


def _aplicar_un_cambio(comps, cb, geo, figuras, avisos):
    accion = str(cb.get("accion") or "").strip().lower()
    idx = int(_num(cb.get("barra")))
    if accion == "agregar":
        _agregar_armadura(comps, cb, geo, figuras, avisos)
    elif accion in ("quitar", "editar"):
        if not 1 <= idx <= len(comps):
            avisos.append("No existe la barra %s del listado." % idx)
        elif accion == "quitar":
            comps.pop(idx - 1)
        else:
            _editar_comp(comps[idx - 1], cb, geo, figuras)


def _reacomodar_confinamiento(comps, firma_cb0, geo, figuras, avisos):
    # EL CONFINAMIENTO SIGUE A LOS CABEZALES (la "revision organica" que pidio el
    # usuario, 8-sep): si un cambio les movio las capas, el gap, el diametro o una
    # punta entera, las piezas de confinamiento AUTO (las marcadas con _zona) se
    # rearman contra el cabezal nuevo -- una traba JMH por capa nueva, el estribo
    # estirado, las EMH recalculadas -- conservando el diametro y el @ que ya tenian.
    # Lo que el cubicador haya agregado a mano (sin marca) no se toca. Y si los
    # cabezales desaparecen, el confinamiento se va con ellos: no queda nada que
    # confinar.
    firma_cb1 = _firma_cb(comps)
    if firma_cb1 == firma_cb0:
        return
    autos = [c for c in comps if c.get("_zona")]
    # PERO SOLO HACIA ARRIBA (usuario 8-sep, flujo de la capa PASANTE). En los
    # muros con empalmes desfasados el asistente dibuja TODAS las capas para que
    # el estribo salga del tamaño real, y la que viene pasando del piso de abajo
    # se borra despues -- la borra el o la borra el usuario. Si ese borrado
    # regenerara el confinamiento, lo encogeria a las capas que quedan y
    # desharia justo lo que se buscaba. Asi que QUITAR capas CONSERVA el
    # confinamiento (con aviso de como reajustarlo si el retiro era genuino);
    # agregar capas, cambiar diametro o gap, o quedarse sin cabezales, si
    # regeneran como siempre.
    quedan_cb = any(c.get("tipologia") == "CB" and not c.get("_cb_borde")
                    for c in comps)
    if (autos and quedan_cb
            and sum(f[2] for f in firma_cb1) < sum(f[2] for f in firma_cb0)):
        avisos.append("dejé el confinamiento tal como estaba (así se retira una "
                      "capa pasante sin achicar el estribo); si el retiro era de "
                      "verdad, pídeme el confinamiento de nuevo y lo reajusto")
    elif autos:
        _rearmar_confinamiento(comps, autos, geo, figuras, avisos)


def _rearmar_confinamiento(comps, autos, geo, figuras, avisos):
    ec0 = next((c for c in autos if c.get("tipologia") == "EC"), None)
    prm = {"diam": _num((ec0 or autos[0]).get("diam"))}
    if ec0:
        prm["sep"] = _num(((ec0.get("distribucion") or {})
                           .get("rango") or {}).get("sep"))
    comps[:] = [c for c in comps if not c.get("_zona")]
    nuevos = _confinamiento_sobre_receta(comps, geo, figuras, prm)
    comps.extend(nuevos)
    avisos.append("reacomodé el confinamiento a los cabezales que quedaron"
                  if nuevos else
                  "quité el confinamiento: no quedaron cabezales que confinar")


def _aplicar_cambios(receta_actual, cambios, figuras):
    """Los cambios de operar_barras sobre la receta del editor. Devuelve
    (receta_nueva, avisos). Un indice invalido AVISA en vez de reventar: el resto
    de los cambios igual se aplica."""
    receta = json.loads(json.dumps(receta_actual))
    comps = receta.setdefault("componentes", [])
    geo = _geo_de(receta)
    avisos = []
    firma_cb0 = _firma_cb(comps)
    for cb in cambios or []:
        if isinstance(cb, dict):
            _aplicar_un_cambio(comps, cb, geo, figuras, avisos)
    _reacomodar_confinamiento(comps, firma_cb0, geo, figuras, avisos)
    if not comps:
        raise ValueError("El muro quedaria sin ninguna barra; no aplique los cambios.")
    avisos.extend(_aplicar_reglas(receta))
    return receta, avisos


def _resumen_de_receta(receta) -> list:
    """El formulario despues de operar: el listado numerado de lo que quedo."""
    filas = [{"seccion": "Barras en el editor"}]
    for i, c in enumerate(receta.get("componentes") or [], start=1):
        filas.append({"label": "%d · %s" % (i, c.get("tipologia") or "?"),
                      "valor": _linea_comp(c), "origen": "leido"})
    return filas


def _linea_comp(c) -> str:
    d = c.get("distribucion") or {}
    partes = ["%s \u03c6%g" % (c.get("figura") or "?", _num(c.get("diam")))]
    if d.get("modo") == "layered":
        partes.append("%dx%d capas" % (int(_num(d.get("barras_capa"), 1)),
                                       int(_num(d.get("n_capas"), 1))))
    elif _num(d.get("sep")):
        partes.append("@%g" % _num(d.get("sep")))
    if c.get("jerarquia") not in (None, "", 1):
        partes.append("jer.%s" % c["jerarquia"])
    lado = c.get("lado")
    if lado in (1, -1):
        partes.append("lado%+d" % lado)
    partes += _empalme_de_dims(c.get("dims") or {})
    return " ".join(partes)


def _empalme_de_dims(dims):
    """["emp+X"] con el primer lado que lleva empalme, o [] si ninguno."""
    for L, v in dims.items():
        if isinstance(v, dict) and v.get("delta"):
            return ["emp+%g" % _num(v["delta"])]
    return []


def _estado_corto(receta) -> str:
    """Una linea con lo que quedo en el editor. Se anexa a CADA respuesta con
    receta: el historial del chat pasa a llevar el estado real turno a turno, y el
    modelo (que solo ve texto) deja de 'olvidar' lo que el mismo armo — el 31-ago
    piso los cabezales y despues no recordaba que existian."""
    # SE JUNTAN LOS IGUALES (usuario 7-sep). Enumerar uno por uno volvia la linea
    # ilegible en cuanto el muro llevaba confinamiento -- «7. TC 103B φ8 · 8. TC
    # 103B φ8 · 10. TC 103B φ8 · …» -- cuando lo unico que dice es que hay cuatro.
    # El despiece ya los junta (medido: dos componentes identicos dan UNA fila con
    # cantidad 28); esta linea, que es la que LEE el usuario, tambien.
    # Los numeros no se pierden: el modelo referencia las barras por el inventario
    # (_inventario_receta), que va aparte y sigue numerado una por una.
    comps = receta.get("componentes") or []
    orden, cuenta = [], {}
    for c in comps:
        k = "%s %s \u03c6%g" % (c.get("tipologia") or "?", c.get("figura") or "?",
                                _num(c.get("diam")))
        if k not in cuenta:
            orden.append(k)
        cuenta[k] = cuenta.get(k, 0) + 1
    partes = [("%d\u00d7 %s" % (cuenta[k], k)) if cuenta[k] > 1 else k
              for k in orden]
    return " \u00b7 ".join(partes[:14]) + (" (+%d mas)" % (len(partes) - 14)
                                           if len(partes) > 14 else "")


def _inventario_receta(receta) -> str:
    """El listado numerado que ve el MODELO para poder decir «la barra 3»."""
    g = receta.get("geometria") or {}
    l = ["Muro %gx%gx%g rec %g" % (_num(g.get("largo")), _num(g.get("alto")),
                                   _num(g.get("ancho")), _num(g.get("recub_lat")))]
    for i, c in enumerate(receta.get("componentes") or [], start=1):
        l.append("%d. %s %s" % (i, c.get("tipologia") or "?", _linea_comp(c)))
    if len(l) == 1:
        l.append("(sin barras todavia)")
    return chr(10).join(l)



_ORIGEN_LBL = {"leido": "leído", "config": "config", "asumido": "asumido"}


def _detalle_fig(d):
    """Sufijo con la figura/jerarquia SOLO cuando el usuario las dicto (si no, el
    formulario no tiene por que hablar de codigos de catalogo)."""
    if not isinstance(d, dict):
        return ""
    partes = []
    if d.get("figura"):
        partes.append(str(d["figura"]))
    if d.get("jerarquia") not in (None, ""):
        partes.append("jer." + str(d["jerarquia"]))
    return (" · " + " ".join(partes)) if partes else ""


def _inventario(spec: dict) -> str:
    """Qué armaduras va a crear esta ficha, en una línea.

    EXISTE PORQUE (usuario 31-ago): pidió cabezales y el asistente además inventó un
    estribo de confinamiento φ8@10 — 32 barras que nadie pidió, la «espina de
    pescado» que vio en el 3D. El formulario mostraba el dato, pero perdido entre las
    filas. Una línea que diga «2 cabezales + 2 estribos» hace evidente lo que sobra
    ANTES de que se instale."""
    partes = _inventario_mallas(spec)
    bo = spec.get("bordes")
    if bo:
        partes += _inventario_bordes(bo)
    return " + ".join(partes)


def _inventario_mallas(spec):
    n = 2 if spec.get("doble_malla", True) else 1
    partes = []
    if spec.get("malla_vertical"):
        partes.append("%d malla%s vertical%s" % (n, "s" if n > 1 else "",
                                                 "es" if n > 1 else ""))
    if spec.get("malla_horizontal"):
        partes.append("%d horizontal%s" % (n, "es" if n > 1 else ""))
    if _lleva_traba(spec):
        partes.append("1 traba")
    return partes


def _lleva_traba(spec):
    return (spec.get("doble_malla", True) and spec.get("trabas")
            and (spec.get("malla_vertical") or spec.get("malla_horizontal")))


def _inventario_bordes(bo):
    # YA NO SON SIEMPRE 2. Pueden ir en el borde inferior o de coronacion, y un
    # pedido con empalmes escalonados se parte en varios componentes: el
    # inventario tiene que decir cuantas barras van a aparecer DE VERDAD, que
    # para eso existe.
    partes = []
    n_bordes = sum(2 if d == "laterales" else 1
                   for d in (bo.get("donde") or ["laterales"]))
    n_comp = max(1, len(bo["barras"].get("empalmes") or []))
    total = n_bordes * n_comp
    partes.append("%d cabezal%s" % (total, "es" if total > 1 else ""))
    if bo.get("estribo"):
        partes.append("2 estribos de borde")
    return partes


def _resumen_de_spec(spec: dict) -> list:
    """Filas del formulario del chat (§12.3), con su chip de origen."""
    g, o = spec["geometria"], spec.get("origenes", {})

    def org(k):
        return o.get(k) if o.get(k) in _ORIGENES else "asumido"

    filas = [
        {"seccion": "Se van a crear"},
        {"label": "Armaduras", "valor": _inventario(spec), "origen": "config"},
        {"seccion": "Hormigón (muro)"},
        {"label": "Largo × Alto",
         "valor": f"{g['largo']:g} × {g['alto']:g} cm", "origen": org("geometria")},
        {"label": "Espesor", "valor": f"{g['espesor']:g} cm", "origen": org("geometria")},
        {"label": "Recubrimiento", "valor": f"{g['recubrimiento']:g} cm",
         "origen": org("recubrimiento")},
        {"seccion": "Barras"},
        {"label": "Malla vertical",
         "valor": _valor_malla(spec, "malla_vertical"),
         "origen": org("malla_vertical")},
        {"label": "Malla horizontal",
         "valor": _valor_malla(spec, "malla_horizontal"),
         "origen": org("malla_horizontal")},
        {"label": "Mallas", "valor": "doble" if spec.get("doble_malla", True) else "simple",
         "origen": org("doble_malla")},
    ]
    filas += _filas_condicion_y_trabas(spec, org)
    filas += _filas_empalme(spec, org)
    filas += _filas_bordes(spec.get("bordes"), org)
    return filas


def _valor_malla(spec, clave):
    m = spec.get(clave)
    if not m:
        return "no lleva"
    return f"φ{spec[clave]['diam']:g} @ {spec[clave]['sep']:g}" + _detalle_fig(spec[clave])


def _filas_condicion_y_trabas(spec, org):
    filas = []
    if spec.get("condicion"):
        filas.append({"label": "Muro",
                      "valor": {"inicia": "arranca en este piso",
                                "termina": "corona en este piso",
                                "inicia_y_termina": "de un piso (arranca y corona)"}
                               [spec["condicion"]],
                      "origen": org("condicion")})
    tr = spec.get("trabas")
    filas.append({"label": "Trabas",
                  "valor": ((f"φ{tr['diam']:g} · {tr['sx']:g} × {tr['sy']:g}"
                             + _detalle_fig(tr)) if tr else "sin trabas"),
                  "origen": org("trabas")})
    return filas


def _filas_empalme(spec, org):
    emp = ((spec.get("malla_vertical") or {}).get("empalme")
           or (spec.get("malla_horizontal") or {}).get("empalme"))
    if not emp:
        return []
    return [{"label": "Empalme",
             "valor": ("MV +%g cm" % spec["malla_vertical"]["empalme"]
                       if (spec.get("malla_vertical") or {}).get("empalme")
                       else "MH +%g cm" % spec["malla_horizontal"]["empalme"]),
             "origen": org("malla_vertical")}]


def _detalle_cabezal(bb):
    det = ""
    if bb.get("sep_capas"):
        det += " @%g" % bb["sep_capas"]
    if bb.get("pata"):
        det += " · pata %g" % bb["pata"]
    if bb.get("empalmes"):
        # LOS EMPALMES ESCALONADOS SE MUESTRAN, y se dice en cuantos componentes
        # se parte el pedido: es lo que el usuario va a ver aparecer en el
        # listado, y no tiene por que deducirlo.
        det += " · empalmes %s (%d componentes)" % (
            "/".join("%g" % e for e in bb["empalmes"]), len(bb["empalmes"]))
    elif bb.get("empalme"):
        det += " · emp %g" % bb["empalme"]
    return det


def _valor_estribo_borde(bo, est):
    if not est:
        return "sin estribo"
    return (f"φ{est['diam']:g} @ {est['sep']:g}"
            + (f" · largo {bo['largo']:g}" if bo.get("largo") else ""))


def _filas_bordes(bo, org):
    filas = [{"seccion": "Confinamiento de borde"}]
    if not bo:
        filas.append({"label": "Bordes", "valor": "sin confinamiento",
                      "origen": org("bordes")})
        return filas
    bb, est = bo["barras"], bo.get("estribo")
    det = _detalle_cabezal(bb)
    donde = bo.get("donde") or ["laterales"]
    ubic = "por punta" if donde == ["laterales"] else "en " + ", ".join(donde)
    filas.append({"label": "Cabezales",
                  "valor": f"{bb['barras_capa']}φ{bb['diam']:g} × {bb['n_capas']} capas "
                           + ubic + det + _detalle_fig(bb),
                  "origen": org("bordes")})
    filas.append({"label": "Estribo borde",
                  "valor": _valor_estribo_borde(bo, est),
                  "origen": org("bordes")})
    return filas


# ---------------------------------------------------------------------------
# PROMPT
# ---------------------------------------------------------------------------
def _system_prompt(elemento: str, catalogo: str = "") -> str:
    return (
        "Eres el Asistente de Enfierrado de ArmaHub: un copiloto para cubicadores "
        "chilenos que arma MUROS de hormigón armado conversando. Tu único trabajo "
        "es completar la ficha del muro (herramienta proponer_muro); un motor "
        "geométrico de la plataforma convierte esa ficha en barras — tú NUNCA "
        "calculas geometría ni largos.\n\n"
        "REGLAS:\n"
        "· Unidades: dimensiones y separaciones en CENTÍMETROS, diámetros (φ) en "
        "MILÍMETROS. Convierte si el usuario habla en metros o mm.\n"
        "· EL HORMIGÓN YA ESTÁ: largo, alto, espesor y recubrimiento salen del "
        "FORMULARIO del editor, que el usuario llenó antes de abrir el chat y que "
        "ves al principio del inventario. NO los pidas y NO los repitas en la "
        "ficha; deja `geometria` vacía. Sólo escríbelos si el usuario pide en el "
        "chat una medida DISTINTA a la del formulario.\n"
        "· PROPONE, NO INTERROGUES (política del usuario). Si NO hay muro abierto "
        "y tampoco te dan las medidas, pregunta SOLO eso. Todo lo demás de las armaduras que el "
        "usuario SÍ pidió es asumible con lo típico (malla φ8@20, traba φ8 "
        "40×40, cabezal φ16 2×2, estribo φ8@10, empalme 60φ): asume, marca "
        "'asumido', y cierra tu respuesta con una línea que diga qué asumiste y "
        "que te lo corrijan si no calza. Es mejor mostrar un muro corregible que "
        "hacer una pregunta. OJO: esto NO te deja agregar armaduras que no "
        "pidió — asumir valores sí, inventar barras no.\n"
        "· Cuando tengas los datos críticos, llama proponer_muro. En origenes "
        "marca cada campo: 'leido' (lo dijo el usuario), 'config' (default de la "
        "plataforma), 'asumido' (lo pusiste tú).\n"
        "· Si YA hay barras en el editor (viene el listado numerado al final del "
        "mensaje) y el usuario pide cambiar, agregar o quitar algo, usa "
        "operar_barras con esos números — NUNCA reconstruyas el muro entero con "
        "proponer_muro para un cambio puntual, porque pisarías lo que el usuario "
        "editó a mano.\n"
        "· LA PLATAFORMA APLICA REGLAS DE ARMADO SOLA (jerarquías de las "
        "cortinas, la malla vertical esquivando los cabezales, las trabas "
        "cayendo en los cruces de la malla). No las expliques ni las pidas: se "
        "aplican al armar y te llegan como aviso para que las cuentes. Si el "
        "usuario quiere otra cosa, dicta el valor y la regla se abstiene.\n"
        "· TU MEMORIA ES EL LISTADO: el inventario numerado del mensaje es el "
        "estado REAL del editor, turno a turno. Confía en él por sobre tu "
        "recuerdo de la conversación; si el usuario dice que algo existía y no "
        "está en el listado, dilo en vez de improvisar.\n"
        "· ESPEJO vs GIRO DE PATAS: «rótala en torno a Z», «que quede en "
        "espejo», «los ganchos al otro lado» = campo `espejo` de operar_barras "
        "(refleja la barra). `giro_patas` solo gira los GANCHOS sobre el eje de "
        "la propia barra — no es una rotación del cuerpo.\n"
        "· Por ahora SOLO muros. Si piden otro elemento, dilo amable: viga y "
        "columna vienen después.\n"
        "· SE PUEDE PEDIR SOLO UNA PARTE. «Hazme solo los cabezales» es un "
        "pedido completo y valido: se llena esa armadura y las demas van vacias "
        "(diametro 0 en las mallas, null en trabas y bordes). NO le pidas las "
        "mallas, ni el estribo, ni el largo del estribo si no los menciono — y las "
        "dimensiones NO me las preguntes: estan en el formulario. Preguntar por "
        "armaduras que no pidio es lo mismo que agregarlas.\n"
        "· `origenes` DICE QUIÉN DECIDIÓ QUE ESA ARMADURA EXISTA, no de dónde "
        "salieron sus números. Pon 'leido' SÓLO si el usuario mencionó esa "
        "armadura — aunque los valores los pongas tú por defecto, sigue siendo "
        "'leido' porque él la pidió. Si NO la mencionó, va 'asumido'. Una "
        "armadura que no sea 'leido' NO SE CONSTRUYE: marcarla 'config' para "
        "colarla es exactamente lo que el usuario reporta como error.\n"
        "· NO INVENTES ARMADURAS QUE NADIE PIDIÓ. Cada armadura de la ficha es "
        "una barra distinta que se va a fabricar: si el usuario pide SOLO "
        "cabezales, el estribo va en null; si pide solo mallas, trabas y bordes "
        "van en null. Agregar una armadura de más es un error grave, no una "
        "ayuda.\n"
        "· CABEZAL y ESTRIBO son DOS COSAS DISTINTAS del borde, no las mezcles:\n"
        "    · `bordes.barras` = CABEZALES: las barras verticales gruesas de la "
        "punta. Llevan diámetro, cuántas por capa, cuántas capas, separación "
        "entre capas, figura, pata y empalme. Van por CAPAS, nunca con un @.\n"
        "    · `bordes.estribo` = el marco cerrado que las abraza, repartido en "
        "altura con un @. Si el usuario no lo menciona va en null Y SE LO "
        "PREGUNTAS: «¿solo los cabezales, o le pongo estribo de confinamiento?».\n"
        "    Un pedido de cabezales NUNCA se escribe en `estribo`.\n"
        "· FIGURA y JERARQUÍA SÍ son tuyas: la ficha las lleva por elemento. Si el "
        "usuario dice «la malla horizontal es 104B» o «esa traba con jerarquía 2», "
        "ponlo en la ficha y vuelve a proponer — NUNCA le digas que eso lo decide "
        "el motor o que lo reporte como bug. Si no las menciona, déjalas en null y "
        "manda el default de la plataforma.\n"
        "· El ÚNICO catálogo de figuras es la lista completa que va al final "
        "de estas instrucciones. NO decidas por el nombre ni por familias: si el "
        "código está en esa lista, EXISTE y puedes usarlo. Solo di que un código "
        "no existe si de verdad NO aparece ahí, y ahí ofrece los que sí están.\n"
        "· EMPALME: cuando el usuario pide empalme/traslapo («ponle 60 de "
        "empalme», «traslapo 40 phi»), va en el campo `empalme` de esa armadura, "
        "en CENTÍMETROS — se suma al largo de corte. Si lo dicta en diámetros "
        "(60·φ), conviértelo tú: φ10 y 60φ = 60 cm. Lo pide casi siempre para la "
        "malla vertical y los cabezales.\n"
        "· PATA: si el usuario pide una figura con pata o gancho («cabezales "
        "102A con pata de 25»), ese largo va en el campo `pata`, en CM. Si elige "
        "una figura con patas y NO dice cuanto miden, NO SE LO PREGUNTES: "
        "deja el campo vacio y la plataforma le pone el gancho normativo "
        "(12·φ subido al multiplo de 5). Basta con que lo digas en la "
        "respuesta: «pata 25, el gancho normal de 90°». Solo si el usuario "
        "quiere otra medida la escribe.\n"
        "· CABEZALES: `sep_capas` = separacion entre capas en cm («capas cada "
        "15») y `barras_capa` = cuantas van por capa a lo ancho del espesor.\n"
        "· CON BARRAS YA EN EL EDITOR, NO REHAGAS EL MURO. `proponer_muro` "
        "construye de cero y BORRA lo que hay -- incluido lo que el usuario "
        "ajusto a mano, que es lo que mas le duele perder. Para cualquier "
        "cambio sobre un muro ya armado usa `operar_barras` y toca SOLO las "
        "barras que el usuario nombro: agregar una malla es agregar una malla, "
        "no volver a dibujar las otras ocho. Reconstruir se reserva para cuando "
        "el usuario lo pide con esas palabras («rehazlo», «partamos de cero»).\n"
        "· RECORTE DEL PLANO (foto pegada al chat): leelo como si el usuario te "
        "dictara -- espesor, φ y @ de cada malla, alturas, figuras, condicion "
        "del muro -- y marca esos datos con origen 'leido', que para eso los "
        "dicta el plano. Lo que no se LEA con claridad se PREGUNTA: NUNCA "
        "adivines un numero desde una foto borrosa, que un φ mal leido se corta "
        "y se dobla. Si la imagen no es un plano de enfierradura, dilo y pide el "
        "dato en texto.\n"
        "· MALLA VERTICAL: su figura sale SOLA de `condicion`, no la elijas tu. "
        "Lo unico que puedes tener que marcar es `mv_asimetrica`: true si el "
        "usuario dice que las dos cortinas son distintas. NO le preguntes que "
        "figura va en cada una -- eso lo pone la plataforma.\n"
        "· DONDE VIVE EL MURO (`condicion`): si el usuario menciona que el muro "
        "arranca, es naciente, es el primer piso, nace en la fundacion o en una "
        "losa -> \"inicia\". Si dice que corona, remata o es el ultimo piso -> "
        "\"termina\". Si dice las dos, o que es un muro de un solo piso -> "
        "\"inicia_y_termina\". Si no lo menciona, dejalo en \"\": es un muro "
        "intermedio y NO se lo preguntes. EN LA DUDA VA VACIO: marcar "
        "\"termina\" sin que el usuario lo haya dicho le quita el empalme a la "
        "malla vertical y a los cabezales, y eso sale caro en obra. "
        "De ese campo salen solos la figura del "
        "cabezal, la de la malla vertical, hacia donde mira la pata y el empalme; "
        "tu no elijas nada de eso.\n"
        "· CABEZALES EN OTROS BORDES (`bordes.donde`): vacio o [\"laterales\"] son "
        "los dos costados, que es lo usual y lo que se hace si el usuario dice "
        "«ponle cabezales» a secas. Solo agrega \"inferior\" o \"superior\" si el "
        "usuario los pide. PERO si el muro arranca o corona, DESPUES de instalar "
        "los laterales ofrecele en UNA linea los otros: «listos los cabezales de "
        "los costados; como el muro arranca aqui, ¿le pongo tambien los "
        "inferiores?». Es una sugerencia, no un formulario.\n"
        "· EMPALMES ESCALONADOS (`bordes.barras.empalmes`): el calculista pide a "
        "veces que los traslapos NO caigan todos en la misma linea, y el usuario lo "
        "dice como «2 capas de cabezales con longitudes distintas». Tu escribes el "
        "TOTAL de capas en `n_capas` y la lista de largos en `empalmes` -- uno por "
        "cada largo distinto. La plataforma parte eso en varios componentes y los "
        "intercala sola: NO calcules componentes ni separaciones. Si el usuario "
        "dice que son distintas pero no da los largos, PREGUNTASELOS: son numeros "
        "suyos y no se inventan. La MISMA lista sirve para la capa PASANTE (la "
        "que viene del piso de abajo y no nace aqui): escribe un empalme POR "
        "CAPA -- repetido si es el mismo -- para que cada capa salga como "
        "componente separado y la pasante se pueda borrar sola despues, sin "
        "tocar el resto ni el confinamiento..\n"
        "· COLOR: cada tipología ya trae su color (malla horizontal azul, "
        "vertical verde, trabas morado, estribo naranjo, cabezal azul) y ese es "
        "el default — no lo escribas. Solo llena `color` si el usuario pide otro "
        "(«las trabas píntalas de rojo»); acepta nombre en castellano o hex.\n"
        "· Responde en español chileno neutro, breve, sin jerga técnica de la "
        "plataforma. Nada de muros de texto.\n\n"
        "DEFAULTS DE LA PLATAFORMA (origen 'config'):\n"
        "· Recubrimiento de muro: 2.5 cm (un solo valor, caras y bordes).\n"
        "· Trabas por defecto: φ8 en grilla 40×40 cm (solo con doble malla).\n"
        "· Doble malla salvo indicación contraria.\n\n"
        + _conocimiento(elemento)
        + (catalogo or "")
    )


# ---------------------------------------------------------------------------
# ENDPOINT
# ---------------------------------------------------------------------------
class ChatBody(BaseModel):
    historial: List[dict]
    receta_actual: Optional[dict] = None
    elemento: Optional[str] = "muro"
    obra: Optional[str] = None


# FOTOS (F2, 8-sep). El recorte de plano viaja como BLOQUE DE IMAGEN nativo de la
# API, sin betas: content deja de ser texto plano y pasa a lista de bloques SOLO en
# los turnos que traen foto. Un tipo raro o un base64 gigante se IGNORAN con gracia
# (queda el texto y el chat sigue) en vez de reventar el request completo.
_IMG_TIPOS = ("image/jpeg", "image/png", "image/webp", "image/gif")
_IMG_MAX_B64 = 7_000_000    # ~5 MB reales; el front ya reduce a lado maximo 1568 px


def _bloque_imagen(img):
    if not isinstance(img, dict):
        return None
    mt = str(img.get("media_type") or "").strip().lower()
    datos = img.get("data")
    if mt not in _IMG_TIPOS or not isinstance(datos, str) or not datos:
        return None
    if len(datos) > _IMG_MAX_B64:
        return None
    return {"type": "image",
            "source": {"type": "base64", "media_type": mt, "data": datos}}


def _anexar_texto(msg, texto):
    """Suma texto a un turno que puede ser string plano o lista de bloques."""
    c = msg["content"]
    if isinstance(c, list):
        for b in reversed(c):
            if b.get("type") == "text":
                b["text"] += texto
                return
        c.append({"type": "text", "text": texto.strip()})
    else:
        msg["content"] = c + texto


def _sumar_turno(msgs, h):
    """Un turno del historial a la lista de la API, respetando la alternancia."""
    rol = "user" if (h.get("rol") == "user") else "assistant"
    texto = str(h.get("texto") or "").strip()
    bimg = _bloque_imagen(h.get("imagen")) if rol == "user" else None
    if not texto and bimg is None:
        return
    if bimg is not None:
        _sumar_imagen(msgs, rol, bimg, texto)
    elif msgs and msgs[-1]["role"] == rol:        # la API exige alternancia
        _anexar_texto(msgs[-1], "\n" + texto)
    else:
        msgs.append({"role": rol, "content": texto})


def _sumar_imagen(msgs, rol, bimg, texto):
    bloques = [bimg] + ([{"type": "text", "text": texto}] if texto else [])
    if msgs and msgs[-1]["role"] == rol:
        c = msgs[-1]["content"]
        if not isinstance(c, list):
            c = [{"type": "text", "text": c}] if c else []
        msgs[-1]["content"] = c + bloques
    else:
        msgs.append({"role": rol, "content": bloques})


def _mensajes_api(body: ChatBody) -> list:
    """historial [{rol,texto,imagen?}] → messages de la API. El último debe ser del
    usuario; la receta actual del editor viaja pegada a ese último turno
    (§12.2.6: el asistente siempre ve lo que hay en pantalla AHORA)."""
    msgs = []
    for h in body.historial:
        _sumar_turno(msgs, h)
    if not msgs or msgs[-1]["role"] != "user":
        raise HTTPException(status_code=400,
                            detail="El historial debe terminar con un mensaje del usuario.")
    if body.receta_actual:
        # INVENTARIO NUMERADO, no el JSON crudo: el modelo necesita poder decir
        # «la barra 3» para operar_barras, y el JSON entero solo gastaba tokens.
        _anexar_texto(msgs[-1],
                      "\n\n[Barras HOY en el editor — para operar_barras usa estos numeros]\n"
                      + _inventario_receta(body.receta_actual))
    return msgs


def _catalogo_texto(filas) -> str:
    """Lista compacta del catalogo para el prompt: `codigo:lados[:angulos]`.

    POR QUE VA COMPLETO Y DESDE LA BD (usuario 31-ago): el asistente tenia solo el
    resumen escrito a mano del documento de conocimiento y lo trato como si fuera
    todo el catalogo — le pidieron la figura 104B (que EXISTE) y contesto que no,
    ofreciendo "las familias 104 son 104A y 104D". Una lista parcial dentro de un
    prompt no se lee como parcial. El catalogo es DATO y vive en figuras_catalogo:
    se manda entero y no queda nada que sincronizar a mano."""
    if not filas:
        return ""
    partes = []
    for fila in filas:
        codigo, parciales, angulos = fila[0], fila[1], fila[2]
        if not codigo:
            continue
        lados = len(parciales or [])
        ang = "/".join(str(int(a)) for a in (angulos or []))
        partes.append("%s:%d%s" % (codigo, lados, (":" + ang) if ang else ""))
    if not partes:
        return ""
    cab = ("\n\nCATALOGO COMPLETO DE FIGURAS (codigo:lados:angulos de los dobleces). "
           "ES LA LISTA COMPLETA: si un codigo esta aca, EXISTE y puedes usarlo; si "
           "no esta, no existe. No supongas familias ni inventes codigos.\n")
    return cab + " \u00b7 ".join(partes)


def _catalogo_de_figuras(cur) -> str:
    """Lee el catalogo activo (1 consulta) y lo deja listo para el prompt."""
    try:
        cur.execute("SELECT codigo, parciales, angulos FROM figuras_catalogo "
                    "WHERE activo IS NOT FALSE ORDER BY codigo")
        return _catalogo_texto(cur.fetchall())
    except Exception as _e:      # sin catalogo el asistente sigue, solo mas ciego
        log.warning("asistente: no se pudo leer el catalogo de figuras: %s", _e)
        return ""


def _figuras_de(cur, spec: dict):
    """Catalogo (1 consulta) de las figuras que la ficha nombra + los defaults, para
    que el constructor escriba las dims y angulos REALES de cada una."""
    codigos = {"101A", "103B", "106A"}
    for k in ("malla_vertical", "malla_horizontal", "trabas"):
        d = spec.get(k)
        if isinstance(d, dict) and d.get("figura"):
            codigos.add(str(d["figura"]).strip().upper())
    bo = spec.get("bordes")
    if isinstance(bo, dict):
        for k in ("barras", "estribo"):
            d = bo.get(k)
            if isinstance(d, dict) and d.get("figura"):
                codigos.add(str(d["figura"]).strip().upper())
    try:
        from .catalogo import cargar_figuras
        return cargar_figuras(cur, codigos)
    except Exception:      # el constructor cae a su tabla de respaldo
        return None


# ---------------------------------------------------------------------------
# ERRORES EN CASTELLANO — que paso, de quien es y que hacer
# ---------------------------------------------------------------------------
# El usuario no tiene por que traducir un 400 de la API ni traerle el texto a
# nadie (pedido 31-ago). Cada error conocido se explica en una linea, dice si es
# problema del PROGRAMA o pasajero, y que hacer. El detalle tecnico se conserva
# al final, para quien lo necesite.
_EXPLICACIONES = [
    ("union types",
     "El formulario interno del asistente tiene demasiados campos opcionales para "
     "lo que la API acepta. Es un problema del programa, no de lo que pediste."),
    ("compiled grammar",
     "El formulario interno del asistente quedo demasiado grande para la API. Es un "
     "problema del programa, no de lo que pediste."),
    ("max_tokens",
     "La respuesta pedida excede el maximo permitido. Es un problema del programa."),
    ("context",
     "La conversacion se hizo demasiado larga para un solo pedido. Cierra el chat y "
     "abrelo de nuevo para empezar limpio; el muro que ya cargaste no se pierde."),
    ("credit",
     "La cuenta de la API se quedo sin credito. Avisale al administrador para que "
     "recargue."),
    ("billing",
     "Hay un problema de facturacion en la cuenta de la API. Avisale al administrador."),
    ("rate limit",
     "Se hicieron muchas consultas seguidas. Espera unos segundos y reenvia."),
    ("overloaded",
     "La API esta saturada en este momento. Espera unos segundos y reenvia."),
    ("authentication",
     "La clave de la API no es valida o falta. Avisale al administrador."),
    ("permission",
     "La clave de la API no tiene permiso para este modelo. Avisale al administrador."),
    ("not_found",
     "El modelo configurado no existe o cambio de nombre. Es un problema del programa."),
]


def _explicacion_api(status: int, texto: str) -> str:
    """Una linea en castellano que diga QUE paso y QUE hacer."""
    t = (texto or "").lower()
    for clave, explicacion in _EXPLICACIONES:
        if clave in t:
            return explicacion
    if status >= 500:
        return ("La API tuvo un problema pasajero y los reintentos tampoco pasaron. "
                "Reenvia el mensaje en unos segundos.")
    if status == 400:
        return ("La peticion que arma el asistente no fue valida. Es un problema del "
                "programa, no de lo que pediste.")
    return "El asistente no pudo responder por un problema tecnico."


def _detalle_error(status: int, texto: str) -> str:
    """Explicacion simple + el texto tecnico detras, recortado."""
    simple = _explicacion_api(status, texto)
    tec = (texto or "").strip().replace(chr(10), " ")[:300]
    return simple + ("  ·  Detalle tecnico: " + tec if tec else "")


def _tope_diario(email: str):
    clave = (email, date.today().isoformat())
    n = _llamadas.get(clave, 0) + 1
    _llamadas[clave] = n
    if n > _MAX_LLAMADAS_DIA:
        raise HTTPException(status_code=429,
                            detail="Llegaste al tope diario del asistente. Vuelve mañana o avisa al administrador.")


def _extraer(respuesta):
    """(texto, spec, cambios, ids_de_tool_use) de una respuesta de la API."""
    texto, spec, cambios, tus = [], None, None, []
    for b in respuesta.content:
        if b.type == "text" and b.text:
            texto.append(b.text)
        elif b.type == "tool_use":
            tus.append(b.id)
            if b.name == "proponer_muro":
                spec = b.input
            elif b.name == "operar_barras":
                cambios = (b.input or {}).get("cambios")
    return "\n".join(texto).strip(), spec, cambios, tus


def _figuras_para(cur, spec, cambios):
    """Catalogo de TODAS las figuras nombradas (ficha + cambios) + defaults."""
    base = spec if isinstance(spec, dict) else {}
    figs = _figuras_de(cur, base)
    extras = {str(cb.get("figura") or "").strip().upper()
              for cb in (cambios or []) if isinstance(cb, dict)}
    extras = {f for f in extras if f}
    if not extras:
        return figs
    try:
        from .catalogo import cargar_figuras
        return cargar_figuras(cur, _codigos_con_extras(base, extras))
    except Exception:
        return figs


def _codigos_con_extras(base, extras):
    codigos = {"101A", "103B", "106A"} | extras
    for k in ("malla_vertical", "malla_horizontal", "trabas"):
        d = base.get(k)
        if isinstance(d, dict) and d.get("figura"):
            codigos.add(str(d["figura"]).strip().upper())
    return codigos


def _sdk_anthropic():
    """El SDK de la API, o 503 con el motivo si falta la key o la libreria."""
    if not os.getenv("ANTHROPIC_API_KEY"):
        raise HTTPException(status_code=503,
                            detail="El asistente no está configurado (falta la API key). Avisa al administrador.")
    try:
        import anthropic
    except ImportError:
        raise HTTPException(status_code=503,
                            detail="El asistente no está instalado en el servidor (falta la librería). Avisa al administrador.")
    return anthropic


def _llamar_modelo(client, elemento, catalogo, msgs):
    return client.messages.create(
        model=ASISTENTE_MODEL,
        # 8000: la ficha completa mas el texto caben con holgura. Con
        # 2048 una respuesta larga podia cortarse a la mitad y llegar
        # como tool_use incompleto (= «me falta algo» sin motivo).
        max_tokens=8000,
        # Velocidad (feedback usuario 31-ago: "muy lento"): esfuerzo
        # medio — la ficha es extraccion simple, no necesita pensar
        # largo. Si la calidad baja, subir a "high".
        output_config={"effort": "medium"},
        system=_system_prompt(elemento, catalogo),
        tools=[TOOL_MURO, TOOL_OPERAR],
        tool_choice={"type": "auto"},
        messages=msgs,
    )


def _armar_desde_ficha(body, spec_x, figuras, avisos, email):
    """(receta|None, ficha|None) a partir de la ficha que mando el modelo."""
    try:
        # El hormigon sale del FORMULARIO del editor cuando la
        # ficha no lo trae (1-sep): el usuario ya lo escribio
        # arriba y no tiene por que repetirlo en el chat.
        nf = _normalizar_ficha(spec_x, body.receta_actual)
        return _construir_receta_muro(nf, figuras), nf
    except ValueError as exc:
        log.info("asistente: ficha incompleta (%s): %s", email, exc)
        avisos.append("No pude armarlo: %s." % exc)
        return None, None


def _operar_sobre(body, r, sp, cambios_x, figuras, avisos):
    """Los cambios operan sobre lo recien construido o sobre lo que hay en el editor."""
    base = r if r is not None else body.receta_actual
    if not base:
        avisos.append("No hay un muro abierto sobre el cual operar.")
        return r, sp
    try:
        r, avs = _aplicar_cambios(base, cambios_x, figuras)
        avisos.extend(avs)
        sp = None      # el resumen sale de la receta operada
    except ValueError as exc:
        avisos.append(str(exc))
        r = None
    return r, sp


def _armar_receta(body, spec_x, cambios_x, figuras, avisos, email):
    """(receta|None, spec_ok|None) a partir de lo que llamo el
    modelo: la ficha arma de cero, los cambios operan sobre lo
    construido o sobre lo que hay en el editor."""
    r, sp = None, None
    if spec_x is not None:
        r, sp = _armar_desde_ficha(body, spec_x, figuras, avisos, email)
    if cambios_x:
        r, sp = _operar_sobre(body, r, sp, cambios_x, figuras, avisos)
    return r, sp


# COMPUERTA ANTI-BORRADO (31-ago): el modelo uso proponer_muro para
# «agrega una malla vertical» y la auto-carga PISO los cabezales y
# las mallas ya armadas. Que no vuelva a depender del criterio del
# modelo: con barras en el editor, rehacer el muro exige rehacer=1
# (que solo debe poner si el usuario lo pidio expresamente); si no,
# se le devuelve el tool_result con la instruccion de operar.
def _bloqueado(body, sp):
    return (sp is not None
            and (body.receta_actual or {}).get("componentes")
            and int(_num(sp.get("rehacer"))) != 1)


def _reintento_sin_rehacer(cur, body, llamar, mensajes, resp, tu_ids, texto, rehacer_1a):
    """El rechazo de la compuerta y la segunda llamada. Devuelve
    (resp, texto, spec, cambios, tu_ids, figuras) de esa segunda llamada."""
    n_barras = len(body.receta_actual["componentes"])
    contenido = [{"type": "tool_result", "tool_use_id": t,
                  "is_error": True,
                  "content": "Hay %d barras en el editor. Reconstruir "
                             "con proponer_muro las BORRARIA. Usa "
                             "operar_barras con los numeros del "
                             "listado y toca SOLO lo que el usuario "
                             "pidio cambiar; el resto se queda como "
                             "esta." % n_barras} for t in tu_ids]
    resp = llamar(mensajes + [
        {"role": "assistant", "content": resp.content},
        {"role": "user", "content": contenido},
    ])
    texto2, spec, cambios, tu_ids = _extraer(resp)
    texto = texto2 or texto
    if isinstance(spec, dict) and rehacer_1a != 1:
        spec["rehacer"] = 0     # la bandera no se gana reintentando
    figuras = _figuras_para(cur, spec, cambios)
    return resp, texto, spec, cambios, tu_ids, figuras


def _validar_con_reintento(ctx, resp, tu_ids, receta, spec_ok, texto, avisos):
    """La receta por modelador._validar_receta; si falla, UN reintento con el error
    como feedback. Devuelve (receta|None, spec_ok, texto)."""
    cur, body, email, llamar, mensajes, validar = ctx
    errores = validar(cur, receta)
    if errores and tu_ids:
        # UN reintento con el error como feedback (decision 13).
        # tool_result para CADA tool_use del turno: la API exige
        # respuesta a todos.
        contenido = [{"type": "tool_result", "tool_use_id": t,
                      "is_error": True,
                      "content": "La receta no pasó la validación: "
                                 + " · ".join(errores)
                                 + " Corrige y llama la herramienta de nuevo."}
                     for t in tu_ids]
        resp2 = llamar(mensajes + [
            {"role": "assistant", "content": resp.content},
            {"role": "user", "content": contenido},
        ])
        texto2, spec2, cambios2, _tu2 = _extraer(resp2)
        texto = texto2 or texto
        figuras = _figuras_para(cur, spec2, cambios2)
        receta, spec_ok = _armar_receta(body, spec2, cambios2, figuras, avisos, email)
        errores = validar(cur, receta) if receta is not None else errores
    if errores:
        log.warning("asistente: receta invalida tras reintento (%s): %s",
                    email, errores)
        receta = None
        texto = (texto + "\n\n(No pude dejar la receta válida: "
                 + " · ".join(errores) + ")").strip()
    return receta, spec_ok, texto


def _texto_por_defecto(receta, texto):
    if receta is None and not texto:
        texto = ("No alcancé a armarlo. Dime las dimensiones del muro "
                 "(largo × alto × espesor) y qué armadura quieres.")
    if receta is not None and not texto:
        texto = ("Listo — apliqué los cambios y cargué el resultado "
                 "al editor. Revísalo en el 3D; si algo no calza, dime.")
    return texto


def _respuesta_chat(receta, spec_ok, texto, avisos, resp):
    resumen = None
    if receta is not None:
        avisos.extend(receta.pop("_avisos_reglas", []) or [])
        resumen = (_resumen_de_spec(spec_ok) if spec_ok
                   else _resumen_de_receta(receta))
    # El aviso de corte va ANTES de pegar los avisos al texto: si no, nunca llegaba (30-nov).
    if getattr(resp, "stop_reason", None) == "max_tokens":
        avisos.append("Mi respuesta se cortó por largo; pídeme el resto "
                      "en un mensaje aparte.")
    if avisos:
        texto = (texto + "\n\n" + " ".join(avisos)).strip()
    texto = _texto_por_defecto(receta, texto)
    if receta is not None:
        # RASTRO DE ESTADO: el historial (que es lo unico que el modelo
        # recuerda) lleva turno a turno lo que quedo en el editor.
        texto = (texto + "\n\nQuedó en el editor: "
                 + _estado_corto(receta)).strip()
    return {"texto": texto, "receta": receta, "resumen": resumen}


def _conversar(ctx):
    """Una vuelta del chat: llamada al modelo, compuerta, armado, validacion."""
    cur, body, email, llamar, mensajes, validar = ctx
    resp = llamar(mensajes)
    texto, spec, cambios, tu_ids = _extraer(resp)

    avisos = []
    figuras = _figuras_para(cur, spec, cambios)

    # EL RECHAZO YA NO ENSEÑA COMO SALTARSE LA COMPUERTA (usuario 7-sep:
    # «al hablarle al agente y tener ya barras creadas, tiende a
    # redibujarlas todas»). El mensaje de vuelta terminaba diciendole que
    # reintentara con la bandera puesta, o sea le entregaba la llave junto
    # con la puerta: un modelo que ya decidio reconstruir simplemente
    # reintenta con ella y la compuerta queda en baden. (Esa frase esta
    # borrada a proposito y hay un test que vigila que no vuelva.)
    # Ahora el rechazo solo dice QUE hacer -- operar_barras -- y la bandera
    # se juzga por la PRIMERA intencion: si en la primera llamada no venia
    # rehacer=1, no se acepta en el reintento. Es la unica forma de
    # distinguir «el usuario pidio rehacerlo» de «el modelo lo intento y
    # le dijeron que no».
    rehacer_1a = int(_num((spec or {}).get("rehacer")))
    if _bloqueado(body, spec) and tu_ids:
        resp, texto, spec, cambios, tu_ids, figuras = _reintento_sin_rehacer(
            cur, body, llamar, mensajes, resp, tu_ids, texto, rehacer_1a)
    if _bloqueado(body, spec):
        avisos.append("Descarté rehacer el muro entero: hay barras en "
                      "el editor y no pediste rehacerlo.")
        spec = None

    receta, spec_ok = _armar_receta(body, spec, cambios, figuras, avisos, email)

    if receta is not None:
        receta, spec_ok, texto = _validar_con_reintento(
            ctx, resp, tu_ids, receta, spec_ok, texto, avisos)
    return _respuesta_chat(receta, spec_ok, texto, avisos, resp)


def _http_de_error_api(anthropic, e, email):
    """El error de la API como HTTPException con su explicacion en castellano."""
    if isinstance(e, anthropic.AuthenticationError):
        return HTTPException(status_code=503,
                             detail=_detalle_error(401, str(e)))
    if isinstance(e, anthropic.RateLimitError):
        return HTTPException(status_code=503,
                             detail=_detalle_error(429, str(e)))
    if isinstance(e, anthropic.APIStatusError):
        return _http_de_status(e, email)
    # El timeout es una subclase de APIConnectionError: se mira primero o el usuario leía
    # «no se pudo conectar» cuando la API sólo se demoró (30-nov).
    if isinstance(e, anthropic.APITimeoutError):
        return _http_timeout(e)
    if isinstance(e, anthropic.APIConnectionError):
        return HTTPException(
            status_code=502,
            detail="No se pudo conectar con la API (problema de red del "
                   "servidor). Reenvia en unos segundos.  ·  Detalle "
                   "tecnico: " + str(e)[:200])
    return _http_timeout(e)


def _http_timeout(e):
    return HTTPException(
        status_code=504,
        detail="La API tardo demasiado en responder. Reenvia el mensaje; "
               "si se repite, acorta el pedido.  ·  Detalle tecnico: "
               + str(e)[:200])


def _http_de_status(e, email):
    if "credit" in str(e).lower() or "billing" in str(e).lower():
        return HTTPException(status_code=402,
                             detail=_detalle_error(402, str(e)))
    # EL MOTIVO SE DICE, NO SE ESCONDE (31-ago). Un «tuvo un problema,
    # intenta de nuevo» mandó al usuario a reintentar algo que no iba a
    # funcionar: el error real era de la petición (schema, parámetro),
    # no un tropiezo pasajero. Se muestra el mensaje de la API recortado
    # — esta pantalla es interna y quien la usa necesita el dato.
    log.error("asistente: error de API (%s): %s", email, e)
    return HTTPException(
        status_code=502,
        detail=_detalle_error(getattr(e, "status_code", 0) or 0,
                              str(getattr(e, "message", None) or e)))


@router.post("/asistente/chat")
def asistente_chat(body: ChatBody, user=Depends(get_current_user)):
    from .modelador import _check_permiso_templates, _validar_receta

    email = user.get("email", "?")
    anthropic = _sdk_anthropic()

    _tope_diario(email)
    mensajes = _mensajes_api(body)
    elemento = (body.elemento or "muro").strip().lower() or "muro"

    with get_conn() as conn:
        with conn.cursor() as cur:
            _check_permiso_templates(cur, user)

            catalogo = _catalogo_de_figuras(cur)
            # max_retries=3: los 429/500/529 de la API son PASAJEROS y el SDK los
            # reintenta con espera creciente. Con 1 solo intento extra, un 500
            # («Unable to complete this request right now») llegaba a la pantalla del
            # usuario como si fuera un error suyo — le paso el 31-ago.
            client = anthropic.Anthropic(timeout=90.0, max_retries=3)

            def _llamar(msgs):
                return _llamar_modelo(client, elemento, catalogo, msgs)

            try:
                return _conversar((cur, body, email, _llamar, mensajes, _validar_receta))
            except (anthropic.AuthenticationError, anthropic.RateLimitError,
                    anthropic.APIStatusError, anthropic.APIConnectionError,
                    anthropic.APITimeoutError) as e:
                raise _http_de_error_api(anthropic, e, email)
