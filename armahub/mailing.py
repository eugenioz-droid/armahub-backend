# -*- coding: utf-8 -*-
"""
MAILING (10-dic): los correos que manda ArmaHub, a qué área y pestaña pertenece cada uno, y su historial.

EL PEDIDO. [Usuario 10-dic: «meter mailing [en Administración] y sacarlo de calidad… que esa sección tenga sub tabs y
permita diferenciar a qué corresponde cada correo, o a qué área… funciones mínimas para administrar y visualizar los
correos que ya están automatizados, a qué tab o área involucra».] Las rutas están en admin.py (Administración ›
Mailing, sólo admin); acá, el catálogo y las consultas. Sin rutas: lo importan admin.py y auditorias.py.

POR QUÉ EL CATÁLOGO VA EN CÓDIGO Y NO EN UNA TABLA. Un correo existe porque una línea de código lo manda
(`send_email`). Su área, la pestaña que lo origina, cuándo sale y a quién son la descripción de ESA línea: si
vivieran en la base se desfasarían del código sin que nada avise, y editarlas ahí no cambiaría ningún envío. En
código cambian en el mismo commit que el envío, y tests/test_mailing.py revisa que cada `send_email` del repositorio
tenga su fila acá. Lo que sí es dato editable sigue en la base: el texto de cada plantilla (`correo_templates`), sus
destinatarios fijos, el interruptor (`activo`) y, desde la mig 197, el área de la plantilla (una plantilla creada a
mano en Mailing no está en el catálogo: su área es la de la subpestaña donde se creó).

LAS BITÁCORAS. Cada envío ya quedaba anotado en su lado: `reclamo_envios` (informe y avisos de reclamo),
`protocolo_envios` (protocolo de cubicación), `correo_envios_auto` (correo diario de CC modificados) y `audit_log`
(correos de prueba). Los de auditorías no se anotaban: desde el 10-dic van a `correo_envios_auto` con su clave
(`registrar_envio`). El historial es la unión de las cuatro, sin copiar nada.
"""
from __future__ import annotations

import logging

from .db import get_conn

log = logging.getLogger("armahub.mailing")

# Las áreas, en el orden de las subpestañas de Mailing.
AREAS = ("Calidad", "Auditorías", "Obras", "Plataforma")

VARIABLES_RECLAMO = ("correlativo", "titulo", "proyecto", "cliente", "estado", "responsable", "fecha_cierre")


def _correo(clave, nombre, area, pestana, disparo, destinatarios, plantilla=None, interruptor=False, prueba=None,
            variables=(), sin_disparo=False, copia=""):
    return {"clave": clave, "nombre": nombre, "area": area, "pestana": pestana, "disparo": disparo,
            "destinatarios": destinatarios, "plantilla": plantilla, "interruptor": interruptor, "prueba": prueba,
            "variables": list(variables), "sin_disparo": sin_disparo, "copia": copia}


