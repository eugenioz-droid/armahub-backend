# -*- coding: utf-8 -*-
"""
PROTOCOLO DE CUBICACIÓN › LAS LÁMINAS DIBUJADAS DEL PDF (9-dic, SPECS §5.3; programa fila 8.6).

El Detalle de armadura y las tablas dibujadas (trabas, soportes) se dibujan en el navegador con el motor del Modelador
y el render de ArmaHub (static/js/shared/detalle_armadura.js); el servidor no tiene ese motor. Para el PDF, la pantalla
manda los mismos SVG de la versión guardada (envio.js) y acá se revisan antes de ponerlos en la hoja:

- sólo criterios que se dibujan (un detalle respondido; una tabla con figura cuyas columnas miden lados) y tantos
  dibujos como corresponden (el detalle armado y una barra por cada barra del caso; una figura por fila);
- cada dibujo, SVG puro: sin DOCTYPE ni entidades, sólo etiquetas de dibujo, sin enlaces ni imágenes (las referencias
  internas `url(#id)` sí); con tope de tamaño.

Lo que se adapta para la hoja (fpdf2): las flechas (`marker`) se sacan, el PDF no las dibuja; las letras griegas de
los rótulos se escriben («alfa»), como en el resto del PDF (la letra integrada es Latin-1).
"""
import re
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
ETIQUETAS = {"svg", "g", "defs", "clipPath", "rect", "line", "polyline", "polygon", "path", "circle", "ellipse", "text",
             "tspan", "title"}
SE_SACAN = {"marker"}
MAX_SVG = 150_000          # caracteres por dibujo (una lámina pesa ~3 KB; una barra, ~2 KB)
MAX_TOTAL = 3_000_000      # todas las láminas de un PDF
GRIEGAS = (("α", "alfa"), ("β", "beta"), ("γ", "gamma"))
_URL_INTERNA = re.compile(r"url\(#\w+\)")


class LaminaInvalida(Exception):
    """Un dibujo que no se puede poner en el PDF (protocolo_api.py responde 400 con el mensaje)."""


def _local(etiqueta: str) -> str:
    return etiqueta.rsplit("}", 1)[-1]


def _medida(raiz) -> tuple:
    """(ancho, alto) del dibujo, de su viewBox o de width/height."""
    caja = (raiz.get("viewBox") or "").replace(",", " ").split()
    try:
        ancho, alto = (float(caja[2]), float(caja[3])) if len(caja) == 4 else (float(raiz.get("width")), float(raiz.get("height")))
    except (TypeError, ValueError):
        raise LaminaInvalida("Un dibujo del PDF no dice su tamaño.")
    if ancho <= 0 or alto <= 0:
        raise LaminaInvalida("Un dibujo del PDF no dice su tamaño.")
    return ancho, alto


def _latin1(texto):
    """Rótulo para la letra integrada del PDF (Latin-1): las griegas, escritas."""
    if not texto:
        return texto
    for a, b in GRIEGAS:
        texto = texto.replace(a, b)
    return texto.encode("latin-1", "replace").decode("latin-1")


def _revisar_atributos(elemento) -> None:
    """Sin enlaces (salvo `url(#id)` interno); las flechas (`marker-*`) fuera."""
    for nombre in list(elemento.attrib):
        valor = elemento.attrib[nombre]
        if _local(nombre).startswith("marker"):
            del elemento.attrib[nombre]
        elif "href" in nombre or ("url(" in valor and not _URL_INTERNA.fullmatch(valor.strip())):
            raise LaminaInvalida("Un dibujo del PDF trae un enlace.")


def _revisar(elemento) -> None:
    """Sólo etiquetas de dibujo, sin enlaces; las flechas fuera; los rótulos en Latin-1."""
    for hijo in [h for h in elemento if _local(h.tag) in SE_SACAN]:
        elemento.remove(hijo)
    if _local(elemento.tag) not in ETIQUETAS:
        raise LaminaInvalida("Un dibujo del PDF trae «%s», que no es de dibujo." % _local(elemento.tag)[:20])
    _revisar_atributos(elemento)
    elemento.text, elemento.tail = _latin1(elemento.text), _latin1(elemento.tail)
    for hijo in elemento:
        _revisar(hijo)


def svg_para_pdf(texto) -> tuple:
    """(bytes del SVG listo para la hoja, ancho, alto). LaminaInvalida si no es un dibujo que se pueda poner."""
    if not isinstance(texto, str) or not texto.startswith("<svg") or len(texto) > MAX_SVG or "<!" in texto or "<?" in texto:
        raise LaminaInvalida("Un dibujo del PDF no es un SVG válido.")
    try:
        raiz = ET.fromstring(texto)
    except ET.ParseError:
        raise LaminaInvalida("Un dibujo del PDF no es un SVG válido.")
    if raiz.tag != "{%s}svg" % SVG_NS:
        raise LaminaInvalida("Un dibujo del PDF no es un SVG válido.")
    _revisar(raiz)
    ancho, alto = _medida(raiz)
    ET.register_namespace("", SVG_NS)
    return ET.tostring(raiz, encoding="utf-8"), ancho, alto


def _cuantos(c: dict, valor):
    """Cuántos dibujos lleva el criterio en el PDF, o None si no se dibuja (o no tiene respuesta)."""
    if c.get("tipo") == "detalle" and isinstance(valor, dict) and valor.get("figuras"):
        return 1 + len(c["detalle"]["barras"])
    if (c.get("tipo") == "tabla" and c.get("figura") and any(k.get("lados") for k in c.get("columnas") or [])
            and isinstance(valor, list) and valor):
        return len(valor)
    return None


def _peso(laminas) -> int:
    """Caracteres de todos los dibujos que mandó la pantalla."""
    return sum(len(s) for v in laminas.values() if isinstance(v, list) for s in v if isinstance(s, str))


def laminas_validas(criterios: dict, respuestas: dict, laminas) -> dict:
    """{clave: [(svg, ancho, alto) o None por cada dibujo]} de lo que mandó la pantalla, revisado contra la versión
    guardada (`criterios`: clave → criterio; `respuestas`: clave → {valor, obs}). Un dibujo vacío es una barra que no
    tiene dibujo (la pantalla dice «Sin dibujo»): queda None."""
    if not laminas:
        return {}
    if not isinstance(laminas, dict) or _peso(laminas) > MAX_TOTAL:
        raise LaminaInvalida("Los dibujos del PDF no son válidos.")
    return {clave: _del_criterio(criterios.get(clave), clave, (respuestas.get(clave) or {}).get("valor"), dibujos)
            for clave, dibujos in laminas.items()}


def _del_criterio(c, clave, valor, dibujos) -> list:
    """Los dibujos de un criterio, si son los que le corresponden; si no, LaminaInvalida."""
    cuantos = _cuantos(c, valor) if c else None
    if cuantos is None or not isinstance(dibujos, list) or len(dibujos) != cuantos:
        raise LaminaInvalida("Los dibujos del PDF no corresponden a «%s»." % (c["texto"] if c else str(clave)[:40]))
    return [svg_para_pdf(s) if s else None for s in dibujos]
