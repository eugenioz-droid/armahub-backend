# -*- coding: utf-8 -*-
"""
DEEP AUDIT › EL INFORME DE CIERRE (30-nov, SPECS §16.4, fase 3).

Lo que queda de una corrida cuando se revisó: los hallazgos CONFIRMADOS, por familia (CC ·
descripción · hallazgo · kg · quién lo validó y su nota), y al final el resumen por regla
(confirmados, descartados, pendientes y los kilos de lo confirmado).

La misma hoja que el informe de auditoría (hoja_pdf.HojaPDF: fpdf2, fuentes integradas, los
colores de tokens.json y el pie «Generado por ArmaHub»): acá sólo cambia lo que se escribe.
Sin rutas.
"""
from .hoja_pdf import HojaPDF
from .deep_audit import NOMBRE_REGLA

ESTADO_REVISION = {"cerrada": "REVISADA", "en_curso": "EN REVISIÓN", "planificada": "POR REVISAR"}


def estado_revision(hs: list) -> str:
    """Como en la lista de la pantalla: sin pendientes, revisada; con alguno revisado, en revisión."""
    revisados = sum(1 for h in hs if h["estado"] != "pendiente")
    if revisados >= len(hs):
        return "cerrada"
    return "en_curso" if revisados else "planificada"


def por_regla(hs: list) -> list:
    """[(regla, [hallazgos])] en el orden de las familias de la pantalla."""
    orden = list(NOMBRE_REGLA)
    reglas = sorted({h["regla"] for h in hs}, key=lambda r: orden.index(r) if r in orden else len(orden))
    return [(r, [h for h in hs if h["regla"] == r]) for r in reglas]


def resumen(hs: list) -> list:
    """Una fila por regla: hallazgos, confirmados, descartados, pendientes y kg confirmados."""
    filas = []
    for regla, de in por_regla(hs):
        conf = [h for h in de if h["estado"] == "confirmado"]
        filas.append({"regla": regla, "n": len(de), "confirmados": len(conf),
                      "descartados": sum(1 for h in de if h["estado"] == "descartado"),
                      "pendientes": sum(1 for h in de if h["estado"] == "pendiente"),
                      "kg": round(sum(h["kg"] or 0 for h in conf), 1)})
    return filas


def _corto(correo) -> str:
    return (correo or "").split("@")[0]


def _kg(v) -> str:
    return "{:,.0f}".format(v or 0).replace(",", ".")