# TODOS LOS CORREOS QUE MANDA LA PLATAFORMA. `plantilla`: la clave en correo_templates (None = cuerpo fijo en código).
# `interruptor`: la plantilla tiene «Envío automático activo» y el envío lo respeta. `prueba`: 'general' (el correo de
# prueba de la plataforma) o 'plantilla' (la plantilla con datos reales, sólo a quien la pide).
CORREOS = (
    _correo("informe_validado", "Informe de reclamo cerrado", "Calidad", "Calidad › Cierre Reclamos",
            "A mano: «Enviar» en un reclamo cerrado, con el PDF", "Según el caso: involucrados de la obra",
            plantilla="informe_validado", variables=VARIABLES_RECLAMO),
    _correo("aviso_reclamo_externo", "Aviso de reclamo de cliente", "Calidad", "Calidad › Reclamos",
            "Sin disparo: el envío existe, no está conectado",
            "Según el caso: responsable, creador y Jefa de Calidad",
            plantilla="aviso_reclamo_externo", variables=VARIABLES_RECLAMO, sin_disparo=True),
    _correo("aviso_reclamo_interno", "Aviso de reclamo interno", "Calidad", "Calidad › Reclamos",
            "Sin disparo: el envío existe, no está conectado",
            "Según el caso: jefe del área, creador y Jefa de Calidad",
            plantilla="aviso_reclamo_interno", variables=VARIABLES_RECLAMO, sin_disparo=True),
    _correo("cc_modificados_diario", "CC confirmados modificados", "Auditorías",
            "Calidad › Auditorías › CC Confirmados Modificados", "Diario, 06:00, si hubo cambios el día anterior",
            "Fijos", plantilla="cc_modificados_diario", interruptor=True, prueba="plantilla",
            variables=("fecha", "cantidad", "tabla", "enlace"),
            copia="Copia: cubicador a cargo de cada código"),
    _correo("auditoria_asignada", "Auditoría asignada", "Auditorías", "Calidad › Auditorías",
            "Al crear una auditoría", "Según el caso: auditor, cada auditado (el suyo) y copia a administración"),
    _correo("auditoria_cerrada", "Auditoría cerrada · resultado", "Auditorías", "Calidad › Auditorías",
            "Al cerrar una auditoría", "Según el caso: auditor, auditados y administración"),
    _correo("protocolo_envio", "Protocolo de cubicación (PDF)", "Obras", "Obras › Protocolos",
            "A mano: «Enviar» en el protocolo de una obra", "Según el caso: los que escribe quien envía"),
    _correo("correo_prueba", "Correo de prueba", "Plataforma", "Administración › Mailing",
            "A mano: «Enviar prueba»", "Quien lo pide", prueba="general"),
)
_POR_CLAVE = {c["clave"]: c for c in CORREOS}
_POR_PLANTILLA = {c["plantilla"]: c for c in CORREOS if c["plantilla"]}


def correo(clave: str):
    """La fila del catálogo, o None."""
    return _POR_CLAVE.get(clave)


def de_plantilla(clave_plantilla: str):
    """El correo que usa esa plantilla, o None (una plantilla creada a mano no la usa ningún envío)."""
    return _POR_PLANTILLA.get(clave_plantilla)


def con_interruptor() -> tuple:
    """Las plantillas cuyo envío respeta «Envío automático activo»."""
    return tuple(c["plantilla"] for c in CORREOS if c["interruptor"])


# ---------------------------------------------------------------------------
# Historial: la unión de las bitácoras
# ---------------------------------------------------------------------------
# Columnas: clave, fecha, destinatarios, asunto, estado (enviado | error), error, por, prueba, referencia.
SQL_ENVIOS = """
    SELECT clave, enviado_el AS fecha, destinatarios, COALESCE(asunto, '') AS asunto,
           CASE WHEN estado = 'enviado' THEN 'enviado' ELSE 'error' END AS estado, error, 'sistema' AS por,
           FALSE AS prueba, CASE WHEN cantidad IS NOT NULL THEN cantidad::text || ' código(s)' ELSE '' END AS referencia
      FROM correo_envios_auto
    UNION ALL
    SELECT CASE WHEN COALESCE(e.evento, 'informe_manual') = 'informe_manual' THEN 'informe_validado' ELSE e.evento END,
           e.fecha, e.destinatarios, COALESCE(e.asunto, ''),
           CASE WHEN e.estado = 'enviado' THEN 'enviado' ELSE 'error' END, e.error, e.enviado_por, FALSE,
           CASE WHEN r.anio_calidad IS NOT NULL AND r.numero_calidad IS NOT NULL
                THEN r.anio_calidad::text || '-' || lpad(r.numero_calidad::text, 3, '0')
                ELSE 'Reclamo #' || e.reclamo_id::text END
      FROM reclamo_envios e LEFT JOIN reclamos r ON r.id = e.reclamo_id
    UNION ALL
    SELECT 'protocolo_envio', enviado_el, para, COALESCE(asunto, ''), 'enviado', NULL, enviado_por, FALSE,
           id_proyecto || ' · v' || version::text
      FROM protocolo_envios
    UNION ALL
    SELECT CASE WHEN accion = 'correo_prueba' THEN 'correo_prueba' ELSE COALESCE(detalle, '') END,
           fecha::timestamp AT TIME ZONE 'UTC', usuario, '', 'enviado', NULL, usuario, accion <> 'correo_prueba', ''
      FROM audit_log WHERE accion IN ('correo_prueba', 'correo_template_prueba')
"""


def _texto(v):
    return v.isoformat() if hasattr(v, "isoformat") else (str(v) if v is not None else None)


