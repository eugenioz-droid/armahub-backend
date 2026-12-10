# -*- coding: utf-8 -*-
"""
CORREO DIARIO DE CC CONFIRMADOS MODIFICADOS (10-dic).

EL PEDIDO. «Cuando se realicen modificaciones, que le llegue un correo a José Acacio, Constanza Retamal y por ahora a
mí… si el jueves hubo cambios, el viernes en la mañana enviar un correo; si no los hay, no se envían.» Los cambios los
detecta cc_confirmados.py en cada turno del reloj de aSa; acá se juntan y se mandan una vez al día.

QUÉ ENTRA. Lo modificado en aSa ANTES de hoy (hora de Chile) que todavía no fue a ningún correo (`avisado_el`). Un
cambio que el reloj ve tarde (el turno de las 06:00 ve lo de anoche) entra igual, porque lo que cuenta es cuándo se
modificó. Si un código se vuelve a editar, cc_confirmados reabre su fila y vuelve a entrar.

EL FORMATO lo edita Calidad en Mailing (plantilla `cc_modificados_diario`): asunto, cuerpo y destinatarios. Variables:
{{fecha}} (el día o los días de los cambios), {{cantidad}}, {{tabla}} (la tabla, armada acá) y {{enlace}}.

EN COPIA (10-dic) el cubicador a cargo de cada código, si su login de aSa calza con un usuario activo de ArmaHub
(`correo_de_login`). Más adelante, el USC de la obra (todavía no está asignado en la plataforma).

CUÁNDO. En el primer turno del reloj del día (06:00) y, si ése falló, en el siguiente: un correo por día como máximo
(`correo_envios_auto`). Con la plantilla apagada o sin destinatarios no se manda nada.

Sin rutas: el reloj llama a `enviar_diario`; la prueba la pide Mailing (admin.py).
"""
from __future__ import annotations

import html
import logging
import os
from datetime import date, datetime
from typing import Callable, Optional

from .asa_barras import diam_mm
from .db import get_conn
from .nombres_cubicadores import correo_de_login

log = logging.getLogger("armahub.correo_cc_modificados")

CLAVE = "cc_modificados_diario"
ZONA = "America/Santiago"
# Lo que pinta la tabla del correo, en el orden de la pantalla de Auditorías.
COLUMNAS = ("Código", "Obra", "Cubicador a cargo", "Estado", "Modificado", "Kg al confirmar", "Kg hoy",
            "Diferencia", "Barras")
VERDE, ROJO, GRIS, BORDE = "#4E7F16", "#B42318", "#687582", "#D9DDE3"
NUM = "text-align:right;white-space:nowrap;"

SQL_FILAS = """
    SELECT m.id, m.control_code, m.obra, m.descr, m.cubicador, COALESCE(p.estado, m.estado),
           m.modificado_el AT TIME ZONE %s, m.kg_confirmado, m.kg_actual, m.cambios, m.reprogramado_el
      FROM cc_modificados m
      LEFT JOIN asa_pedidos p ON p.control_code = m.control_code
     WHERE {donde}
     ORDER BY (COALESCE(p.estado, m.estado) = 'Processed') DESC, m.modificado_el DESC"""


# ---------------------------------------------------------------------------
# Reglas puras
# ---------------------------------------------------------------------------
def _num(v) -> Optional[float]:
    return float(v) if v is not None else None


def fila(r) -> dict:
    return {"id": r[0], "cc": r[1], "obra": r[2] or "", "descr": r[3] or "", "cubicador": r[4] or "",
            "estado": r[5] or "", "modificado": r[6], "kg_confirmado": _num(r[7]), "kg_actual": _num(r[8]),
            "cambios": r[9], "reprogramado": bool(r[10])}


def _kg(v: Optional[float]) -> str:
    return "—" if v is None else "{:,.0f}".format(v).replace(",", ".")


def diferencia(f: dict) -> Optional[float]:
    if f["kg_confirmado"] is None or f["kg_actual"] is None:
        return None
    return f["kg_actual"] - f["kg_confirmado"]


