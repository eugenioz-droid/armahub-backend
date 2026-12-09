# -*- coding: utf-8 -*-
"""
PROTOCOLO DE CUBICACIÓN › EL PDF (7-dic, SPECS §5.3; programa fila 8.4).

Una versión del protocolo de una obra, para revisarla con el cliente o mandársela: la cabecera (obra, estado,
versión, base, avance y quién lo creó, guardó, revisó y cerró), «Datos de la obra» como el acta del Excel, en dos
columnas (8-dic: la obra a la izquierda con lo que ArmaHub y aSa ya saben, las cifras a la derecha y debajo cada
ciclo con su fecha de entrega) y, sección por sección como en pantalla, cada criterio con su respuesta en texto (o
«Sin respuesta»), su observación, la figura de la barra por su código del Catálogo Armacero, el croquis del criterio
y el de la opción elegida. Desde el 9-dic, el Detalle de armadura y las tablas dibujadas (trabas, soportes) van
dibujados como en pantalla: los SVG que manda la pantalla (protocolo_laminas los revisa), en vector.

La misma hoja de los informes (hoja_pdf.HojaPDF). Sin rutas ni almacenamiento: el croquis lo lee quien llama
(`leer(clave)` → bytes, o None si no está).
"""
import io
import re
from itertools import zip_longest

from . import protocolo as P
from .hoja_pdf import HojaPDF

ALTO_CROQUIS = 36            # mm: el detalle se lee sin que una sección ocupe tres hojas
SANGRIA = 7                  # mm: la respuesta, bajo el texto del criterio (después de su número)
COLUMNA = 93                 # mm: cada columna del acta de «Datos de la obra» (la hoja tiene 186)
ROTULO = 34                  # mm: el rótulo de cada dato del acta, con la respuesta a su lado
PIE = 297 - 20               # mm: donde empieza el pie (el corte automático deja 20)
ANCHO_ARMADO, ALTO_ARMADO = 92, 70   # mm: el detalle armado, a la izquierda de su lámina
ALTO_PIEZA = 26              # mm: cada barra aparte (y cada fila dibujada de una tabla)
# Los colores de las barras, los mismos del Detalle de armadura (detalle_armadura.js: COLORES).
COLORES = ((16, 79, 158), (126, 186, 39), (255, 138, 0), (131, 68, 173), (39, 142, 134), (104, 117, 130))


def nombre_archivo(vista: dict) -> str:
    """«Protocolo de cubicación - EURO - EDIFICIO SAN PABLO - v2.pdf», sin lo que Windows no acepta en un nombre."""
    o = vista["obra"]
    obra = re.sub(r'[\\/:*?"<>|]+', " ", o.get("nombre") or o.get("id") or "obra").strip()
    return "Protocolo de cubicación - %s - v%s.pdf" % (obra, vista["protocolo"]["version"])


def _medida(datos: bytes):
    """(ancho, alto) en píxeles; None si no es una imagen que se pueda leer."""
    from PIL import Image
    try:
        with Image.open(io.BytesIO(datos)) as im:
            return im.size
    except Exception:
        return None


def _elegidas(valor) -> list:
    return valor if isinstance(valor, list) else [valor]


