# -*- coding: utf-8 -*-
"""
LA HOJA DE LOS INFORMES PDF DE ARMAHUB (30-nov).

Lo común del informe de auditoría (auditorias._InformePDF) y del informe de cierre de Deep
Audit (deep_audit_pdf.InformeCierre): fpdf2 con sus fuentes integradas, A4 con márgenes de
12 mm, los colores de tokens.json, el pie «Generado por ArmaHub el … · página n de N» y lo
que se escribe en cualquier informe (título de sección, línea suelta, dato con etiqueta).
Cada informe hereda de acá y pone lo suyo. Sin rutas.
"""
from datetime import datetime, timezone


class HojaPDF:
    # Los colores son los tokens del Sistema de Diseño Armacero (tokens.json).
    TXT, GRIS, BORDE, FONDO = (41, 45, 50), (104, 117, 130), (217, 221, 227), (243, 244, 246)
    VERDE, ROJO, AMBAR, AZUL = (36, 132, 71), (220, 38, 38), (217, 119, 6), (16, 79, 158)
    X0, W = 12, 186

    def __init__(self):
        from fpdf import FPDF
        s, borde, gris = self._s, self.BORDE, self.GRIS
        hoy = datetime.now(timezone.utc).strftime("%d-%m-%Y")

        class _Hoja(FPDF):
            def footer(hoja):
                hoja.set_y(-16)
                hoja.set_draw_color(*borde)
                hoja.line(12, hoja.get_y(), 198, hoja.get_y())
                hoja.set_font("Helvetica", "", 6.5)
                hoja.set_text_color(*gris)
                hoja.cell(0, 5, s("Generado por ArmaHub el %s · página %d de {nb}" % (hoy, hoja.page_no())))

        self.pdf = _Hoja(orientation="P", unit="mm", format="A4")
        self.pdf.set_margins(12, 12, 12)
        self.pdf.set_auto_page_break(False)
        self.pdf.add_page()

    @staticmethod
    def _s(t):
        """Las fuentes integradas de fpdf2 son Latin-1: lo que no entra se reemplaza en vez
        de reventar el informe."""
        if t is None:
            return ""
        t = str(t)
        for a, b in (("→", "->"), ("—", "-"), ("–", "-"), ("…", "..."), ("↱", "(gancho)"),
                     ("’", "'"), ("φ", "ø")):
            t = t.replace(a, b)
        return t.encode("latin-1", "replace").decode("latin-1")

    @staticmethod
    def _fecha(iso):
        if not iso:
            return "-"
        y, m, d = str(iso)[:10].split("-")
        return "%s-%s-%s" % (d, m, y)

    def _bytes(self) -> bytes:
        import io
        buf = io.BytesIO()
        self.pdf.output(buf)
        return buf.getvalue()

    def _titulo(self, texto):
        p = self.pdf
        p.set_font("Helvetica", "B", 10)
        p.set_text_color(*self.AZUL)
        p.cell(0, 5, self._s(texto), new_x="LMARGIN", new_y="NEXT")
        p.ln(1)

    def _linea(self, texto, estilo="", color=None):
        p = self.pdf
        p.set_font("Helvetica", estilo, 7.5)
        p.set_text_color(*(color or self.TXT))
        p.multi_cell(self.W, 3.8, self._s(texto), align="L", new_x="LMARGIN", new_y="NEXT")
        p.ln(2)

    def _dato(self, k, v, ancho, multi=False):
        p = self.pdf
        p.set_font("Helvetica", "B", 8)
        p.set_text_color(*self.GRIS)
        p.cell(17, 5, self._s(k))
        p.set_font("Helvetica", "", 8)
        p.set_text_color(*self.TXT)
        if multi:
            p.multi_cell(ancho, 5, self._s(v), align="L", new_x="LMARGIN", new_y="NEXT")
        else:
            p.cell(ancho, 5, self._s(v))