def historial(cur, limite: int = 300) -> list:
    """Los últimos envíos de todas las fuentes, del más nuevo al más viejo."""
    cur.execute("SELECT * FROM (" + SQL_ENVIOS + ") t ORDER BY fecha DESC NULLS LAST LIMIT %s", (int(limite),))
    filas = []
    for r in cur.fetchall():
        c = correo(r[0]) or {}
        filas.append({"clave": r[0], "nombre": c.get("nombre") or r[0], "area": c.get("area") or "",
                      "fecha": _texto(r[1]), "destinatarios": r[2] or "", "asunto": r[3] or "", "estado": r[4],
                      "error": r[5] or "", "por": r[6] or "", "prueba": bool(r[7]), "referencia": r[8] or ""})
    return filas


def resumen(cur) -> dict:
    """Por correo: último envío, cuántos y cuántos con error (las pruebas de una plantilla no cuentan)."""
    cur.execute("""SELECT clave, MAX(fecha), COUNT(*), COUNT(*) FILTER (WHERE estado = 'error')
                     FROM (""" + SQL_ENVIOS + """) t WHERE NOT prueba GROUP BY clave""")
    return {r[0]: {"ultimo": _texto(r[1]), "cantidad": int(r[2]), "errores": int(r[3])} for r in cur.fetchall()}


def _estado(c: dict, plantilla) -> str:
    if c["sin_disparo"]:
        return "sin_disparo"
    if not c["interruptor"]:
        return "siempre"
    if not plantilla:
        return "sin_plantilla"
    return "activo" if plantilla["activo"] else "apagado"


def _plantillas(cur) -> dict:
    cur.execute("SELECT id, clave, activo, destinatarios FROM correo_templates")
    return {r[1]: {"id": r[0], "activo": bool(r[2]), "destinatarios": r[3] or ""} for r in cur.fetchall()}


def automaticos(cur) -> list:
    """Todo el catálogo, con su plantilla (si la tiene), su estado y lo que dicen las bitácoras."""
    plantillas, envios = _plantillas(cur), resumen(cur)
    filas = []
    for c in CORREOS:
        p = plantillas.get(c["plantilla"]) if c["plantilla"] else None
        destinatarios = c["destinatarios"]
        if c["interruptor"]:
            destinatarios = (p or {}).get("destinatarios") or "Sin destinatarios"
        e = envios.get(c["clave"], {})
        filas.append(dict(c, destinatarios=destinatarios, plantilla_id=(p or {}).get("id"), estado=_estado(c, p),
                          ultimo=e.get("ultimo"), cantidad=e.get("cantidad", 0), errores=e.get("errores", 0)))
    return filas


def fijar_activo(cur, clave: str, activo: bool) -> None:
    """Enciende o apaga el envío de un correo con interruptor. LookupError si no lo tiene o falta la plantilla."""
    c = correo(clave)
    if not c or not c["interruptor"]:
        raise LookupError("Este correo no tiene interruptor")
    cur.execute("UPDATE correo_templates SET activo = %s, fecha_actualizacion = now() WHERE clave = %s",
                (bool(activo), c["plantilla"]))
    if cur.rowcount == 0:
        raise LookupError("Falta la plantilla %s" % c["plantilla"])


def area_de_plantilla(clave_plantilla: str, area_guardada: str) -> str:
    """El área con que se agrupa una plantilla: la del catálogo si un envío la usa; si no, la guardada; si no, «Otras»."""
    c = de_plantilla(clave_plantilla)
    return (c and c["area"]) or (area_guardada or "").strip() or "Otras"


def registrar_envio(clave: str, destinatarios: list, asunto: str, error: str = None) -> None:
    """Anota un envío en `correo_envios_auto` (los que no tienen bitácora propia: auditorías). Nunca falla: el correo
    ya salió (o ya falló) y el registro no puede tumbar lo que se estaba haciendo."""
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO correo_envios_auto (clave, dia, destinatarios, estado, error, asunto)
                               VALUES (%s, (now() AT TIME ZONE 'America/Santiago')::date, %s, %s, %s, %s)""",
                            (clave, ", ".join(destinatarios or []), "error" if error else "enviado",
                             (error or None) and str(error)[:500], (asunto or "")[:500]))
    except Exception as e:   # noqa: BLE001 — la bitácora no decide nada
        log.warning("Envío %s no registrado: %s", clave, e)