class InformeProtocolo(HojaPDF):
    """El PDF de la versión a la vista de protocolo.vista_obra (self.v); `leer` trae cada croquis."""

    COLOR_ESTADO = {"borrador": HojaPDF.AMBAR, "revisado": HojaPDF.AZUL, "cerrado": HojaPDF.VERDE}

    def __init__(self, vista: dict, leer, laminas=None):
        super().__init__()
        self.v, self.p, self.leer = vista, vista["protocolo"], leer
        self.laminas = laminas or {}   # protocolo_laminas.laminas_validas: {clave: [(svg, ancho, alto) o None]}
        self.r = self.p.get("respuestas") or {}
        self.pdf.set_auto_page_break(True, margin=20)

    @staticmethod
    def _s(t):
        """Las letras griegas de las columnas (α, β) no están en Latin-1: se escriben."""
        t = "" if t is None else str(t)
        for a, b in (("α", "alfa"), ("β", "beta"), ("γ", "gamma"), ("✓", "")):
            t = t.replace(a, b)
        return HojaPDF._s(t)

    def build(self) -> bytes:
        self._encabezado()
        for n, parte in enumerate(P.partes_del_protocolo(self.p["contenido"]), 1):
            self._seccion(n, parte)
        return self._bytes()

    def _encabezado(self):
        p, s, pr, o = self.pdf, self._s, self.p, self.v["obra"]
        p.set_font("Helvetica", "B", 15)
        p.set_text_color(*self.TXT)
        p.cell(140, 8, s("Protocolo de cubicación"))
        p.set_font("Helvetica", "B", 8)
        p.set_fill_color(*self.COLOR_ESTADO[pr["estado"]])
        p.set_text_color(255, 255, 255)
        p.cell(46, 6, s(P.ESTADO_EN_TEXTO[pr["estado"]].upper()), align="C", fill=True, new_x="LMARGIN", new_y="NEXT")
        p.set_fill_color(255, 255, 255)
        p.set_font("Helvetica", "B", 11)
        p.set_text_color(*self.TXT)
        p.multi_cell(self.W, 6, s(o.get("nombre")), align="L", new_x="LMARGIN", new_y="NEXT")
        p.set_font("Helvetica", "", 9)
        p.set_text_color(*self.GRIS)
        p.cell(0, 5, s(" · ".join(x for x in (o.get("cliente"), ("aSa " + o["codigo"]) if o.get("codigo") else "") if x)),
               new_x="LMARGIN", new_y="NEXT")
        p.ln(1.5)
        a = pr["avance"]
        ficha = [f for f in (("Versión", "v%s · base v%s" % (pr["version"], pr["plantilla_version"])),
                             ("Avance", "%d de %d criterios respondidos" % (a["respondidos"], a["total"])),
                             ("Creado", pr.get("creado")), ("Guardado", pr.get("guardado")),
                             ("Revisado", pr.get("revisado")), ("Cerrado", pr.get("cerrado"))) if f[1]]
        y0 = p.get_y()
        for i, (etq, v) in enumerate(ficha):
            p.set_xy(self.X0 + (i % 2) * 93, y0 + (i // 2) * 5)
            self._dato(etq, v, 76)
        y = y0 + 5 * ((len(ficha) + 1) // 2) + 1
        p.set_draw_color(*self.BORDE)
        p.line(self.X0, y, self.X0 + self.W, y)
        p.set_xy(self.X0, y + 3)

    def _seccion(self, n, parte):
        p = self.pdf
        if p.get_y() > PIE - 30:
            p.add_page()
        p.ln(2)
        self._titulo("%d. %s" % (n, parte["titulo"] or "Sin título"))
        if parte["sistema"]:
            self._acta(parte["criterios"])
            return
        for k, c in enumerate(parte["criterios"], 1):
            self._criterio(k, c)

    def _par(self, etiqueta, valor, sangria=0, estilo="", color=None):
        """Una línea «etiqueta  valor»; el valor parte en varias líneas si es largo."""
        p = self.pdf
        p.set_x(self.X0 + sangria)
        p.set_font("Helvetica", "B", 8)
        p.set_text_color(*self.GRIS)
        p.cell(26, 4.6, self._s(etiqueta))
        p.set_font("Helvetica", estilo, 8.5)
        p.set_text_color(*(color or self.TXT))
        p.multi_cell(self.W - 26 - sangria, 4.6, self._s(valor), align="L", new_x="LMARGIN", new_y="NEXT")

    # ── «Datos de la obra»: el acta, en dos columnas (como en pantalla, formulario.js) ──
    def _del_sistema(self):
        """Lo que ArmaHub y aSa ya saben de la obra (se muestra, no se pregunta): a la izquierda lo que la identifica
        (como «ID obra» en el Excel); a la derecha, con las cifras, los pisos y ciclos del programa."""
        o = self.v["obra"]
        ciclos = [c["ciclo"] + (" (%s)" % c["despacho"] if c.get("despacho") else "") for c in o.get("ciclos") or []]
        izquierda = (("Obra", o.get("nombre")), ("Código aSa", o.get("codigo")), ("Cliente", o.get("cliente")),
                     ("Constructora", o.get("constructora") if o.get("constructora") != o.get("cliente") else ""))
        derecha = (("Pisos", ", ".join(o.get("pisos") or [])), ("Ciclos", ", ".join(ciclos)))
        return ([(k, v, "", None, "") for k, v in izquierda if v], [(k, v, "", None, "") for k, v in derecha if v])

    def _dato_de(self, c, rotulo):
        """(rótulo, respuesta en texto, estilo, color, observación) de un criterio del acta."""
        r = self.r.get(c["clave"]) or {}
        texto, obs = P.valor_en_texto(c, r.get("valor")), r.get("obs") or ""
        return (rotulo, texto, "", None, obs) if texto else (rotulo, "Sin respuesta", "I", self.AMBAR, obs)

    def _acta(self, criterios):
        """A la izquierda la obra (lo del sistema y los textos), a la derecha las cifras (y los pisos y ciclos del
        programa); debajo, una fila por campo con su complemento al lado. Lo que no es un dato corto (una tabla, un
        croquis), después, como en cualquier sección."""
        acta = P.acta_de_la_obra(criterios)
        izq, der = self._del_sistema()
        izq += [self._dato_de(*f[0]) for f in acta["izquierda"]]
        der = [self._dato_de(*f[0]) for f in acta["derecha"]] + der
        self._filas(list(zip_longest(izq, der)))
        cortas = [f for f in acta["abajo"] if P.es_campo(f[0][0])]
        if cortas:
            self.pdf.ln(1.5)
            self._filas([[self._dato_de(*x) for x in f] + [None] * (2 - len(f)) for f in cortas])
        for k, f in enumerate([f for f in acta["abajo"] if not P.es_campo(f[0][0])], 1):
            self._criterio(k, f[0][0])
        self.pdf.ln(2)

    def _lineas(self, ancho, texto, estilo, tam) -> int:
        """Cuántas líneas ocupa el texto en ese ancho (sin escribirlo)."""
        self.pdf.set_font("Helvetica", estilo, tam)
        return len(self.pdf.multi_cell(ancho, 4, self._s(texto), dry_run=True, output="LINES"))

    def _alto(self, dato) -> float:
        """Lo que ocupa un dato del acta: el rótulo o la respuesta (con su observación), lo más alto."""
        if not dato:
            return 0
        rotulo, valor, estilo, _, obs = dato
        ancho = COLUMNA - ROTULO - 3
        respuesta = self._lineas(ancho, valor, estilo or "B", 8.5) * 4.4
        if obs:
            respuesta += self._lineas(ancho, "Observación: " + obs, "I", 7.5) * 3.8
        return max(self._lineas(ROTULO - 1, rotulo, "", 8) * 4, respuesta) + 1.2

    def _filas(self, filas):
        """Cada fila: [dato de la izquierda, dato de la derecha] (None si no hay); una línea fina entre filas."""
        p = self.pdf
        for fila in filas:
            alto = max(self._alto(d) for d in fila)
            if p.get_y() + alto > PIE:
                p.add_page()
            y = p.get_y()
            for i, dato in enumerate(fila):
                if dato:
                    self._dato_acta(dato, self.X0 + i * COLUMNA, y)
            p.set_draw_color(*self.BORDE)
            p.line(self.X0, y + alto, self.X0 + self.W, y + alto)
            p.set_xy(self.X0, y + alto + 0.8)

    def _dato_acta(self, dato, x, y):
        p, (rotulo, valor, estilo, color, obs) = self.pdf, dato
        ancho = COLUMNA - ROTULO - 3
        p.set_xy(x, y + 0.6)
        p.set_font("Helvetica", "", 8)
        p.set_text_color(*self.GRIS)
        p.multi_cell(ROTULO - 1, 4, self._s(rotulo), align="L")
        p.set_xy(x + ROTULO, y + 0.6)
        p.set_font("Helvetica", estilo or "B", 8.5)
        p.set_text_color(*(color or self.TXT))
        p.multi_cell(ancho, 4.4, self._s(valor), align="L")
        if obs:
            p.set_x(x + ROTULO)
            p.set_font("Helvetica", "I", 7.5)
            p.set_text_color(*self.GRIS)
            p.multi_cell(ancho, 3.8, self._s("Observación: " + obs), align="L")

    def _criterio(self, k, c):
        p, r = self.pdf, self.r.get(c["clave"]) or {}
        claves = self._claves_croquis(c, r.get("valor"))
        if p.get_y() > PIE - 18 - (ALTO_CROQUIS + 4 if claves else 0):   # el criterio no se separa de su croquis
            p.add_page()
        p.set_draw_color(*self.BORDE)
        p.line(self.X0, p.get_y(), self.X0 + self.W, p.get_y())
        p.ln(1.2)
        p.set_font("Helvetica", "B", 8.5)
        p.set_text_color(*self.TXT)
        p.cell(SANGRIA, 4.6, str(k))
        p.multi_cell(self.W - SANGRIA, 4.6, self._s(c["texto"]), align="L", new_x="LMARGIN", new_y="NEXT")
        self._respuesta(c, r.get("valor"))
        self._dibujos(c, r.get("valor"))
        figuras = [f for f in dict.fromkeys([c.get("figura")] + [o.get("figura") for o in c.get("opciones") or []
                                                                  if o["id"] in _elegidas(r.get("valor"))]) if f]
        if figuras:
            self._par("Figura", ", ".join(figuras) + " (Catálogo Armacero)", SANGRIA)
        if r.get("obs"):
            self._par("Observación", r["obs"], SANGRIA, "I")
        self._croquis(claves)
        p.ln(1.5)

    def _respuesta(self, c, valor):
        texto = P.valor_en_texto(c, valor)
        if c["tipo"] == "tabla" and texto:
            self._tabla(c, valor)
        elif texto:
            self._par("Respuesta", texto, SANGRIA)
        else:
            self._par("Respuesta", "Sin respuesta", SANGRIA, "I", self.AMBAR)

    def _tabla(self, c, filas):
        """Una respuesta de tipo tabla, como tabla (las filas fijas, si las tiene, a la izquierda)."""
        from fpdf.fonts import FontFace
        p, s, fijas = self.pdf, self._s, bool(c.get("filas"))
        cols = c["columnas"]
        cabeza = ([""] if fijas else []) + [k["titulo"] + (" (%s)" % k["unidad"] if k.get("unidad") else "") for k in cols]
        cuerpo = [([f.get("_fila", "")] if fijas else []) + [str(f.get(k["id"], "")) for k in cols] for f in filas]
        anchos = ((40,) if fijas else ()) + (24,) * len(cols)
        p.set_left_margin(self.X0 + SANGRIA)
        p.set_font("Helvetica", "", 8)
        p.set_text_color(*self.TXT)
        with p.table(col_widths=anchos, width=min(sum(anchos), self.W - SANGRIA), align="LEFT", line_height=4,
                     padding=(0.6, 1), borders_layout="HORIZONTAL_LINES", first_row_as_headings=True,
                     headings_style=FontFace(emphasis="BOLD", color=self.GRIS, fill_color=self.FONDO, size_pt=7.5)) as t:
            for fila in [cabeza] + cuerpo:
                renglon = t.row()
                for x in fila:
                    renglon.cell(s(x))
        p.set_left_margin(self.X0)
        p.ln(1)

    # ── Lo dibujado (Detalle de armadura y tablas dibujadas), como en pantalla ──
    def _dibujos(self, c, valor):
        dibujos = self.laminas.get(c["clave"])
        if dibujos and c["tipo"] == "detalle":
            self._lamina(c, valor, dibujos)
        elif dibujos:
            self._filas_dibujadas(c, valor, dibujos)

    @staticmethod
    def _encajar(dibujo, ancho_max, alto_max) -> tuple:
        _, ancho, alto = dibujo
        escala = min(ancho_max / ancho, alto_max / alto)
        return ancho * escala, alto * escala

    def _lamina(self, c, valor, dibujos):
        """El detalle armado a la izquierda y las barras aparte a la derecha (de a dos), cada una con su número, su
        figura y su nombre, en su color."""
        p, armado, figuras = self.pdf, dibujos[0], valor.get("figuras") or {}
        ancho, alto = self._encajar(armado, ANCHO_ARMADO, ALTO_ARMADO) if armado else (0, 0)
        piezas = [(d, "%d  %s  %s" % (i + 1, figuras.get(b["id"], ""), b.get("nombre", "")), COLORES[i % len(COLORES)])
                  for i, (b, d) in enumerate(zip(c["detalle"]["barras"], dibujos[1:]))]
        if p.get_y() + max(alto, (len(piezas) + 1) // 2 * (ALTO_PIEZA + 6)) + 2 > PIE:
            p.add_page()
        x0, y0 = self.X0 + SANGRIA, p.get_y() + 1
        if armado:
            p.image(io.BytesIO(armado[0]), x=x0, y=y0, w=ancho, h=alto)
        x = x0 + ANCHO_ARMADO + 6
        fin = self._galeria(piezas, x, self.X0 + self.W - x, 2, y0)
        p.set_xy(self.X0, max(y0 + alto, fin) + 1)

    def _filas_dibujadas(self, c, filas, dibujos):
        """Bajo la tabla, la figura de cada fila con sus medidas; su rótulo, lo que la distingue (las columnas que
        no son medidas de la figura)."""
        cols = [k for k in c["columnas"] if not k.get("lados")][:2]
        items = [(d, f.get("_fila") or " · ".join("%s %s" % (k["titulo"], f[k["id"]]) for k in cols if f.get(k["id"]))
                  or "Fila %d" % (i + 1), self.TXT) for i, (f, d) in enumerate(zip(filas, dibujos))]
        fin = self._galeria(items, self.X0 + SANGRIA, self.W - SANGRIA, 6, self.pdf.get_y() + 1)
        self.pdf.set_xy(self.X0, fin + 1)

    def _galeria(self, items, x, ancho, columnas, y) -> float:
        """Dibujos con su rótulo encima, `columnas` por fila desde (x, y); devuelve dónde terminan."""
        p, paso, alto_fila = self.pdf, ancho / columnas, 0
        for i, (dibujo, rotulo, color) in enumerate(items):
            if i and i % columnas == 0:
                y, alto_fila = y + alto_fila + 2, 0
            if i % columnas == 0 and y + ALTO_PIEZA + 5 > PIE:
                p.add_page()
                y = p.get_y()
            xi = x + (i % columnas) * paso
            p.set_xy(xi, y)
            p.set_font("Helvetica", "B", 7)
            p.set_text_color(*color)
            p.cell(paso - 2, 3.6, self._s(rotulo)[:60])
            alto = self._pieza(dibujo, xi, y + 4, paso - 3)
            alto_fila = max(alto_fila, 4 + alto)
        return y + alto_fila

    def _pieza(self, dibujo, x, y, ancho_max) -> float:
        p = self.pdf
        if not dibujo:
            p.set_xy(x, y)
            p.set_font("Helvetica", "I", 7)
            p.set_text_color(*self.GRIS)
            p.cell(ancho_max, 4, "Sin dibujo")
            return 4
        ancho, alto = self._encajar(dibujo, ancho_max, ALTO_PIEZA)
        p.image(io.BytesIO(dibujo[0]), x=x, y=y, w=ancho, h=alto)
        return alto

    @staticmethod
    def _claves_croquis(c, valor) -> list:
        """El croquis del criterio y el de la opción elegida."""
        return [k for k in [c.get("croquis")] + [o.get("croquis") for o in c.get("opciones") or []
                                                 if o["id"] in _elegidas(valor)] if k]

    def _croquis(self, claves):
        """Los croquis en fila, a una altura que se lee; el muy apaisado (la malla de un muro entero) se achica al
        ancho de la hoja. El que no se pudo leer, se dice."""
        imagenes, faltan = [], 0
        for clave in claves:
            datos = self.leer(clave)
            medida = _medida(datos) if datos else None
            if medida:
                imagenes.append((datos,) + self._caja(*medida))
            else:
                faltan += 1
        self._en_fila(imagenes)
        if faltan:
            self._par("Croquis", "No disponible", SANGRIA, "I", self.GRIS)

    def _caja(self, ancho_px, alto_px):
        libre = self.W - SANGRIA
        ancho = ALTO_CROQUIS * ancho_px / max(alto_px, 1)
        return (ancho, ALTO_CROQUIS) if ancho <= libre else (libre, libre * alto_px / max(ancho_px, 1))

    def _en_fila(self, imagenes):
        p = self.pdf
        x0 = x = self.X0 + SANGRIA
        y, alto_fila = p.get_y() + 1, 0
        for datos, ancho, alto in imagenes:
            if x > x0 and x + ancho > self.X0 + self.W:
                x, y, alto_fila = x0, y + alto_fila + 3, 0
            if y + alto > PIE:
                p.add_page()
                x, y, alto_fila = x0, p.get_y(), 0
            p.image(io.BytesIO(datos), x=x, y=y, w=ancho, h=alto)
            x, alto_fila = x + ancho + 4, max(alto_fila, alto)
        if imagenes:
            p.set_xy(self.X0, y + alto_fila + 1)