class InformeCierre(HojaPDF):
    """El informe de cierre de una corrida (deep_audit.corrida): self.a es la corrida."""

    def __init__(self, corrida: dict):
        super().__init__()
        self.a = corrida
        # Las tablas pueden pasar de una hoja: que fpdf2 corte solo, antes del pie.
        self.pdf.set_auto_page_break(True, margin=20)
        self.descr = {c["cc"]: c.get("descr") or "" for c in corrida.get("foto") or []}

    def build(self) -> bytes:
        hs = self.a["hallazgos"]
        conf = [h for h in hs if h["estado"] == "confirmado"]
        self._encabezado()
        self._titulo("Hallazgos confirmados")
        if not conf:
            self._linea("Sin hallazgos confirmados.", "I", self.GRIS)
        for regla, de in por_regla(conf):
            self._familia(regla, de)
        self._resumen_reglas(hs)
        return self._bytes()

    def _encabezado(self):
        p, a, s = self.pdf, self.a, self._s
        hs, k = a["hallazgos"], a.get("kpis") or {}
        est = estado_revision(hs)
        p.set_font("Helvetica", "B", 15)
        p.set_text_color(*self.TXT)
        p.cell(150, 8, s("Informe de cierre DA-%s" % a["id"]))
        p.set_font("Helvetica", "B", 8)
        p.set_fill_color(*(self.VERDE if est == "cerrada" else self.AMBAR))
        p.set_text_color(255, 255, 255)
        p.cell(36, 6, s(ESTADO_REVISION[est]), align="C", fill=True, new_x="LMARGIN", new_y="NEXT")
        p.set_fill_color(255, 255, 255)
        p.set_font("Helvetica", "", 9.5)
        p.set_text_color(*self.GRIS)
        p.cell(0, 5, s("%s · Deep Audit" % a.get("obra", "")), new_x="LMARGIN", new_y="NEXT")
        p.ln(1.5)
        n = {e: sum(1 for h in hs if h["estado"] == e) for e in ("confirmado", "descartado")}
        ficha = [("Auditó", a.get("creado_nombre") or _corto(a.get("creado_por"))),
                 ("Fecha", self._fecha(a.get("creado_el"))),
                 ("Obra", "%s CC · %s kg" % (k.get("ccs", len(self.descr)), _kg(k.get("kg_total")))),
                 ("Revisión", "%d de %d revisados · %d confirmados · %d descartados" % (
                     n["confirmado"] + n["descartado"], len(hs), n["confirmado"], n["descartado"]))]
        y0 = p.get_y()
        for i, (etq, v) in enumerate(ficha):
            p.set_xy(self.X0 + (i % 2) * 93, y0 + (i // 2) * 5)
            self._dato(etq, v, 76)
        p.set_draw_color(*self.BORDE)
        p.line(self.X0, y0 + 11, self.X0 + self.W, y0 + 11)
        p.set_xy(self.X0, y0 + 14)

    def _tabla(self, anchos, alineado, cabecera, filas):
        from fpdf.fonts import FontFace
        p, s = self.pdf, self._s
        cab = FontFace(emphasis="BOLD", color=self.GRIS, fill_color=self.FONDO, size_pt=7.5)
        p.set_font("Helvetica", "", 7.5)
        p.set_text_color(*self.TXT)
        with p.table(col_widths=anchos, width=self.W, line_height=3.6, padding=(0.7, 1), text_align=alineado,
                     borders_layout="HORIZONTAL_LINES", headings_style=cab, first_row_as_headings=True) as t:
            for fila in [cabecera] + filas:
                r = t.row()
                for x in fila:
                    r.cell(s(x))
        p.ln(3)

    def _familia(self, regla, hs):
        p, s = self.pdf, self._s
        p.set_font("Helvetica", "B", 8.5)
        p.set_text_color(*self.TXT)
        p.cell(0, 5, s("%s · %d" % (NOMBRE_REGLA.get(regla, regla), len(hs))), new_x="LMARGIN", new_y="NEXT")
        filas = [[h["cc"] or "Obra", self.descr.get(h["cc"], ""),
                  h["titulo"] + ("\nNota: " + h["nota"] if h.get("nota") else ""),
                  _kg(h["kg"]) if h["kg"] else "",
                  "%s %s" % (h.get("revisado_nombre") or _corto(h.get("revisado_por")), self._fecha(h.get("revisado_el")))]
                 for h in hs]
        self._tabla((14, 34, 88, 14, 36), ("LEFT", "LEFT", "LEFT", "RIGHT", "LEFT"),
                    ["CC", "Descripción", "Hallazgo", "Kg", "Validó"], filas)

    def _resumen_reglas(self, hs):
        filas = resumen(hs)
        if not filas:
            return
        self._titulo("Resumen por regla")
        tot = {x: sum(f[x] for f in filas) for x in ("n", "confirmados", "descartados", "pendientes", "kg")}
        cuerpo = [[NOMBRE_REGLA.get(f["regla"], f["regla"]), f["n"], f["confirmados"], f["descartados"], f["pendientes"],
                   _kg(f["kg"])] for f in filas]
        cuerpo.append(["Total", tot["n"], tot["confirmados"], tot["descartados"], tot["pendientes"], _kg(tot["kg"])])
        self._tabla((56, 26, 26, 26, 26, 26), ("LEFT", "RIGHT", "RIGHT", "RIGHT", "RIGHT", "RIGHT"),
                    ["Regla", "Hallazgos", "Confirmados", "Descartados", "Pendientes", "Kg confirmados"],
                    [[str(x) for x in f] for f in cuerpo])