def barras(f: dict) -> str:
    """«+2 · −1 · 3 cambiadas», como la pantalla; «Sin foto» si no hubo foto antes del cambio."""
    if not f["cambios"]:
        return "Sin foto"
    n = f["cambios"].get("n") or {}
    partes = (["+%d" % n["agregadas"]] if n.get("agregadas") else []) + \
             (["−%d" % n["quitadas"]] if n.get("quitadas") else []) + \
             (["%d cambiada%s" % (n["cambiadas"], "s" if n["cambiadas"] > 1 else "")] if n.get("cambiadas") else [])
    return " · ".join(partes) or "Sin cambios de barras"


def por_diametro(f: dict) -> str:
    """«φ12 +35 · φ16 −10»: en qué diámetro se movieron los kilos. aSa escribe el φ como texto («12mm»)."""
    pd = (f["cambios"] or {}).get("por_diametro") or []
    return " · ".join("φ%g %s%s" % (diam_mm(x[0]), "+" if x[2] - x[1] > 0 else "−", _kg(abs(x[2] - x[1])))
                      for x in pd)


def texto_fecha(filas: list) -> str:
    """El día de los cambios, «09-12-2026»; si son varios días, «06-12 al 08-12-2026»."""
    dias = sorted({f["modificado"].date() for f in filas if f["modificado"]})
    if not dias:
        return ""
    if len(dias) == 1:
        return dias[0].strftime("%d-%m-%Y")
    return "%s al %s" % (dias[0].strftime("%d-%m"), dias[-1].strftime("%d-%m-%Y"))


def _celda(texto: str, extra: str = "") -> str:
    return '<td style="padding:6px 8px;border-bottom:1px solid %s;%s">%s</td>' % (BORDE, extra, texto)


def _chico(texto: str) -> str:
    return '<br><span style="color:%s;font-size:11px;">%s</span>' % (GRIS, html.escape(texto)) if texto else ""


def _celda_diferencia(f: dict) -> str:
    d = diferencia(f)
    if d is None:
        return _celda('<b style="color:%s;">—</b>' % GRIS, NUM)
    color = GRIS if abs(d) < 1 else (ROJO if d < 0 else VERDE)
    signo = "+" if d >= 1 else ("−" if d <= -1 else "")
    return _celda('<b style="color:%s;">%s%s</b>%s' % (color, signo, _kg(abs(d)), _chico(por_diametro(f))), NUM)


def _celda_estado(f: dict) -> str:
    texto = html.escape(f["estado"]) + (" · Reprogramado" if f["reprogramado"] else "")
    rojo = "color:%s;font-weight:600;" % ROJO if f["estado"] == "Processed" else ""
    return _celda(texto, "white-space:nowrap;" + rojo)


def _fila_html(f: dict, nombre: Callable[[str], str]) -> str:
    """Processed en rojo: el código ya se está fabricando con los kilos cambiados."""
    return "<tr>" + "".join([
        _celda("<b>%s</b>" % html.escape(f["cc"]), "white-space:nowrap;"),
        _celda(html.escape(f["obra"]) + _chico(f["descr"])),
        _celda(html.escape(nombre(f["cubicador"]))),
        _celda_estado(f),
        _celda(f["modificado"].strftime("%d-%m %H:%M") if f["modificado"] else "—", "white-space:nowrap;"),
        _celda(_kg(f["kg_confirmado"]), NUM),
        _celda(_kg(f["kg_actual"]), NUM),
        _celda_diferencia(f),
        _celda(html.escape(barras(f)), "white-space:nowrap;"),
    ]) + "</tr>"


