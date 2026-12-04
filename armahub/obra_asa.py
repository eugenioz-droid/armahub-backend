# -*- coding: utf-8 -*-
"""
TRAER UNA OBRA DE aSa A ArmaHub — la única puerta (13-oct). Lógica sin HTTP (PROTOCOLO_GENERAL_REP §10): la
usan las rutas de Cubicaciones y Programación (programacion.adoptar_obra, que la envuelve), los reclamos, Mis obras
de ArmaScanner y la caluga Obras (obras_registro_api.py). Salió de programacion.py el 4-dic para que la caluga Obras
no tuviera que importar un módulo de rutas.
"""
from typing import Optional

from .db import audit


class ObraNoAdoptable(Exception):
    """La obra no se puede traer; `codigo` es el estado HTTP con que la ruta lo contesta."""

    def __init__(self, codigo: int, mensaje: str):
        super().__init__(mensaje)
        self.codigo = codigo


def adoptar(cur, job: str, email: str, en_cubicacion: bool = False, nombre: Optional[str] = None) -> str:
    """Trae una obra del espejo de aSa a ArmaHub, o devuelve la que ya existe.

    Idempotente: adoptar dos veces el mismo job devuelve la misma obra. El id de la obra ES
    el job de aSa, así el enlace se ve mirando la tabla. Si el job ya está enlazado a una
    obra legacy (`PROY-…`), se devuelve ésa: no se duplica."""
    job = (job or "").strip()
    if not job:
        raise ObraNoAdoptable(400, "Falta el identificador de la obra en aSa.")
    cur.execute("SELECT nombre, excluida FROM asa_obras WHERE asa_job_id = %s", (job,))
    fila = cur.fetchone()
    if not fila:
        raise ObraNoAdoptable(404, "Esa obra no está en el espejo de aSa.")
    if fila[1]:
        raise ObraNoAdoptable(400, "Esa obra está marcada como no válida en aSa (prueba, cotizaciones…). No se trae.")
    cur.execute("SELECT id_proyecto FROM proyectos WHERE asa_job_id = %s OR id_proyecto = %s ORDER BY 1",
                (job, job))
    ya = [r[0] for r in cur.fetchall()]
    if ya:
        if en_cubicacion:
            cur.execute("UPDATE proyectos SET en_cubicacion = TRUE WHERE id_proyecto = %s", (ya[0],))
        return ya[0]
    nombre = (nombre or fila[0] or job).strip()[:250]
    cur.execute(
        """INSERT INTO proyectos (id_proyecto, nombre_proyecto, nombre_armahub, asa_job_id,
                                  origen, en_cubicacion, usuario_creador)
           VALUES (%s, %s, %s, %s, 'asa', %s, %s)""",
        (job[:60], nombre, nombre, job, en_cubicacion, email))
    audit(email, "asa_adoptar", f"{job} -> creada «{nombre}»"
                                 + (" (cubicación)" if en_cubicacion else ""))
    return job[:60]