def tabla_html(filas: list, nombre: Callable[[str], str] = lambda x: x) -> str:
    cab = "".join('<th style="padding:6px 8px;text-align:%s;background:#F3F4F6;border-bottom:2px solid %s;'
                  'font-size:12px;color:#292D32;white-space:nowrap;">%s</th>'
                  % ("right" if c.startswith("Kg") or c == "Diferencia" else "left", BORDE, c) for c in COLUMNAS)
    return ('<table cellspacing="0" cellpadding="0" style="border-collapse:collapse;font-family:Arial,sans-serif;'
            'font-size:13px;color:#292D32;margin:12px 0;"><thead><tr>%s</tr></thead><tbody>%s</tbody></table>'
            % (cab, "".join(_fila_html(f, nombre) for f in filas)))


def rellenar(texto: str, valores: dict) -> str:
    for k, v in valores.items():
        texto = texto.replace("{{" + k + "}}", str(v))
    return texto


def armar(plantilla: dict, filas: list, nombre: Callable[[str], str], enlace: str) -> tuple:
    """(asunto, html) de la plantilla con las filas."""
    valores = {"fecha": texto_fecha(filas), "cantidad": len(filas), "tabla": tabla_html(filas, nombre),
               "enlace": enlace}
    cuerpo = '<div style="font-family:Arial,sans-serif;font-size:14px;color:#292D32;">%s</div>' % \
        rellenar(plantilla.get("cuerpo") or "{{tabla}}", valores)
    return rellenar(plantilla.get("asunto") or "CC confirmados modificados · {{fecha}}", valores), cuerpo


def destinatarios(texto: str) -> list:
    out = []
    for d in (texto or "").replace(";", ",").replace("\n", ",").split(","):
        d = d.strip()
        if "@" in d and d.lower() not in [x.lower() for x in out]:
            out.append(d)
    return out


def enlace() -> str:
    base = (os.getenv("APP_URL", "") or "").strip().rstrip("/")
    return "%s/#mod=reclamos&tab=auditorias&sub=confirmados" % base if base else ""


# ---------------------------------------------------------------------------
# Lecturas
# ---------------------------------------------------------------------------
def hoy_chile() -> date:
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo(ZONA)).date()


def plantilla(cur) -> Optional[dict]:
    cur.execute("SELECT asunto, cuerpo, activo, destinatarios FROM correo_templates WHERE clave = %s", (CLAVE,))
    r = cur.fetchone()
    return {"asunto": r[0], "cuerpo": r[1], "activo": bool(r[2]), "destinatarios": r[3] or ""} if r else None


def pendientes(cur, hoy: date) -> list:
    """Lo modificado antes de hoy que todavía no fue a un correo."""
    cur.execute(SQL_FILAS.format(donde="m.avisado_el IS NULL AND m.modificado_el < (%s::date AT TIME ZONE %s)"),
                (ZONA, hoy, ZONA))
    return [fila(r) for r in cur.fetchall()]


def del_ultimo_dia(cur) -> list:
    """Para la prueba: lo del último día con cambios, se haya avisado o no."""
    cur.execute("SELECT MAX((modificado_el AT TIME ZONE %s)::date) FROM cc_modificados", (ZONA,))
    dia = cur.fetchone()[0]
    if not dia:
        return []
    cur.execute(SQL_FILAS.format(donde="(m.modificado_el AT TIME ZONE %s)::date = %s"), (ZONA, ZONA, dia))
    return [fila(r) for r in cur.fetchall()]


def ya_enviado(cur, hoy: date) -> bool:
    cur.execute("SELECT 1 FROM correo_envios_auto WHERE clave = %s AND dia = %s AND estado = 'enviado' LIMIT 1",
                (CLAVE, hoy))
    return cur.fetchone() is not None


# ---------------------------------------------------------------------------
# Envíos
# ---------------------------------------------------------------------------
def _nombre_de(nombres: Optional[dict]) -> Callable[[str], str]:
    mapa = nombres or {}
    return lambda login: mapa.get((login or "").strip(), login or "")


def copia(cur, filas: list, para: list) -> list:
    """Los cubicadores a cargo de los códigos del correo, sin repetir ni duplicar a los destinatarios."""
    ya = {d.lower() for d in para}
    out = []
    for login in sorted({f["cubicador"] for f in filas if f["cubicador"]}):
        correo = correo_de_login(cur, login)
        if correo and correo.lower() not in ya:
            ya.add(correo.lower())
            out.append(correo)
    return out


def _mandar(cur, p: dict, filas: list, para: list, nombres_de: Optional[Callable], hoy: date) -> tuple:
    """Manda el correo, lo anota en la bitácora y, si salió, marca los códigos como avisados."""
    from . import mailer
    asunto, cuerpo = armar(p, filas, _nombre_de(nombres_de(cur) if nombres_de else None), enlace())
    cc = copia(cur, filas, para)
    try:
        mailer.send_email(to=para, subject=asunto, html=cuerpo, cc=cc or None)
        estado, error = "enviado", None
    except Exception as e:   # el reloj no se cae por un correo; queda en la bitácora
        estado, error = "error", str(e)[:500]
    cur.execute("""INSERT INTO correo_envios_auto (clave, dia, destinatarios, cantidad, estado, error)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (CLAVE, hoy, ", ".join(para) + (" · cc: " + ", ".join(cc) if cc else ""), len(filas), estado, error))
    if estado == "enviado":
        cur.execute("UPDATE cc_modificados SET avisado_el = now() WHERE id = ANY(%s)", ([f["id"] for f in filas],))
    return estado, error, cc


def enviar_diario(nombres_de: Optional[Callable] = None, hoy: Optional[date] = None) -> dict:
    """Lo llama el reloj en cada turno: manda el correo del día si toca. `nombres_de(cur)` da el mapa login → nombre."""
    hoy = hoy or hoy_chile()
    with get_conn() as conn:
        with conn.cursor() as cur:
            p = plantilla(cur)
            if not p or not p["activo"]:
                return {"enviado": False, "motivo": "plantilla apagada"}
            para = destinatarios(p["destinatarios"])
            if not para:
                return {"enviado": False, "motivo": "sin destinatarios"}
            if ya_enviado(cur, hoy):
                return {"enviado": False, "motivo": "ya se envió hoy"}
            filas = pendientes(cur, hoy)
            if not filas:
                return {"enviado": False, "motivo": "sin cambios"}
            estado, error, cc = _mandar(cur, p, filas, para, nombres_de, hoy)
        conn.commit()
    log.info("Correo CC modificados: %s (%d códigos) a %s, cc %s", estado, len(filas), ", ".join(para), ", ".join(cc))
    return {"enviado": estado == "enviado", "cantidad": len(filas), "error": error}


def enviar_prueba(cur, destino: str, nombres: Optional[dict]) -> dict:
    """La prueba de Mailing: la plantilla guardada con lo pendiente (o, si no hay, lo del último día con cambios),
    SÓLO a quien la pide. No marca nada como avisado."""
    from . import mailer
    p = plantilla(cur)
    if not p:
        raise LookupError("No existe la plantilla %s" % CLAVE)
    filas = pendientes(cur, hoy_chile()) or del_ultimo_dia(cur)
    if not filas:
        raise LookupError("No hay cambios registrados para armar la prueba")
    asunto, cuerpo = armar(p, filas, _nombre_de(nombres), enlace())
    para = destinatarios(p["destinatarios"])
    cc = copia(cur, filas, para)
    aviso = ('<p style="background:#FFF4E5;padding:8px 12px;border-radius:6px;font-size:12px;color:#7A4A00;">'
             'Prueba: sólo te llega a ti. El correo real irá a %s%s%s.</p>'
             % (html.escape(", ".join(para)) or "(sin destinatarios)",
                " con copia a " + html.escape(", ".join(cc)) if cc else "",
                "" if p["activo"] else " cuando se active el envío automático"))
    mailer.send_email(to=[destino], subject="[Prueba] " + asunto, html=aviso + cuerpo)
    return {"destino": destino, "cantidad": len(filas), "fecha": texto_fecha(filas), "destinatarios": para,
            "copia": cc, "activo": p["activo"]}
