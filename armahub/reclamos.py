"""
reclamos.py
-----------
CRUD endpoints para sistema de reclamos y errores.
Incluye seguimientos (timeline), cambio de estado, y KPIs.
Categorías Ishikawa provisorias — se ajustarán con input del usuario.
"""

import json
from datetime import datetime, timezone
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Form
from fastapi.responses import Response, RedirectResponse
from pydantic import BaseModel
from psycopg.rows import dict_row
from psycopg.errors import UniqueViolation

from .notifications import crear_notificacion

from .auth import get_current_user, require_admin_or_admin_calidad
from .db import get_conn, audit
from . import cache as _cache
from . import storage
from .reclamos_queries import (
    q_total, q_abiertos, q_por_estado, q_por_tipo,
    q_por_anio_mes, q_resueltos_no_resueltos, q_por_categoria, q_por_proyecto,
    build_role_filter,
)

router = APIRouter()

MAX_IMAGE_SIZE = 10 * 1024 * 1024  # 10 MB
ALLOWED_IMAGE_TYPES = ("image/jpeg", "image/png", "image/gif", "image/webp", "image/bmp")

def _invalidate_reclamos_cache():
    _cache.invalidate("reclamos:", "landing:")


def _mismo_responsable(cur, nombre=None, email=None):
    """El par (correo, nombre) de la persona responsable, venga por donde venga.

    POR QUÉ HACE FALTA. El responsable de un reclamo vive en DOS columnas:
    `cubicador_asignado` (el correo, con el que se filtra y se decide quién puede editar)
    y `responsable` (el nombre, que es lo que se ve). Nada obligaba a que dijeran lo
    mismo, y bastaba un PATCH que tocara una sola para que se separaran: el reclamo
    2026-046 mostraba «Gerardo Mendoza» y se filtraba como de Jose Rodriguez, porque el
    correo se había escrito aparte y la reasignación posterior sólo cambió el nombre.

    Lo correcto a futuro es que el nombre se derive del correo al leer y la columna
    sobre; mientras tanto, acá se cierra el agujero: tocar una obliga a resolver la otra.
    """
    if email:
        cur.execute("""SELECT email, NULLIF(TRIM(CONCAT_WS(' ', nombre, apellido)), '')
                         FROM users WHERE LOWER(email) = LOWER(%s)""", (email.strip(),))
        f = cur.fetchone()
        if f:
            return f[0], (f[1] or nombre or f[0])
        return email.strip(), (nombre or email.strip())
    if nombre:
        # Por nombre completo, que es lo que guarda `responsable`. Si hay dos personas que
        # se llaman igual no se adivina: se deja el nombre y el correo sin tocar, que es
        # mejor que apuntar al que no es.
        cur.execute("""SELECT email FROM users
                        WHERE LOWER(TRIM(CONCAT_WS(' ', nombre, apellido))) = LOWER(%s)
                          AND COALESCE(activo, TRUE)""", (nombre.strip(),))
        f = cur.fetchall()
        if len(f) == 1:
            return f[0][0], nombre.strip()
    return None, (nombre or None)


def _area_id_de_usuario(cur, email):
    """Infiere el area_id de un usuario por su email, vía area_usuarios.
    Si el usuario pertenece a varias áreas, prioriza donde es jefe_servicio;
    en empate, la primera por id. Devuelve None si no tiene área o no hay email."""
    if not email:
        return None
    cur.execute("""
        SELECT au.area_id
        FROM area_usuarios au
        JOIN users u ON u.id = au.user_id
        WHERE u.email = %s
        ORDER BY (au.rol_area = 'jefe_servicio') DESC, au.area_id
        LIMIT 1
    """, (email,))
    row = cur.fetchone()
    return row[0] if row else None


def _area_tiene_revision(cur, area_id, tipo_origen="externo"):
    """True si el área usa etapa de revisión para este tipo de reclamo."""
    if not area_id:
        return False
    col = "tiene_revision_interno" if tipo_origen == "interno" else "tiene_revision"
    cur.execute(f"SELECT {col} FROM areas WHERE id = %s", (area_id,))
    row = cur.fetchone()
    return bool(row[0]) if row else False


def _jefe_servicio_de_area(cur, area_id):
    """Email del Jefe de Servicio de un área: usuario con role='jefe_servicio'
    que pertenece al área. Si hay varios, el primero por id. None si no hay."""
    if not area_id:
        return None
    cur.execute("""
        SELECT u.email
        FROM area_usuarios au
        JOIN users u ON u.id = au.user_id
        WHERE au.area_id = %s AND u.role = 'jefe_servicio'
        ORDER BY au.id
        LIMIT 1
    """, (area_id,))
    row = cur.fetchone()
    return row[0] if row else None


def _responsable_area(cur, area_id):
    """Responsable de un área para reclamos INTERNOS (5L.14): el Jefe de Servicio
    del área; si el área NO tiene uno asignado, cae a la Jefa de Calidad
    (admin_calidad). Evita reclamos internos sin responsable (ej. área Calidad,
    cuya jefa es admin_calidad y no jefe_servicio). None solo si tampoco hay
    admin_calidad."""
    jefe = _jefe_servicio_de_area(cur, area_id)
    if jefe:
        return jefe
    cur.execute("SELECT email FROM users WHERE role = 'admin_calidad' AND activo = TRUE ORDER BY id LIMIT 1")
    row = cur.fetchone()
    return row[0] if row else None


def _rol_puede_crear(cur, accion, rol):
    """Configurable: ¿el rol puede levantar reclamos de este tipo ('externo'|'interno')?
    Si no hay fila de config, se cae a un default seguro (admin/admin_calidad/usc para
    externo). El admin SIEMPRE puede (no se puede dejar al sistema sin quién cree)."""
    if rol in ("admin", "admin_calidad"):
        return True
    cur.execute(
        "SELECT activo FROM reclamo_crear_config WHERE accion = %s AND rol = %s",
        (accion, rol),
    )
    row = cur.fetchone()
    if row is not None:
        return bool(row[0])
    # Sin config explícita: default conservador para externos.
    return accion == "externo" and rol == "usc"

# ========================= PERMISSION HELPERS =========================

REGISTRO_FIELDS = {
    "titulo", "descripcion", "prioridad", "tipo_reclamo", "responsable",
    "detectado_por", "fecha_deteccion", "observaciones", "id_calidad",
    "id_proyecto", "cubicador_asignado", "asignado_a",
}
ANALISIS_FIELDS = {
    "categoria_ishikawa", "sub_causa", "cod_causa", "explicacion_causa",
    "respuesta_texto", "area_aplica", "fecha_analisis", "kilos_mal_fabricados",
    "tiempo_respuesta", "tiempo_respuesta_unidad",
    "tiempo_respuesta_actualizado_por", "tiempo_respuesta_fecha_actualizacion",
}


def _es_propietario_usc(rec: dict, email: str) -> bool:
    """USC owns reclamo if creado_por or asignado_a."""
    return rec.get("creado_por") == email or rec.get("asignado_a") == email


def _es_propietario_cubicador(rec: dict, email: str) -> bool:
    """Cubicador/externo owns reclamo if cubicador_asignado or respuesta_por."""
    return rec.get("cubicador_asignado") == email or rec.get("respuesta_por") == email


def _puede_ver_reclamo(rec: dict, user: dict, cur=None) -> bool:
    """
    True si el usuario puede ver este reclamo.
    admin/admin_calidad → todo. usc/externo → solo propios.
    jefe_servicio/miembro → los suyos (es el responsable) y los del área a la que
    pertenecen (requiere cur). Los suyos, porque la lista de Presentaciones se los
    muestra por ser el responsable: sin esto el cubicador elegía un reclamo de la lista y
    la ficha le contestaba «No tiene permiso» cuando el reclamo era de otra área o no
    tenía (16-nov).
    cliente → sin acceso.
    """
    role = user.get("role", "")
    email = user.get("email", "")
    if role in ("admin", "admin_calidad"):
        return True
    if role == "usc":
        return _es_propietario_usc(rec, email)
    if role == "externo":
        return _es_propietario_cubicador(rec, email)
    if role in ("jefe_servicio", "miembro"):
        if _es_propietario_cubicador(rec, email):
            return True
        reclamo_area = rec.get("area_id")
        if not reclamo_area or cur is None:
            return False
        cur.execute("""
            SELECT 1 FROM area_usuarios au
            JOIN users u ON u.id = au.user_id
            WHERE u.email = %s AND au.area_id = %s
            LIMIT 1
        """, (email, reclamo_area))
        return cur.fetchone() is not None
    return False


def _estado_bloquea_edicion_analisis(estado: str) -> bool:
    return estado in ("en_revision", "validacion", "cerrado", "rechazado")

# ========================= CONSTANTS =========================

ESTADOS_RECLAMO = ("abierto", "en_analisis", "en_revision", "validacion", "cerrado", "rechazado")


def _hoy_chile() -> str:
    """La fecha de hoy en Chile, YYYY-MM-DD. El servidor corre en UTC y de noche ya es
    mañana allá: la fecha de fin de análisis tiene que ser la del analista."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Santiago")).date().isoformat()
    except Exception:
        return datetime.now(timezone.utc).date().isoformat()


def fecha_fin_analisis_automatica(estado_anterior: str, estado_nuevo: Optional[str]) -> Optional[str]:
    """QUÉ HACER con `fecha_fin_analisis` en un cambio de estado. Devuelve:
      "poner"  → el analista ENVÍA (de abierto/en_analisis a revisión o validación): se
                 cierra con la fecha de hoy;
      "borrar" → el reclamo VUELVE al analista (a en_analisis): se abre de nuevo;
      None     → no se toca.
    El usuario lo pidió así (30-sep): es un dato menos que llenar a mano, y la fecha real
    de término es la del envío, no la que alguien se acuerde de escribir."""
    if not estado_nuevo or estado_nuevo == estado_anterior:
        return None
    if estado_anterior in ("abierto", "en_analisis") and estado_nuevo in ("en_revision", "validacion"):
        return "poner"
    if estado_nuevo == "en_analisis":
        return "borrar"
    return None
TIPOS_RECLAMO = ("error", "faltante", "atraso", "actualizacion_portal",
                 "documentacion", "stock", "programacion", "diferencia_kg")
VALIDACION_RESULTADOS = ("aprobado", "rechazado", "corregido")
PRIORIDADES = ("baja", "media", "alta", "critica")
APLICA_VALUES = ("si", "no", "pendiente")
TIPOS_ACCION = ("inmediata", "correctiva", "preventiva")
CATEGORIAS_ISHIKAWA = (
    "mano_de_obra",
    "metodo",
    "material",
    "maquina",
    "medicion",
    "medio_ambiente",
)

ISHIKAWA_LABELS = {
    "mano_de_obra": "Personas (Mano de obra)",
    "metodo": "Método",
    "material": "Material",
    "maquina": "Máquina",
    "medicion": "Medida",
    "medio_ambiente": "Medio Ambiente (entorno)",
}

ISHIKAWA_SUBCAUSAS = {
    "medio_ambiente": [
        {"cod": "MA01", "texto": "Interrupciones constantes durante la jornada"},
        {"cod": "MA02", "texto": "Ruido ambiental o distracciones"},
        {"cod": "MA03", "texto": "Puesto de trabajo incómodo o con mala ergonomía"},
        {"cod": "MA04", "texto": "Falta de iluminación adecuada"},
        {"cod": "MA05", "texto": "Actividades no planificadas que interrumpen la cubicación"},
    ],
    "material": [
        {"cod": "MT01", "texto": "Falta de programa de obra (debe solicitar por escrito)"},
        {"cod": "MT02", "texto": "Falta de ciclos constructivos o modificación"},
        {"cod": "MT03", "texto": "Planos complejos o indefinidos"},
        {"cod": "MT04", "texto": "Plano de planta no muestra todos los elementos (como muros dilotados)"},
        {"cod": "MT05", "texto": "Medidas contradictorias entre planta y elevación"},
        {"cod": "MT06", "texto": "Formato de digitaciones poco legible"},
    ],
    "maquina": [
        {"cod": "MQ01", "texto": "Internet lento o inestable"},
        {"cod": "MQ02", "texto": "aSa Studio inestable genera recubicaciones"},
        {"cod": "MQ03", "texto": "Error de parámetros en planilla de importación - Cubicad"},
        {"cod": "MQ04", "texto": "Error al captar datos desde aSa Studio"},
    ],
    "medicion": [
        {"cod": "ME01", "texto": "Error en la medición o lectura de cotas referencia incorrecta en el plano"},
        {"cod": "ME02", "texto": "Diferencia entre cotas indicadas y cotas reales del in situ"},
        {"cod": "ME03", "texto": "Inconsistencia entre planta y elevación no detectada al cubicar"},
        {"cod": "ME04", "texto": "Inconsistencia no detectada entre Especificaciones técnicas y NCH 211"},
        {"cod": "ME05", "texto": "Plano en formato no medible (PDF entrega medida equivocada)"},
    ],
    "metodo": [
        {"cod": "MD01", "texto": "No se indica en procedimiento estandarizado"},
        {"cod": "MD02", "texto": "Criterios de cubicación no estandarizados entre proyectos"},
        {"cod": "MD03", "texto": "Falta información en protocolo (mejorar formulario)"},
    ],
    "mano_de_obra": [
        {"cod": "MO01", "texto": "No sigue procedimiento establecido"},
        {"cod": "MO02", "texto": "No revisa información ingresada post ticket de ingreso aSa"},
        {"cod": "MO03", "texto": "No considera correo o acuerdos con cliente"},
        {"cod": "MO04", "texto": "No aplica protocolo correctamente"},
        {"cod": "MO05", "texto": "Falta registro formal de información acordada"},
        {"cod": "MO06", "texto": "Error al digitar o transcribir datos"},
        {"cod": "MO07", "texto": "No consulta antecedentes incompletos mediante Bshark o RDI"},
        {"cod": "MO08", "texto": "Error de interpretación o criterio técnico"},
        {"cod": "MO09", "texto": "Sobrecarga laboral o plazos ajustados que reducen tiempo de revisión"},
    ],
}

ESTADO_LABELS = {
    "abierto": "Abierto",
    "en_analisis": "En análisis",
    "en_revision": "En revisión",
    "validacion": "En validación",
    "cerrado": "Cerrado",
    "rechazado": "Rechazado",
}

PRIORIDAD_LABELS = {
    "baja": "Baja",
    "media": "Media",
    "alta": "Alta",
    "critica": "Crítica",
}

APLICA_LABELS = {
    "si": "Sí aplica",
    "no": "No aplica",
    "pendiente": "Pendiente",
}

TIPO_ACCION_LABELS = {
    "inmediata": "Inmediata",
    "correctiva": "Correctiva",
    "preventiva": "Preventiva",
}


def _as_text(value):
    return str(value) if value is not None else None


# ========================= MODELS =========================

class ReclamoCreate(BaseModel):
    id_proyecto: Optional[str] = None
    # LA OBRA SE ELIGE DEL ESPEJO DE aSa (13-oct): puede venir el job en vez del id. Si la
    # obra todavía no está en ArmaHub, se adopta sola al guardar.
    asa_job_id: Optional[str] = None
    titulo: str
    descripcion: Optional[str] = None
    prioridad: Optional[str] = "alta"
    tipo_reclamo: Optional[str] = "error"
    categoria_ishikawa: Optional[str] = None
    sub_causa: Optional[str] = None
    cod_causa: Optional[str] = None
    responsable: Optional[str] = None
    detectado_por: Optional[str] = None
    fecha_deteccion: Optional[str] = None
    id_calidad: Optional[str] = None
    anio_calidad: Optional[int] = None
    numero_calidad: Optional[int] = None
    asignado_a: Optional[str] = None
    cubicador_asignado: Optional[str] = None
    tipo_origen: Optional[str] = "externo"   # 'externo' | 'interno'
    area_id: Optional[int] = None            # interno: área destino (responsable)


class ReclamoUpdate(BaseModel):
    id_proyecto: Optional[str] = None
    asa_job_id: Optional[str] = None     # igual que al crear: el job del espejo
    titulo: Optional[str] = None
    descripcion: Optional[str] = None
    estado: Optional[str] = None
    prioridad: Optional[str] = None
    tipo_reclamo: Optional[str] = None
    categoria_ishikawa: Optional[str] = None
    sub_causa: Optional[str] = None
    cod_causa: Optional[str] = None
    responsable: Optional[str] = None
    aplica: Optional[str] = None
    detectado_por: Optional[str] = None
    fecha_deteccion: Optional[str] = None
    fecha_analisis: Optional[str] = None
    fecha_fin_analisis: Optional[str] = None
    analista: Optional[str] = None
    area_aplica: Optional[str] = None
    explicacion_causa: Optional[str] = None
    accion_correctiva: Optional[str] = None
    accion_preventiva: Optional[str] = None
    resolucion: Optional[str] = None
    observaciones: Optional[str] = None
    id_calidad: Optional[str] = None
    anio_calidad: Optional[int] = None
    numero_calidad: Optional[int] = None
    respuesta_texto: Optional[str] = None
    validacion_resultado: Optional[str] = None
    validacion_observaciones: Optional[str] = None
    revision_observaciones: Optional[str] = None  # motivo al devolver desde revisión (solo para timeline)
    kilos_mal_fabricados: Optional[float] = None
    tiempo_respuesta: Optional[int] = None
    tiempo_respuesta_unidad: Optional[str] = None
    tiempo_respuesta_actualizado_por: Optional[str] = None
    tiempo_respuesta_fecha_actualizacion: Optional[str] = None
    asignado_a: Optional[str] = None
    cubicador_asignado: Optional[str] = None
    area_id: Optional[int] = None           # interno: reasignar área destino (recalcula jefe de servicio)
    metodo_rca: Optional[str] = None        # 'ishikawa' | '5_por_que'
    cinco_por_que: Optional[list] = None    # [{n:1, texto:"..."}, ...]


class SeguimientoCreate(BaseModel):
    comentario: str
    estado_nuevo: Optional[str] = None


class AccionCreate(BaseModel):
    tipo: str
    descripcion: str
    responsable: Optional[str] = None          # display (nombre visible)
    responsable_email: Optional[str] = None    # identificador estable (5L.13-A)
    fecha_prevista: Optional[str] = None


class AccionUpdate(BaseModel):
    tipo: Optional[str] = None
    descripcion: Optional[str] = None
    responsable: Optional[str] = None
    responsable_email: Optional[str] = None
    fecha_prevista: Optional[str] = None
    estado: Optional[str] = None
    fecha_completada: Optional[str] = None


# ========================= RECLAMOS CRUD =========================

def _alcance_de_la_lista(historico, solo_mios, role, email, id_proyecto, tipo_origen):
    """El WHERE que NO es filtro de pantalla: lo histórico, el alcance del rol, la obra del
    contexto y la lista (clientes/internos). Devuelve (where, params)."""
    where = "WHERE 1=1" if historico else "WHERE NOT r.historico"
    params = []
    if solo_mios:
        if role == "usc":
            where += " AND (r.creado_por = %s OR r.asignado_a = %s)"
            params.extend([email, email])
        elif role in ("externo", "miembro", "jefe_servicio"):
            where += " AND (r.cubicador_asignado = %s OR r.respuesta_por = %s)"
            params.extend([email, email])
        else:
            # Safety: unknown role with solo_mios should still filter
            where += " AND (r.creado_por = %s OR r.cubicador_asignado = %s)"
            params.extend([email, email])
    if id_proyecto:
        where += " AND r.id_proyecto = %s"
        params.append(id_proyecto)
    # Separa las dos listas: Reclamos Clientes (externo) vs Internos.
    # Si no se especifica, no filtra (compatibilidad: trae todo).
    if tipo_origen in ("externo", "interno"):
        where += " AND COALESCE(r.tipo_origen, 'externo') = %s"
        params.append(tipo_origen)
    return where, params


def _filtros_de_pantalla(where, params, estado, abierto_cerrado, igualdades, busqueda):
    """Agrega al WHERE los filtros que el usuario marca en pantalla. `igualdades` son
    (valor, "columna = %s") en el orden en que se aplican. Devuelve el WHERE nuevo;
    los parámetros se agregan a `params`."""
    if estado:
        where += " AND r.estado = %s"
        params.append(estado)
    # Filtro macro Abiertos/Cerrados: "abiertos" = todo lo que no está
    # cerrado ni rechazado; "cerrados" = cerrado o rechazado.
    if abierto_cerrado == "abiertos":
        where += " AND r.estado NOT IN ('cerrado','rechazado')"
    elif abierto_cerrado == "cerrados":
        where += " AND r.estado IN ('cerrado','rechazado')"
    for valor, condicion in igualdades:
        if valor:
            where += " AND " + condicion
            params.append(valor)
    if busqueda:
        where += " AND (r.titulo ILIKE %s OR r.descripcion ILIKE %s OR r.correlativo ILIKE %s OR r.id_calidad ILIKE %s OR CAST(r.numero_calidad AS TEXT) ILIKE %s)"
        like = f"%{busqueda}%"
        params.extend([like, like, like, like, like])
    return where


def _fila_de_la_lista(r) -> dict:
    return {
        "id": r.get("id"), "id_proyecto": r.get("id_proyecto"), "asa_job_id": r.get("asa_job_id"),
        "titulo": r.get("titulo"), "descripcion": r.get("descripcion"),
        "estado": r.get("estado"), "prioridad": r.get("prioridad"), "categoria_ishikawa": r.get("categoria_ishikawa"),
        "responsable": r.get("responsable"), "creado_por": r.get("creado_por"), "fecha_creacion": _as_text(r.get("fecha_creacion")),
        "fecha_actualizacion": _as_text(r.get("fecha_actualizacion")), "fecha_cierre": _as_text(r.get("fecha_cierre")),
        "nombre_proyecto": r.get("nombre_proyecto"), "total_seguimientos": int(r.get("seg_count") or 0),
        "aplica": r.get("aplica"), "sub_causa": r.get("sub_causa"), "cod_causa": r.get("cod_causa"),
        "detectado_por": r.get("detectado_por"),
        "fecha_deteccion": _as_text(r.get("fecha_deteccion")),
        "correlativo": r.get("correlativo"), "id_calidad": r.get("id_calidad"),
        "tipo_reclamo": r.get("tipo_reclamo"), "asignado_a": r.get("asignado_a"),
        "cubicador_asignado": r.get("cubicador_asignado"), "respuesta_por": r.get("respuesta_por"),
        "anio_calidad": r.get("anio_calidad"), "numero_calidad": r.get("numero_calidad"),
        "tipo_origen": r.get("tipo_origen") or "externo",
        "area_id": r.get("area_id"), "area_nombre": r.get("area_nombre"),
    }


@router.get("/reclamos")
def listar_reclamos(
    id_proyecto: Optional[str] = None,
    estado: Optional[str] = None,
    prioridad: Optional[str] = None,
    categoria: Optional[str] = None,
    aplica: Optional[str] = None,
    tipo_reclamo: Optional[str] = None,
    detectado_por: Optional[str] = None,
    responsable: Optional[str] = None,
    busqueda: Optional[str] = None,
    abierto_cerrado: Optional[str] = None,  # 'abiertos' | 'cerrados' (filtro macro)
    tipo_origen: Optional[str] = None,      # 'externo' | 'interno' (separa las dos listas)
    solo_mios: bool = False,
    historico: bool = False,                # ver los reclamos viejos cargados de planillas
    user=Depends(get_current_user),
):
    """Lista reclamos con filtros opcionales. solo_mios filtra por rol.

    LO HISTÓRICO NO ENTRA SALVO QUE SE PIDA. Los 511 reclamos de 2022-2025 cargados de
    las planillas son registros cerrados de años pasados: en la lista de trabajo no se
    hace nada con ellos, y mezclados sepultan los del año en curso —serían 622 filas
    donde hay 111 que importan—. Se ven con `historico=true`, y su estadística vive en
    el tablero «Por año».
    """
    email = user.get("email", "")
    role = user.get("role", "usc")
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            where, params = _alcance_de_la_lista(historico, solo_mios, role, email, id_proyecto, tipo_origen)
            # BASE DEL CONTEO: hasta aqui el WHERE tiene solo lo que NO es filtro de
            # pantalla -- el alcance del rol, la obra del contexto y la lista
            # (clientes/internos). Se guarda para poder contar el universo contra el
            # que el usuario esta filtrando, y que la lista pueda decir "13 de 109"
            # en vez de un 13 suelto (pedido del usuario 22-sep).
            where_base, params_base = where, list(params)
            where = _filtros_de_pantalla(
                where, params, estado, abierto_cerrado,
                ((prioridad, "r.prioridad = %s"), (categoria, "r.categoria_ishikawa = %s"),
                 (aplica, "r.aplica = %s"), (tipo_reclamo, "r.tipo_reclamo = %s"),
                 (detectado_por, "r.detectado_por = %s"), (responsable, "r.cubicador_asignado = %s")),
                busqueda)

            cur.execute(f"""
                SELECT r.id, r.id_proyecto, r.titulo, r.descripcion, r.estado,
                       r.prioridad, r.categoria_ishikawa, r.responsable,
                       r.creado_por, r.fecha_creacion, r.fecha_actualizacion, r.fecha_cierre,
                       COALESCE(ao.nombre, p.nombre_proyecto, r.id_proyecto, 'Obra eliminada') AS nombre_proyecto,
                       COALESCE(p.asa_job_id, r.asa_job_id) AS asa_job_id,
                       COALESCE(seg.seg_count, 0) AS seg_count,
                       r.aplica, r.sub_causa, r.cod_causa,
                       r.detectado_por, r.fecha_deteccion,
                       r.correlativo, r.id_calidad, r.tipo_reclamo, r.asignado_a,
                       r.cubicador_asignado, r.respuesta_por,
                       r.anio_calidad, r.numero_calidad,
                       r.tipo_origen, r.area_id, ar.nombre AS area_nombre
                FROM reclamos r
                LEFT JOIN proyectos p ON r.id_proyecto = p.id_proyecto
                LEFT JOIN asa_obras ao ON ao.asa_job_id = p.asa_job_id
                LEFT JOIN areas ar ON ar.id = r.area_id
                LEFT JOIN (
                    SELECT reclamo_id, COUNT(*) AS seg_count
                    FROM reclamo_seguimientos
                    GROUP BY reclamo_id
                ) seg ON seg.reclamo_id = r.id
                {where}
                ORDER BY
                    -- El reclamo más nuevo siempre arriba, sin importar el estado.
                    -- Se ordena por correlativo de calidad (año/número) descendente
                    -- y, como desempate/fallback, por id de creación descendente.
                    r.anio_calidad DESC NULLS LAST,
                    r.numero_calidad DESC NULLS LAST,
                    r.id DESC
            """, params)
            rows = cur.fetchall()
            # OJO: este cursor devuelve filas como DICT (por eso abajo se lee r.get()),
            # asi que fetchone()[0] revienta con KeyError: 0 -- fue el 500 que vio el
            # usuario. Se nombra la columna y se lee de las dos formas, igual que
            # cargar_figuras y get_figura en catalogo.py.
            cur.execute("SELECT COUNT(*) AS n FROM reclamos r " + where_base, params_base)
            _fila = cur.fetchone()
            total_base = (_fila.get("n") if isinstance(_fila, dict) else _fila[0]) if _fila else 0

    return {
        # `total_base` = cuantos hay ANTES de los filtros de pantalla (mismo rol, misma
        # obra, misma lista). `len(data)` es lo que quedo despues.
        "total_base": int(total_base or 0),
        "data": [_fila_de_la_lista(r) for r in rows]
    }


@router.get("/reclamos/puedo-crear")
def puedo_crear_reclamo(tipo: str = "externo", user=Depends(get_current_user)):
    """¿El usuario actual puede levantar reclamos de este tipo? Para el frontend
    (mostrar/ocultar el formulario de creación). Refleja la config configurable."""
    role = user.get("role", "usc")
    accion = tipo if tipo in ("externo", "interno") else "externo"
    with get_conn() as conn:
        with conn.cursor() as cur:
            puede = _rol_puede_crear(cur, accion, role)
    return {"puede": bool(puede)}


def _exigir_datos_validos_de_creacion(body):
    revisiones = (
        (body.prioridad, PRIORIDADES, f"Prioridad inválida. Válidas: {PRIORIDADES}"),
        (body.tipo_reclamo, TIPOS_RECLAMO, f"Tipo inválido. Válidos: {TIPOS_RECLAMO}"),
        (body.categoria_ishikawa, CATEGORIAS_ISHIKAWA, f"Categoría inválida. Válidas: {CATEGORIAS_ISHIKAWA}"),
    )
    for valor, validos, mensaje in revisiones:
        if valor and valor not in validos:
            raise HTTPException(status_code=400, detail=mensaje)


def _asignado_al_crear(body, role, email):
    """Lógica de asignación automática: USC se auto-asigna; el resto queda vacío
    para asignar después (admin) o no debería crear (validado en el frontend)."""
    if body.asignado_a:
        return body.asignado_a
    return email if role == "usc" else None


def _resolver_obra_al_crear(cur, body, email):
    if body.asa_job_id and not body.id_proyecto:
        # La obra viene del espejo de aSa. Si no está en ArmaHub, se adopta acá
        # mismo: nadie tiene que «crear la obra» antes de reclamar sobre ella.
        from .programacion import adoptar_obra
        body.id_proyecto = adoptar_obra(cur, body.asa_job_id, email)
    if body.id_proyecto:
        cur.execute("SELECT id_proyecto FROM proyectos WHERE id_proyecto = %s", (body.id_proyecto,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Proyecto no encontrado")


def _area_y_responsable_al_crear(cur, body, tipo_origen, asignado_a):
    """Área y responsable según el tipo:
     - EXTERNO: el área se INFIERE del responsable (cubicador/asignado).
       Nunca se elige aparte (evita la incoherencia "cubicador de un área
       con área distinta").
     - INTERNO: se elige el ÁREA DESTINO (body.area_id) y el responsable es
       su Jefe de Servicio (no se elige usuario).
    Devuelve (area_id, cubicador_asignado, responsable)."""
    if tipo_origen != "interno":
        area_id = _area_id_de_usuario(cur, body.cubicador_asignado) \
            or _area_id_de_usuario(cur, asignado_a)
        return area_id, body.cubicador_asignado, body.responsable
    area_id = body.area_id
    if not area_id:
        raise HTTPException(status_code=400, detail="Debe indicar el área responsable del reclamo interno")
    # Responsable = Jefe de Servicio del área; si no hay, cae a Jefa de
    # Calidad (5L.14). Evita reclamos internos sin responsable.
    jefe = _responsable_area(cur, area_id)
    return area_id, jefe, jefe


def _insertar_reclamo_numerado(conn, cur, body, email, now, asignado_a, cub_asignado, responsable_label, area_id, tipo_origen):
    """Correlativo auto REC-001, REC-002… M1.8: índice único (migración 102)
    + reintento con savepoint — dos creaciones simultáneas no duplican.
    Devuelve (reclamo_id, correlativo)."""
    for _intento in range(3):
        try:
            with conn.transaction():
                cur.execute("SELECT MAX(CAST(REPLACE(correlativo, 'REC-', '') AS INTEGER)) FROM reclamos WHERE correlativo IS NOT NULL AND correlativo LIKE 'REC-%%'")
                max_seq = cur.fetchone()[0]
                correlativo = f"REC-{(max_seq or 0) + 1:03d}"
                cur.execute("""
                    INSERT INTO reclamos (id_proyecto, titulo, descripcion, prioridad, tipo_reclamo,
                        categoria_ishikawa, sub_causa, cod_causa, responsable,
                        detectado_por, fecha_deteccion, analista,
                        creado_por, fecha_creacion, correlativo, id_calidad, asignado_a,
                        cubicador_asignado, anio_calidad, numero_calidad, area_id, tipo_origen)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                """, (body.id_proyecto, body.titulo, body.descripcion,
                      body.prioridad or "alta", body.tipo_reclamo or "error",
                      body.categoria_ishikawa,
                      body.sub_causa, body.cod_causa, responsable_label,
                      body.detectado_por, body.fecha_deteccion, email,
                      email, now, correlativo, body.id_calidad, asignado_a,
                      cub_asignado, body.anio_calidad, body.numero_calidad, area_id, tipo_origen))
                reclamo_id = cur.fetchone()[0]
            return reclamo_id, correlativo
        except UniqueViolation:
            if _intento == 2:
                raise HTTPException(status_code=409, detail="Conflicto al numerar el reclamo. Reintenta.")


@router.post("/reclamos")
def crear_reclamo(body: ReclamoCreate, user=Depends(get_current_user)):
    """Crear un nuevo reclamo."""
    email = user.get("email", "unknown")
    role = user.get("role", "usc")
    now = datetime.now(timezone.utc).isoformat()

    # Tipo de reclamo: externo (cliente) o interno (área→área).
    tipo_origen = body.tipo_origen if body.tipo_origen in ("externo", "interno") else "externo"

    # Quién puede levantar reclamos es CONFIGURABLE por rol (tabla reclamo_crear_config),
    # separado por externo/interno. admin/admin_calidad siempre pueden.
    with get_conn() as _c0:
        with _c0.cursor() as _cur0:
            if not _rol_puede_crear(_cur0, tipo_origen, role):
                raise HTTPException(status_code=403, detail="No tiene permiso para crear reclamos")

    _exigir_datos_validos_de_creacion(body)
    asignado_a = _asignado_al_crear(body, role, email)

    with get_conn() as conn:
        with conn.cursor() as cur:
            _resolver_obra_al_crear(cur, body, email)
            area_id, cub_asignado, responsable_label = _area_y_responsable_al_crear(cur, body, tipo_origen, asignado_a)
            reclamo_id, correlativo = _insertar_reclamo_numerado(
                conn, cur, body, email, now, asignado_a, cub_asignado, responsable_label, area_id, tipo_origen)

            # Auto-create first seguimiento
            cur.execute("""
                INSERT INTO reclamo_seguimientos (reclamo_id, usuario, comentario, estado_nuevo, fecha)
                VALUES (%s, %s, %s, %s, %s)
            """, (reclamo_id, email, "Reclamo creado", "abierto", now))

    audit(email, "crear_reclamo", body.titulo, "reclamo", str(reclamo_id))
    _invalidate_reclamos_cache()

    # Notificaciones
    try:
        extras = []
        if body.cubicador_asignado:
            extras.append(body.cubicador_asignado)
        crear_notificacion(
            "reclamo_creado", reclamo_id,
            f"{correlativo}: {body.titulo or 'Sin título'} — creado por {email}",
            destinatarios_extra=extras
        )
    except Exception:
        pass  # No bloquear creación por error en notificaciones

    return {"ok": True, "id": reclamo_id, "correlativo": correlativo}


@router.get("/reclamos/siguiente-numero-calidad")
def siguiente_numero_calidad(anio: int, tipo_origen: str = "externo", user=Depends(get_current_user)):
    """Sugerir siguiente numero_calidad para un año y tipo dado (externo/interno son series separadas)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            # NOT historico: los 511 cargados de planillas tienen su propia numeracion
            # por ano. Sin esto, abrir un reclamo con fecha de 2025 seguiria la serie
            # vieja en vez de la de la plataforma.
            cur.execute(
                "SELECT MAX(numero_calidad) FROM reclamos "
                "WHERE anio_calidad = %s AND tipo_origen = %s AND NOT historico",
                (anio, tipo_origen)
            )
            max_num = cur.fetchone()[0]
    return {"anio": anio, "siguiente": (max_num or 0) + 1}


@router.get("/reclamos/kpi-causas")
def reclamos_kpi_causas(user=Depends(get_current_user)):
    """KPI de causas (sub-tab KPIs de Dashboards, 21-sep): reclamos de clientes CERRADOS
    con causa asignada, como árbol causa → sub-causa con conteos. Los sin causa no
    entran (no hay nada que tabular), pero se informa cuántos cerrados quedan fuera
    para que el universo del gráfico sea explícito. Solo admin/admin_calidad."""
    if user.get("role") not in ("admin", "admin_calidad"):
        raise HTTPException(status_code=403, detail="Solo administradores")
    with get_conn() as conn:
        with conn.cursor() as cur:
            # Los cerrados SIN causa no son todos iguales (medido 21-sep: 7 sin causa,
            # 5 "no aplica" y 2 "si aplica"): al que NO APLICA nunca le corresponde
            # causa, pero al que SI aplica y esta cerrado sin causa le FALTA. Se separan
            # para que el rotulo diga cuantos quedan realmente por clasificar.
            cur.execute("""
                SELECT COUNT(*),
                       COUNT(*) FILTER (WHERE categoria_ishikawa IS NOT NULL AND categoria_ishikawa <> ''),
                       COUNT(*) FILTER (WHERE (categoria_ishikawa IS NULL OR categoria_ishikawa = '')
                                          AND aplica = 'no'),
                       COUNT(*) FILTER (WHERE (categoria_ishikawa IS NULL OR categoria_ishikawa = '')
                                          AND COALESCE(aplica, '') <> 'no')
                FROM reclamos
                WHERE tipo_origen = 'externo' AND estado IN ('cerrado', 'rechazado')
                  -- Sin lo historico: este arbol es de los reclamos que se llevaron en
                  -- la plataforma. Los 511 viejos casi no tienen causa todavia y
                  -- mezclados harian ver un atraso que es de otra cosa; su catalogacion
                  -- se trabaja en su propia pestania.
                  AND NOT historico""")
            cerrados, con_causa, no_aplica, por_clasificar = cur.fetchone()
            cur.execute("""
                SELECT categoria_ishikawa, COALESCE(NULLIF(TRIM(sub_causa), ''), '(sin sub-causa)'), COUNT(*)
                FROM reclamos
                WHERE tipo_origen = 'externo' AND estado IN ('cerrado', 'rechazado')
                  AND categoria_ishikawa IS NOT NULL AND categoria_ishikawa <> ''
                  -- EL MISMO UNIVERSO QUE EL ROTULO (21-oct). Acá faltaba este filtro: la
                  -- lista sumaba los 46 históricos con causa y el denominador los
                  -- excluía, así que el Pareto decía 45% + 39% + 33%… sobre 49 reclamos
                  -- cuando eran 95 causas. El usuario: «los porcentajes no me suman».
                  AND NOT historico
                GROUP BY 1, 2
                ORDER BY 1, 3 DESC, 2""")
            arbol, idx = [], {}
            for cat, sub, n in cur.fetchall():
                if cat not in idx:
                    idx[cat] = {"causa": cat, "n": 0, "subcausas": []}
                    arbol.append(idx[cat])
                idx[cat]["n"] += int(n)
                idx[cat]["subcausas"].append({"sub": sub, "n": int(n)})
            arbol.sort(key=lambda c: -c["n"])
    return {"cerrados": int(cerrados or 0), "con_causa": int(con_causa or 0),
            "no_aplica": int(no_aplica or 0), "por_clasificar": int(por_clasificar or 0),
            "arbol": arbol}


@router.get("/reclamos/mi-resumen")
def reclamos_mi_resumen(tipo_origen: Optional[str] = None, user=Depends(get_current_user)):
    """Landing page stats filtered by role.
    USC: own reclamos (creado_por or asignado_a).
    Cubicador/Externo: reclamos assigned to them (cubicador_asignado) or responded (respuesta_por).
    Admin/Admin Calidad: all reclamos.

    `tipo_origen` ('externo' | 'interno') acota el resumen a esa serie. Sin el, cuenta
    TODO -- y eso era lo que veia el usuario en la pestaña de CLIENTES: un "Total
    reclamos 106" que sumaba los 19 internos a los 87 de clientes (21-sep). La pestaña
    de clientes pide 'externo'; la de internos, si algun dia pone resumen, 'interno'."""
    email = user.get("email", "")
    role = user.get("role", "usc")

    with get_conn() as conn:
        with conn.cursor() as cur:
            role_filter, role_params = build_role_filter(user, cur)
            # LO HISTÓRICO NO CUENTA ACÁ. Este resumen es el encabezado de la pestaña
            # donde se trabaja: al cargar los 511 de 2022-2025 decía «620 reclamos» y el
            # gráfico mensual mostraba cuatro años encima del que importa. Lo viejo tiene
            # su propio tablero, «Por año».
            role_filter += " AND NOT r.historico"
            if tipo_origen in ("externo", "interno"):
                role_filter += " AND r.tipo_origen = %s"
                role_params = list(role_params) + [tipo_origen]
            total = q_total(cur, role_filter, role_params)
            abiertos = q_abiertos(cur, role_filter, role_params)
            por_tipo = q_por_tipo(cur, role_filter, role_params)
            por_anio_mes = q_por_anio_mes(cur, fecha_col="fecha_deteccion", where=role_filter, params=role_params)
            resueltos_no_resueltos = q_resueltos_no_resueltos(cur, role_filter, role_params)

            # Pendientes: assigned to cubicador but not yet responded
            pendientes = 0
            if role in ("externo", "miembro", "jefe_servicio"):
                cur.execute("""
                    SELECT COUNT(*) FROM reclamos r
                    WHERE r.cubicador_asignado = %s
                      AND r.respuesta_texto IS NULL
                      AND r.estado NOT IN ('cerrado','rechazado')
                """, (email,))
                pendientes = int(cur.fetchone()[0])

            # Ishikawa breakdown (doughnut del landing del responsable)
            por_ishikawa = {}
            if role in ("externo", "miembro", "jefe_servicio", "admin", "admin_calidad"):
                por_ishikawa_list = q_por_categoria(cur, where=f" AND r.categoria_ishikawa IS NOT NULL{role_filter}", params=role_params)
                por_ishikawa = {item["categoria"]: item["count"] for item in por_ishikawa_list}

    return {
        "total": total,
        "abiertos": abiertos,
        "pendientes": pendientes,
        "por_tipo": por_tipo,
        "por_anio_mes": por_anio_mes,
        "por_ishikawa": por_ishikawa,
        "resueltos_no_resueltos": resueltos_no_resueltos,
    }


@router.get("/reclamos/admin-dashboards")
def reclamos_admin_dashboards(user=Depends(require_admin_or_admin_calidad)):
    """Detailed analytics for admin Dashboards tab.
    Returns per-USC and per-cubicador breakdowns."""

    cached = _cache.get("reclamos:admin-dash")
    if cached:
        return cached

    # ESTE TABLERO ES LA OPERACIÓN, NO LA HISTORIA. Al cargar los 511 reclamos de
    # 2022-2025 estos números se fueron de 111 a 622 y el gráfico por proyecto quedó
    # tapado por una sola barra: los años viejos no apuntan a un proyecto de ArmaHub.
    # Mezclados no responden ninguna de las dos preguntas. Acá se mira lo que se está
    # llevando hoy; los cinco años juntos viven en el tablero «Por año».
    SOLO_VIVOS = " AND NOT r.historico"
    with get_conn() as conn:
        with conn.cursor() as cur:
            total = q_total(cur, where=SOLO_VIVOS)
            abiertos = q_abiertos(cur, where=SOLO_VIVOS)
            por_tipo = q_por_tipo(cur, where=SOLO_VIVOS)
            resueltos_no_resueltos = q_resueltos_no_resueltos(cur, where=SOLO_VIVOS)
            por_anio_mes = q_por_anio_mes(cur, fecha_col="fecha_deteccion", where=SOLO_VIVOS)
            ishikawa_global = q_por_categoria(
                cur, where=" AND r.categoria_ishikawa IS NOT NULL" + SOLO_VIVOS)
            por_estado = q_por_estado(cur, where=SOLO_VIVOS)

            # --- USC breakdown ---
            cur.execute("""
                SELECT COALESCE(r.asignado_a, r.creado_por, 'Desconocido') AS usc_user,
                       COUNT(*) AS total,
                       COUNT(*) FILTER (WHERE r.tipo_reclamo = 'error') AS errores,
                       COUNT(*) FILTER (WHERE r.tipo_reclamo = 'faltante') AS faltantes,
                       COUNT(*) FILTER (WHERE r.tipo_reclamo = 'atraso') AS atrasos,
                       COUNT(*) FILTER (WHERE r.tipo_reclamo = 'actualizacion_portal') AS actualizaciones
                FROM reclamos r
                JOIN users u ON u.email = COALESCE(r.asignado_a, r.creado_por)
                WHERE u.role = 'usc'
                GROUP BY usc_user ORDER BY total DESC
            """)
            por_usc = [{"email": r[0], "total": int(r[1]), "errores": int(r[2]), "faltantes": int(r[3]), "atrasos": int(r[4]), "actualizaciones": int(r[5])} for r in cur.fetchall()]

            cur.execute("""
                SELECT COALESCE(r.asignado_a, r.creado_por) AS usc_user,
                       EXTRACT(YEAR FROM COALESCE(r.fecha_deteccion, r.fecha_creacion)::timestamp)::INTEGER AS anio,
                       EXTRACT(MONTH FROM COALESCE(r.fecha_deteccion, r.fecha_creacion)::timestamp)::INTEGER AS mes,
                       COUNT(*)
                FROM reclamos r
                JOIN users u ON u.email = COALESCE(r.asignado_a, r.creado_por)
                WHERE u.role = 'usc'
                GROUP BY usc_user, anio, mes ORDER BY usc_user, anio, mes
            """)
            usc_hist = [{"email": r[0], "anio": r[1], "mes": r[2], "count": int(r[3])} for r in cur.fetchall()]

            # --- Cubicador breakdown ---
            cur.execute("""
                SELECT COALESCE(
                    TRIM(COALESCE(u.nombre,'') || ' ' || COALESCE(u.apellido,'')),
                    r.cubicador_asignado,
                    'Sin asignar'
                ) AS cub, COUNT(*)
                FROM reclamos r
                LEFT JOIN users u ON u.email = r.cubicador_asignado
                WHERE NOT r.historico
                GROUP BY cub ORDER BY 2 DESC
            """)
            por_cubicador_asignado = [{"cubicador": r[0], "count": int(r[1])} for r in cur.fetchall()]

            cur.execute("""
                SELECT COALESCE(NULLIF(TRIM(COALESCE(u.nombre,'') || ' ' || COALESCE(u.apellido,'')), ''), r.respuesta_por) AS display,
                       COUNT(*) AS total,
                       COUNT(*) FILTER (WHERE r.tipo_reclamo = 'error') AS errores,
                       COUNT(*) FILTER (WHERE r.tipo_reclamo = 'faltante') AS faltantes,
                       COUNT(*) FILTER (WHERE r.tipo_reclamo = 'atraso') AS atrasos,
                       COUNT(*) FILTER (WHERE r.tipo_reclamo = 'actualizacion_portal') AS actualizaciones
                FROM reclamos r
                JOIN users u ON u.email = r.respuesta_por
                WHERE r.respuesta_por IS NOT NULL
                GROUP BY display ORDER BY total DESC
            """)
            por_cubicador = [{"email": r[0], "total": int(r[1]), "errores": int(r[2]), "faltantes": int(r[3]), "atrasos": int(r[4]), "actualizaciones": int(r[5])} for r in cur.fetchall()]

            cur.execute("""
                SELECT COALESCE(
                    NULLIF(TRIM(COALESCE(u.nombre,'') || ' ' || COALESCE(u.apellido,'')), ''),
                    r.cubicador_asignado,
                    'Sin asignar'
                ) AS cub,
                       COALESCE(SUM(r.kilos_mal_fabricados), 0) AS kilos
                FROM reclamos r
                LEFT JOIN users u ON u.email = r.cubicador_asignado
                WHERE r.kilos_mal_fabricados IS NOT NULL AND r.kilos_mal_fabricados > 0
                  AND NOT r.historico
                GROUP BY cub ORDER BY kilos DESC
            """)
            kilos_por_cubicador = [{"cubicador": r[0], "kilos": round(float(r[1]), 1)} for r in cur.fetchall()]

            cur.execute("""
                SELECT COALESCE(NULLIF(TRIM(COALESCE(u.nombre,'') || ' ' || COALESCE(u.apellido,'')), ''), r.respuesta_por) AS display,
                       COALESCE(r.categoria_ishikawa, 'sin_categoria'),
                       COUNT(*)
                FROM reclamos r
                JOIN users u ON u.email = r.respuesta_por
                WHERE r.respuesta_por IS NOT NULL
                GROUP BY display, 2 ORDER BY display, 3 DESC
            """)
            ishikawa_per_cub = [{"email": r[0], "categoria": r[1], "count": int(r[2])} for r in cur.fetchall()]

            # --- Por Proyecto ---
            por_proyecto = []
            proyecto_por_mes = []
            try:
                por_proyecto = q_por_proyecto(cur, solo_vivos=True)
            except Exception as e:
                print(f"[DASH] por_proyecto error: {e}")
                conn.rollback()

            try:
                cur.execute("""
                    -- Mismo COALESCE que q_por_proyecto: la obra de los reclamos
                    -- históricos viaja como texto, no como proyecto.
                    SELECT COALESCE(ao.nombre, p.nombre_proyecto, r.id_proyecto,
                                    NULLIF(TRIM(r.obra_texto), ''), 'Sin proyecto') AS proy,
                           TO_CHAR(COALESCE(r.fecha_deteccion, r.fecha_creacion, NOW()::TEXT)::timestamp, 'YYYY-MM') AS mes,
                           COUNT(*) AS total
                    FROM reclamos r
                    LEFT JOIN proyectos p ON p.id_proyecto = r.id_proyecto
                    LEFT JOIN asa_obras ao ON ao.asa_job_id = p.asa_job_id
                    WHERE COALESCE(r.fecha_deteccion, r.fecha_creacion, NOW()::TEXT)::timestamp >= NOW() - INTERVAL '12 months'
                      AND NOT r.historico
                    GROUP BY 1, 2 ORDER BY 1, 2
                """)
                proyecto_por_mes = [{"proyecto": str(r[0]), "mes": r[1], "count": int(r[2])} for r in cur.fetchall()]
            except Exception as e:
                print(f"[DASH] proyecto_por_mes error: {e}")
                conn.rollback()

    result = {
        "total": total,
        "abiertos": abiertos,
        "por_tipo": por_tipo,
        "resueltos_no_resueltos": resueltos_no_resueltos,
        "por_anio_mes": por_anio_mes,
        "por_usc": por_usc,
        "usc_hist": usc_hist,
        "ishikawa_global": ishikawa_global,
        "por_cubicador": por_cubicador,
        "por_cubicador_asignado": por_cubicador_asignado,
        "kilos_por_cubicador": kilos_por_cubicador,
        "ishikawa_per_cub": ishikawa_per_cub,
        "por_proyecto": por_proyecto,
        "proyecto_por_mes": proyecto_por_mes,
        "por_estado": por_estado,
    }
    _cache.put("reclamos:admin-dash", result, ttl=45)
    return result


# [ELIMINADOS] /reclamos/kpis y /reclamos/dashboard — endpoints huérfanos sin consumo frontend.


# El año que todavía se está llevando. Se marca aparte porque comparar un año a medias
# contra años completos hace ver una caída que no existe. Sale de `_hoy_chile`, que ya
# resuelve la zona horaria: a fin de año el servidor en UTC ya está en el siguiente.
def _anio_en_curso() -> int:
    return int(_hoy_chile()[:4])


# QUIEN ES INTERNO Y QUIEN EXTERNO. Lo dicto el usuario y la data lo confirma: de los 511
# reclamos historicos que traian el dato, el servicio del reclamo coincide con esto en el
# 100% de los casos. Hace falta declararlo porque los reclamos de este ano no traen la
# columna de servicio, y porque algunos externos ya no son usuarios de la plataforma.
CUBICADORES_INTERNOS = {
    "Gerardo Mendoza", "Daniel Venegas", "Jose Rodriguez", "José Rodriguez",
    "Emilio Ramirez", "Hans Mondaca", "Nicolas Lopez", "Nicolás Lopez",
}

@router.get("/reclamos/historico")
def reclamos_historico(user=Depends(require_admin_or_admin_calidad)):
    """LA FOTO DE VARIOS ANOS, para filtrarla en pantalla sin volver a preguntar.

    Entra TODO, lo cargado de las planillas viejas y lo que se lleva hoy en la
    plataforma: la gracia es comparar los anos entre si. El ano en curso viaja marcado,
    porque va a medias y puesto al lado de anos completos aparenta una caida.

    QUE VIAJA. No cuatro resumenes ya hechos, sino los HECHOS agrupados por todas sus
    dimensiones a la vez: ano, mes, cubicador, servicio, segmento, tipo, si aplica, como
    va su analisis y que causa tiene. De ahi el navegador arma los cuatro cuadros y los
    rearma al tocar un filtro, sin pedir nada.

    Y NO ES MUCHO: una fila por combinacion distinta, que como maximo son tantas como
    reclamos hay. Hoy son seiscientos y tantos. Mandar cuatro resumenes ya sumados era
    mas corto, pero entonces marcar un cubicador no podia cambiarlos.

    OJO CON LOS KILOS. No todos los reclamos tienen kilos mal fabricados, solo los que la
    planilla de su ano traia valorizados. Un ano con pocos kilos puede significar que hubo
    pocos o que no se valorizaron, asi que junto a la suma viaja CUANTOS la componen.
    """
    # El nombre del cubicador: en los reclamos de hoy viene el correo, en los historicos
    # puede venir el nombre de alguien que ya no es usuario. Las dos formas se resuelven
    # al mismo nombre para que una persona no salga partida en dos.
    NOMBRE_CUB = ("COALESCE(NULLIF(TRIM(COALESCE(u.nombre,'') || ' ' || COALESCE(u.apellido,'')), ''), "
                  "r.cubicador_asignado, 'Sin asignar')")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(f"""
                SELECT r.anio_calidad,
                       EXTRACT(MONTH FROM COALESCE(r.fecha_deteccion, r.fecha_creacion)::timestamp)::int,
                       {NOMBRE_CUB},
                       -- EL SERVICIO. Los historicos lo traen de su planilla; los de este
                       -- ano no, porque esa columna no existia. Cuando falta se deduce de
                       -- QUIEN cubico: ser interno o externo es de la persona, no del
                       -- reclamo. Comprobado contra los 511 historicos: coincide en
                       -- TODOS los que traian el dato. (Sin signos de porcentaje en los
                       -- comentarios del SQL: psycopg los lee como marcadores.)
                       COALESCE(r.servicio,
                                -- SOLO HAY DOS SERVICIOS: interno y externo, y dependen
                                -- de QUIEN cubico. Un reclamo sin cubicador no tiene un
                                -- tercer servicio: no tiene ninguno, y va en NULL. Poner
                                -- ahi un "(sin dato)" lo convertia en una tercera opcion
                                -- del filtro, que es mezclar dos cosas distintas: si hay
                                -- o no cubicador se mira en el filtro de cubicador.
                                CASE WHEN r.cubicador_asignado IS NULL THEN NULL
                                     WHEN {NOMBRE_CUB} = ANY(%s) THEN 'Interno'
                                     ELSE 'Externo' END),
                       COALESCE(at.segmento,
                                CASE WHEN r.segmento ILIKE 'edificaci%%' THEN '4 y 5'
                                     ELSE NULLIF(r.segmento, '') END, '(sin segmento)'),
                       COALESCE(r.tipo_reclamo, 'error'),
                       COALESCE(r.aplica, 'si'),
                       CASE WHEN r.categoria_ishikawa IS NULL THEN 'sin_causa'
                            WHEN r.analisis_validado_el IS NULL THEN 'por_validar'
                            ELSE 'validado' END,
                       COALESCE(NULLIF(r.sub_causa, ''), r.cod_causa),
                       r.historico,
                       COUNT(*),
                       COALESCE(SUM(r.kilos_mal_fabricados), 0)::bigint,
                       COUNT(*) FILTER (WHERE COALESCE(r.kilos_mal_fabricados, 0) > 0)
                  FROM reclamos r
                  LEFT JOIN users u ON u.email = r.cubicador_asignado
                  LEFT JOIN asa_obra_atributos at ON at.asa_job_id = r.asa_job_id
                 WHERE r.anio_calidad IS NOT NULL
                   -- SOLO RECLAMOS DE CUBICACION. Los «internos» son reclamos a los
                   -- servicios de Armacero, de toda la planta: otra serie, otra cosa.
                   -- No confundir con los cubicadores internos, que si van aca.
                   AND COALESCE(r.tipo_origen, 'externo') = 'externo'
                 GROUP BY 1,2,3,4,5,6,7,8,9,10""", (list(CUBICADORES_INTERNOS),))
            datos = [{"anio": r[0], "mes": r[1], "cubicador": r[2], "servicio": r[3],
                      "segmento": r[4], "tipo": r[5], "aplica": r[6], "analisis": r[7],
                      "causa": r[8], "historico": bool(r[9]),
                      "n": r[10], "kilos": int(r[11] or 0), "con_kilos": r[12]}
                     for r in cur.fetchall()]
    return {"datos": datos, "anio_en_curso": _anio_en_curso(),
            "internos": sorted(CUBICADORES_INTERNOS)}


# ─────────────────────────────────────────────────────────────────────────────
# ANÁLISIS DE LO HISTÓRICO (5-oct)
#
# La arqueología: 411 reclamos de 2022-2025 que aplican y no tienen causa, más 36 que
# la tienen pero importada de planilla y todavía sin validar. Es trabajo de una persona
# sentada clasificando, así que esto está hecho para eso y no para mirar.
#
# POR QUÉ UNA PUERTA APARTE Y NO EL PATCH DE SIEMPRE. El PATCH de reclamos bloquea
# editar el análisis cuando el reclamo está cerrado, que es lo correcto en el flujo
# vivo. Los 511 históricos nacen cerrados: por ahí no se pueden tocar nunca.
# ─────────────────────────────────────────────────────────────────────────────

# QUIÉN ENTRA. Sólo administración, por decisión del usuario: «tal vez accedo yo nomás».
# Mientras los análisis no estén hechos, estos 511 reclamos se leen como un marcador de
# quién lo hizo peor, con gente que ya no está y sin la causa que explica cada caso.
# Para abrirlo a los cubicadores basta agregar su rol a esta tupla.
ROLES_ANALISIS = ("admin",)
# Hasta qué año entra a la lista. 2026 se lleva en la plataforma y tiene su propio
# flujo: mezclarlo acá sería trabajar dos veces el mismo reclamo.
ANIO_TOPE_ANALISIS = 2025


def _exigir_analisis(user):
    if user.get("role") not in ROLES_ANALISIS:
        raise HTTPException(status_code=403, detail="Esta pantalla es de administración.")


def _estado_analisis(categoria, validado_el) -> str:
    """En qué va el análisis de un reclamo. Tres estados y no dos: un análisis importado
    de planilla NO es un análisis validado, y confundirlos esconde el trabajo que falta."""
    if not categoria:
        return "sin_causa"
    return "validado" if validado_el else "por_validar"


@router.get("/reclamos/analisis")
def reclamos_analisis_lista(user=Depends(get_current_user)):
    """LA LISTA DE TRABAJO: un reclamo por fila, con lo justo para elegir cuál abrir.

    Viaja entera y se filtra en el navegador. Son 511 filas sin los textos largos: pedir
    al servidor en cada clic de un filtro haría que marcar y desmarcar cubicadores se
    sienta lento, que es justo lo que hay que hacer mucho acá.
    """
    _exigir_analisis(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT r.id, r.correlativo, r.anio_calidad, r.fecha_deteccion,
                       COALESCE(ao.nombre, p.nombre_proyecto, r.obra_texto, '(sin obra)'),
                       COALESCE(NULLIF(TRIM(COALESCE(u.nombre,'') || ' ' || COALESCE(u.apellido,'')), ''),
                                r.cubicador_asignado, 'Sin cubicador'),
                       -- El %% va doble porque esta consulta SÍ lleva parámetros: con
                       -- uno solo, psycopg lo lee como un marcador y revienta.
                       COALESCE(at.segmento,
                                CASE WHEN r.segmento ILIKE 'edificaci%%' THEN '4 y 5'
                                     ELSE NULLIF(r.segmento, '') END, '(sin segmento)'),
                       COALESCE(r.tipo_reclamo, 'error'), r.kilos_mal_fabricados,
                       r.titulo, r.aplica, r.categoria_ishikawa, r.cod_causa,
                       r.analisis_validado_el, r.analisis_validado_por
                  FROM reclamos r
                  LEFT JOIN proyectos p ON p.id_proyecto = r.id_proyecto
                  LEFT JOIN asa_obras ao ON ao.asa_job_id = p.asa_job_id
                  LEFT JOIN users u ON u.email = r.cubicador_asignado
                  LEFT JOIN asa_obra_atributos at ON at.asa_job_id = r.asa_job_id
                 WHERE r.historico AND r.anio_calidad <= %s
                 ORDER BY r.anio_calidad DESC, r.fecha_deteccion""",
                (ANIO_TOPE_ANALISIS,))
            filas = [{
                "id": r[0], "correlativo": r[1], "anio": r[2], "fecha": r[3],
                "obra": r[4], "cubicador": r[5], "segmento": r[6], "tipo": r[7],
                "kilos": float(r[8]) if r[8] is not None else None,
                "titulo": r[9], "aplica": r[10] or "si",
                "categoria": r[11], "cod_causa": r[12],
                "validado_por": r[14],
                "estado": _estado_analisis(r[11], r[13]),
            } for r in cur.fetchall()]
            # El catálogo viaja junto a la lista y no en otra llamada: es el mismo para
            # todas las filas, son 35 causas, y así el selector está listo apenas se
            # abre el primer reclamo.
            cur.execute("""SELECT s.codigo, c.slug, c.nombre, s.descripcion
                             FROM area_rca_subcausas s
                             JOIN area_rca_categorias c ON c.id = s.categoria_id
                             JOIN areas a ON a.id = c.area_id
                            WHERE a.nombre = 'Cubicaciones' AND COALESCE(s.activo, TRUE)
                            ORDER BY c.nombre, s.orden, s.id""")
            causas = [{"codigo": r[0], "categoria": r[1], "categoria_nombre": r[2],
                       "descripcion": r[3]} for r in cur.fetchall()]
            # El area de Cubicaciones: el modal de causas de Reclamos carga la matriz
            # Ishikawa por area, y todos los historicos son de esa area.
            cur.execute("SELECT id FROM areas WHERE nombre = 'Cubicaciones' LIMIT 1")
            fila_area = cur.fetchone()
    return {"filas": filas, "causas": causas, "anio_tope": ANIO_TOPE_ANALISIS,
            "area_id": fila_area[0] if fila_area else None}


@router.get("/reclamos/analisis/{reclamo_id}")
def reclamos_analisis_detalle(reclamo_id: int, user=Depends(get_current_user)):
    """Todo lo que hace falta para decidir la causa de UN reclamo: lo que trajo la
    planilla y lo que ya se haya escrito."""
    _exigir_analisis(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT r.id, r.correlativo, r.anio_calidad, r.fecha_deteccion, r.titulo,
                       r.descripcion, r.observaciones,
                       COALESCE(ao.nombre, p.nombre_proyecto, r.obra_texto, '(sin obra)'),
                       COALESCE(NULLIF(TRIM(COALESCE(u.nombre,'') || ' ' || COALESCE(u.apellido,'')), ''),
                                r.cubicador_asignado, 'Sin cubicador'),
                       r.kilos_mal_fabricados, r.tipo_reclamo, r.aplica,
                       r.categoria_ishikawa, r.cod_causa, r.sub_causa, r.explicacion_causa,
                       r.analista, r.fecha_analisis, r.analisis_validado_por,
                       r.analisis_validado_el, r.fuente, r.id_calidad, r.detectado_por
                  FROM reclamos r
                  LEFT JOIN proyectos p ON p.id_proyecto = r.id_proyecto
                  LEFT JOIN asa_obras ao ON ao.asa_job_id = p.asa_job_id
                  LEFT JOIN users u ON u.email = r.cubicador_asignado
                 WHERE r.id = %s AND r.historico""", (reclamo_id,))
            r = cur.fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Ese reclamo no es del histórico.")
            # Las acciones que traía la ficha de análisis, si venía con alguna.
            cur.execute("""SELECT tipo, descripcion, responsable, fecha_prevista
                             FROM reclamo_acciones WHERE reclamo_id = %s ORDER BY id""",
                        (reclamo_id,))
            acciones = [{"tipo": a[0], "descripcion": a[1], "responsable": a[2],
                         "fecha_prevista": a[3]} for a in cur.fetchall()]
    return {
        "id": r[0], "correlativo": r[1], "anio": r[2], "fecha": r[3], "titulo": r[4],
        "descripcion": r[5], "observaciones": r[6], "obra": r[7], "cubicador": r[8],
        "kilos": float(r[9]) if r[9] is not None else None,
        "tipo": r[10], "aplica": r[11] or "si",
        "categoria": r[12], "cod_causa": r[13], "sub_causa": r[14], "explicacion": r[15],
        "analista": r[16], "fecha_analisis": r[17],
        "validado_por": r[18], "validado_el": r[19].isoformat() if r[19] else None,
        "fuente": r[20], "id_calidad": r[21], "detectado_por": r[22],
        "estado": _estado_analisis(r[12], r[19]), "acciones": acciones,
    }


class AnalisisBody(BaseModel):
    cod_causa: Optional[str] = None
    explicacion: Optional[str] = None
    aplica: Optional[str] = None
    tipo_reclamo: Optional[str] = None


def _exigir_valores_de_analisis(body):
    if body.aplica and body.aplica not in APLICA_VALUES:
        raise HTTPException(status_code=422, detail="Aplica no válido: " + " / ".join(APLICA_VALUES))
    if body.tipo_reclamo and body.tipo_reclamo not in TIPOS_RECLAMO:
        raise HTTPException(status_code=422, detail="Tipo no válido: " + " / ".join(TIPOS_RECLAMO))


def _causa_del_catalogo(cur, cod_causa):
    """(categoria, sub_causa) del código elegido; (None, None) si no eligió causa."""
    if not cod_causa:
        return None, None
    cur.execute("""SELECT c.slug, s.descripcion
                     FROM area_rca_subcausas s
                     JOIN area_rca_categorias c ON c.id = s.categoria_id
                     JOIN areas a ON a.id = c.area_id
                    WHERE a.nombre = 'Cubicaciones' AND s.codigo = %s""",
                (cod_causa,))
    cau = cur.fetchone()
    if not cau:
        raise HTTPException(status_code=422, detail="Esa causa no existe en el catálogo.")
    return cau


@router.put("/reclamos/analisis/{reclamo_id}")
def reclamos_analisis_guardar(reclamo_id: int, body: AnalisisBody,
                              user=Depends(get_current_user)):
    """Guarda el análisis de un reclamo histórico y lo deja VALIDADO.

    La categoría no se manda: sale del código de la sub-causa, que es lo que el usuario
    elige. Mandar las dos permitiría guardar una causa de Mano de obra con la categoría
    de Máquina, que es exactamente el error que traían algunas fichas en planilla.
    """
    _exigir_analisis(user)
    email = user.get("email", "?")
    _exigir_valores_de_analisis(body)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT correlativo FROM reclamos WHERE id = %s AND historico", (reclamo_id,))
            fila = cur.fetchone()
            if not fila:
                raise HTTPException(status_code=404, detail="Ese reclamo no es del histórico.")
            categoria, sub = _causa_del_catalogo(cur, body.cod_causa)
            # Se estampa como validado SÓLO si quedó con causa: guardar sin elegir causa
            # es dejarlo a medias, y marcarlo listo lo sacaría de la lista de pendientes.
            validado = bool(categoria)
            cur.execute(
                """UPDATE reclamos SET
                     categoria_ishikawa = %s, cod_causa = %s, sub_causa = %s,
                     explicacion_causa = COALESCE(%s, explicacion_causa),
                     aplica = COALESCE(%s, aplica),
                     tipo_reclamo = COALESCE(%s, tipo_reclamo),
                     metodo_rca = CASE WHEN %s THEN 'ishikawa' ELSE metodo_rca END,
                     analisis_validado_por = CASE WHEN %s THEN %s ELSE NULL END,
                     analisis_validado_el = CASE WHEN %s THEN now() ELSE NULL END,
                     fecha_actualizacion = now()::text
                   WHERE id = %s""",
                (categoria, body.cod_causa if categoria else None, sub,
                 (body.explicacion or "").strip() or None, body.aplica, body.tipo_reclamo,
                 validado, validado, email, validado, reclamo_id))
            audit(email, "reclamo_analisis_historico",
                  "%s: %s" % (fila[0], body.cod_causa or "sin causa"), "reclamo", str(reclamo_id))
    return reclamos_analisis_detalle(reclamo_id, user)


# ─────────────────────────────────────────────────────────────────────────────
# INDICADORES: LOS RECLAMOS CONTRA LO QUE SE CUBICÓ (5-oct)
#
# Un reclamo solo no dice nada: 100 reclamos sobre 30.000 toneladas es mejor que 20 sobre
# 2.000. Lo que orienta dónde apuntar es la TASA, reclamos por tonelada cubicada, y eso
# necesita el denominador, que vive en aSa (el espejo `asa_pedidos`). Acá se juntan las
# dos fuentes por lo único que comparten: quién cubicó, qué obra y en qué año.
# ─────────────────────────────────────────────────────────────────────────────

# QUIÉN ES QUIÉN EN aSa. `DetailPerson` viene como login (Gmendoza, MarioP) y los
# reclamos traen el nombre de la persona. Doce correspondencias dictadas por la data: cada
# login detalla las mismas obras que esa persona tiene reclamadas. RMC va aparte: no es
# una persona sino un proveedor externo de cubicación, y en aSa detalló 703 códigos en
# 2024 en las mismas obras donde sus reclamos quedaron sin cubicador.
ASA_PERSONA = {
    "gmendoza": "Gerardo Mendoza", "dvenegas": "Daniel Venegas", "jrodriguez": "Jose Rodriguez",
    "jhvelasquez": "Javier Velasquez", "jsanchez": "Johnny Sanchez", "mariop": "Mario Puyo",
    "eramirez": "Emilio Ramirez", "hmondaca": "Hans Mondaca", "csantos": "Carlos Santos",
    "nlopez": "Nicolas Lopez", "rmc": "RMC",
}
# Años SIN base: ni aSa ni la planilla tienen lo cubicado (2021: aSa empezó en abril y la
# planilla de calidad parte en 2022). No se calcula tasa: se muestra el año sin base.
ANIOS_SIN_BASE_ASA = (2021,)
# Años cuya base sale de la PLANILLA DE CALIDAD y no de aSa: aSa venía en implementación
# (del 2022 tiene 3.092 toneladas contra las 29.931 que registró el área por cubicador y
# obra). La tabla base_cubicacion_planilla la carga scripts/importar_base_cubicacion.py.
# De 2023 en adelante planilla y aSa coinciden dentro del 10% y manda aSa, que está viva.
ANIOS_BASE_PLANILLA = (2022,)
# LAS OBRAS «- BARRAS» NO SON OBRAS. En aSa casi cada obra tiene un segundo código con
# ese sufijo para las barras dimensionadas: son 268 de 675 nombres y 15.735 toneladas
# en 2023-2026. El usuario lo dijo claro: «no deben sumar kilos ni contabilizar obras
# porque estarían duplicando data». Fuera del denominador, kilos y obras por igual.
PATRON_OBRA_BARRAS = r"(^|[ -])barras?( |$|-)"
# El estado de aSa que significa «nunca se fabricó»; lo mismo que usa el módulo de aSa.
ESTADO_NUNCA_ASA = "Cancelled"


def _sin_acento(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s or ""))
    return "".join(c for c in s if not unicodedata.combining(c))


def _servicio_de_cubicador(nombre):
    internos = {_sin_acento(x).lower() for x in CUBICADORES_INTERNOS}
    return "Interno" if _sin_acento(nombre or "").lower() in internos else "Externo"


def _base_de_asa(cur) -> list:
    """Lo cubicado según aSa: por año, persona, obra y segmento."""
    cur.execute("""
        SELECT EXTRACT(YEAR FROM p.order_date)::int, p.detail_person, p.asa_job_id,
               MAX(p.job_name), at.segmento, COUNT(*), COALESCE(SUM(p.kg), 0)
          FROM asa_pedidos p
          LEFT JOIN asa_obra_atributos at ON at.asa_job_id = p.asa_job_id
         WHERE p.order_date IS NOT NULL
           AND COALESCE(p.estado, '') <> %s
           AND COALESCE(p.job_name, '') !~* %s AND p.asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)
           AND EXTRACT(YEAR FROM p.order_date)::int <> ALL(%s)
         GROUP BY 1, 2, 3, 5""", (ESTADO_NUNCA_ASA, PATRON_OBRA_BARRAS, list(ANIOS_BASE_PLANILLA)))
    base = []
    for anio, login, job, obra, seg, cc, kg in cur.fetchall():
        persona = ASA_PERSONA.get((login or "").strip().lower(), (login or "?").strip())
        conocido = (login or "").strip().lower() in ASA_PERSONA
        # Un login que no está en ASA_PERSONA no es cubicador (administración,
        # planificación, el propio usuario): no es interno ni externo, y el tablero
        # lo deja fuera de la base diciendo cuánto queda fuera (6-oct).
        base.append({"anio": anio, "persona": persona, "conocido": conocido,
                     "servicio": _servicio_de_cubicador(persona) if conocido else None,
                     "segmento": seg or "(sin segmento)", "fuente": "asa",
                     "obra_id": job, "obra": obra, "cc": cc, "ton": round(float(kg) / 1000.0, 2)})
    return base


def _base_de_la_planilla(cur) -> list:
    """LA BASE DEL 2022, DE LA PLANILLA (ver ANIOS_BASE_PLANILLA). Una fila por
    cubicador y obra; el servicio es el que dice la planilla, el segmento el de
    aSa si la obra calzó. Sin códigos de control: la planilla no los trae."""
    cur.execute("""SELECT anio, cubicador, servicio, obra, asa_job_id, segmento, kg
                     FROM base_cubicacion_planilla WHERE anio = ANY(%s)""",
                (list(ANIOS_BASE_PLANILLA),))
    return [{"anio": anio, "persona": cub, "conocido": True,
             "servicio": serv or _servicio_de_cubicador(cub),
             "segmento": seg or "(sin segmento)", "fuente": "planilla",
             "obra_id": job or ("planilla|" + obra), "obra": obra, "cc": 0,
             "ton": round(float(kg) / 1000.0, 2)}
            for anio, cub, serv, obra, job, seg, kg in cur.fetchall()]


def _reclamos_por_dimension(cur) -> list:
    """Lo reclamado, por las mismas dimensiones que la base."""
    NOMBRE_CUB = ("COALESCE(NULLIF(TRIM(COALESCE(u.nombre,'') || ' ' || COALESCE(u.apellido,'')), ''), "
                  "r.cubicador_asignado)")
    cur.execute(f"""
        SELECT r.anio_calidad, {NOMBRE_CUB}, r.asa_job_id,
               COALESCE(o.nombre, p2.nombre_proyecto, r.obra_texto),
               COALESCE(at.segmento,
                        CASE WHEN r.segmento ILIKE 'edificaci%%' THEN '4 y 5'
                             ELSE NULLIF(r.segmento, '') END, '(sin segmento)'),
               COALESCE(r.aplica, 'si'), r.servicio,
               COUNT(*), COALESCE(SUM(r.kilos_mal_fabricados), 0)
          FROM reclamos r
          LEFT JOIN users u ON u.email = r.cubicador_asignado
          LEFT JOIN proyectos p2 ON p2.id_proyecto = r.id_proyecto
          LEFT JOIN asa_obras o ON o.asa_job_id = r.asa_job_id
          LEFT JOIN asa_obra_atributos at ON at.asa_job_id = r.asa_job_id
         WHERE r.anio_calidad IS NOT NULL
           AND COALESCE(r.tipo_origen, 'externo') = 'externo'
         GROUP BY 1, 2, 3, 4, 5, 6, 7""")
    return [{"anio": anio, "persona": cub or "Sin asignar", "obra_id": job,
             "obra": obra or "(sin obra)", "segmento": seg, "aplica": aplica,
             "servicio": serv or (_servicio_de_cubicador(cub) if cub else None),
             "n": n, "kilos": int(kg or 0)}
            for anio, cub, job, obra, seg, aplica, serv, n, kg in cur.fetchall()]


@router.get("/reclamos/indicadores")
def reclamos_indicadores(user=Depends(require_admin_or_admin_calidad)):
    """LAS DOS FUENTES, agrupadas por las mismas dimensiones, para que el navegador las cruce
    y calcule tasas al filtrar.

    `base` es lo cubicado, de aSa: por año, persona, obra y segmento, con códigos de
    control y toneladas. `reclamos` es lo reclamado, por las mismas dimensiones. Viajan
    separadas y no ya divididas: una tasa pre-calculada no se puede volver a filtrar, y
    filtrar es justamente lo que hace útil este tablero.

    Lo cancelado en aSa no cuenta como cubicado: nunca se fabricó.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            base = _base_de_asa(cur)
            base.extend(_base_de_la_planilla(cur))
            reclamos = _reclamos_por_dimension(cur)
    return {"base": base, "reclamos": reclamos, "anio_en_curso": _anio_en_curso(),
            "anios_sin_base": list(ANIOS_SIN_BASE_ASA)}


@router.get("/reclamos/ishikawa")
def get_ishikawa(area_id: Optional[int] = None, user=Depends(get_current_user)):
    """Devuelve la matriz Ishikawa del área indicada (desde BD).
    Si el área no tiene matriz propia, devuelve lista vacía para que el front ofrezca 5 Por Qué."""
    if area_id:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT arc.id, arc.slug, arc.nombre, arc.orden
                    FROM area_rca_categorias arc
                    WHERE arc.area_id = %s
                    ORDER BY arc.orden, arc.id
                """, (area_id,))
                cats = cur.fetchall()
                if cats:
                    cat_ids = [c[0] for c in cats]
                    cur.execute("""
                        SELECT categoria_id, codigo, descripcion
                        FROM area_rca_subcausas
                        WHERE categoria_id = ANY(%s) AND activo = TRUE
                        ORDER BY orden, id
                    """, (cat_ids,))
                    subs_by_cat = {}
                    for row in cur.fetchall():
                        subs_by_cat.setdefault(row[0], []).append({"cod": row[1], "texto": row[2]})
                    return {
                        "data": [
                            {"key": c[1], "label": c[2], "subcausas": subs_by_cat.get(c[0], [])}
                            for c in cats
                        ]
                    }
        # Área sin matriz → devuelve vacío (el front activa 5 Por Qué por defecto)
        return {"data": []}
    # Sin area_id: fallback al dict hardcodeado (compatibilidad con reclamos sin área)
    return {
        "data": [
            {"key": k, "label": ISHIKAWA_LABELS[k], "subcausas": ISHIKAWA_SUBCAUSAS[k]}
            for k in CATEGORIAS_ISHIKAWA
        ]
    }


@router.get("/reclamos/areas")
def get_areas_para_selector(user=Depends(get_current_user)):
    """Lista ligera de áreas activas (id + nombre) para poblar selectores.
    Accesible a cualquier usuario autenticado: un miembro necesita las áreas
    para crear un reclamo interno (elegir área destino), sin requerir el panel
    admin de áreas (/admin/areas, que trae conteos/usuarios/config y es admin-only)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, nombre FROM areas
                WHERE activo = TRUE
                ORDER BY nombre
            """)
            rows = cur.fetchall()
    return [{"id": r[0], "nombre": r[1], "activo": True} for r in rows]


@router.get("/reclamos/usuarios-usc")
def get_usuarios_usc(user=Depends(get_current_user)):
    """Lista de usuarios con rol USC para dropdown de asignación."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT email, nombre, apellido 
                FROM users 
                WHERE role = 'usc' AND activo = TRUE 
                ORDER BY nombre, apellido, email
            """)
            rows = cur.fetchall()
    return {
        "data": [
            {"email": r[0], "nombre": r[1], "apellido": r[2],
             "display": ((r[1] or '') + ' ' + (r[2] or '')).strip() or r[0]}
            for r in rows
        ]
    }


# ========================= VALIDACIÓN — KPIs =========================
# NOTE: debe declararse antes de /reclamos/{reclamo_id}

@router.get("/reclamos/validacion-kpis")
def reclamos_validacion_kpis(user=Depends(get_current_user)):
    """KPIs para el sub-tab Validaciones.
    - en_revision: reclamos esperando revisión del Jefe de Servicio
    - pendientes: reclamos en estado 'validacion' (esperando a Calidad)
    - abiertos: reclamos no cerrados ni rechazados
    - cerrados: reclamos cerrados
    Devueltos y tiempo promedio quedan para la sección de reportes (5.40).
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            # Todos con NOT historico: esto mide el trabajo de validacion que hay sobre
            # la mesa. Los 511 cargados de planillas nacen cerrados y no pasan por
            # validacion, asi que sumaban de golpe al contador de "cerrados".
            cur.execute("SELECT COUNT(*) FROM reclamos WHERE estado = 'en_revision' AND NOT historico")
            en_revision = int(cur.fetchone()[0])
            cur.execute("SELECT COUNT(*) FROM reclamos WHERE estado = 'validacion' AND NOT historico")
            pendientes = int(cur.fetchone()[0])
            cur.execute("SELECT COUNT(*) FROM reclamos WHERE estado NOT IN ('cerrado','rechazado') AND NOT historico")
            abiertos = int(cur.fetchone()[0])
            cur.execute("SELECT COUNT(*) FROM reclamos WHERE estado = 'cerrado' AND NOT historico")
            cerrados = int(cur.fetchone()[0])
    return {"en_revision": en_revision, "pendientes": pendientes, "abiertos": abiertos, "cerrados": cerrados}


# ========================= PRESENTACIONES =========================
# NOTE: These routes MUST be declared before /reclamos/{reclamo_id}
# otherwise FastAPI matches "para-presentar" as {reclamo_id} → 422 error.

# PRESENTACIONES TRABAJA DESDE ESTE AÑO. Los reclamos de años anteriores (los históricos
# cargados de planilla) todavía no están estandarizados: el usuario los dejó fuera hasta
# que la BD esté al día, y entonces abrirá 2025 bajando este número (16-nov). Es un piso y
# no «el año en curso» para que en enero no desaparezcan los de 2026 que falten.
PRESENTACIONES_DESDE_ANIO = 2026
_PRES_ANIO_SQL = ("COALESCE(r.anio_calidad, "
                  "EXTRACT(YEAR FROM COALESCE(r.fecha_deteccion, r.fecha_creacion)::timestamp)::int)")
_PRES_MES_SQL = "EXTRACT(MONTH FROM COALESCE(r.fecha_deteccion, r.fecha_creacion)::timestamp)::int"


@router.get("/reclamos/para-presentar")
def reclamos_para_presentar(user=Depends(get_current_user)):
    """Lista de reclamos elegibles para presentación.
    Requisito: estado = 'cerrado'.
    Cubicadores solo ven sus reclamos asignados; admin/admin_calidad ven todos.
    """
    email = user.get("email", "")
    role = user.get("role", "")
    with get_conn() as conn:
        with conn.cursor() as cur:
            role_filter = ""
            params = []
            if role in ("externo", "miembro", "jefe_servicio"):
                role_filter = "AND (r.cubicador_asignado = %s OR r.respuesta_por = %s)"
                params.extend([email, email])
            elif role not in ("admin", "admin_calidad"):
                role_filter, params = build_role_filter(user, cur)

            cur.execute(f"""
                SELECT r.id, r.correlativo, r.titulo, r.descripcion, r.estado,
                       r.tipo_reclamo, r.aplica,
                       r.cubicador_asignado,
                       COALESCE(uc.nombre, '') AS cub_nombre,
                       COALESCE(uc.apellido, '') AS cub_apellido,
                       r.respuesta_texto,
                       r.categoria_ishikawa, r.sub_causa, r.cod_causa,
                       r.fecha_deteccion,
                       COALESCE(p.nombre_proyecto, r.id_proyecto, '') AS nombre_proyecto,
                       r.presentacion_realizada,
                       r.presentacion_fecha,
                       r.presentacion_por,
                       r.presentacion_asistentes,
                       r.presentacion_comentarios,
                       r.detectado_por, r.area_aplica,
                       r.kilos_mal_fabricados,
                       {_PRES_ANIO_SQL} AS anio, {_PRES_MES_SQL} AS mes,
                       r.anio_calidad, r.numero_calidad
                FROM reclamos r
                LEFT JOIN users uc ON uc.email = r.cubicador_asignado
                LEFT JOIN proyectos p ON p.id_proyecto = r.id_proyecto
                WHERE r.estado = 'cerrado'
                  AND {_PRES_ANIO_SQL} >= %s
                  {role_filter}
                ORDER BY r.presentacion_realizada ASC NULLS FIRST, r.id DESC
            """, [PRESENTACIONES_DESDE_ANIO] + list(params))
            rows = cur.fetchall()

            # Lista para el selector de asistentes: miembros del área Cubicaciones
            # (antes filtraba role='cubicador', rol ya migrado a miembro → quedaba
            # vacío). Se identifican por pertenencia al área cuyo slug/nombre es
            # Cubicaciones, vía area_usuarios.
            cur.execute("""
                SELECT u.email, COALESCE(u.nombre, '') AS nombre, COALESCE(u.apellido, '') AS apellido
                FROM users u
                JOIN area_usuarios au ON au.user_id = u.id
                JOIN areas a ON a.id = au.area_id
                WHERE u.activo = TRUE
                  AND (a.slug ILIKE 'cubica%' OR a.nombre ILIKE 'cubica%')
                ORDER BY nombre, apellido
            """)
            cubicadores = cur.fetchall()

    return {
        "data": [
            {
                "id": r[0], "correlativo": r[1], "titulo": r[2], "descripcion": r[3],
                "estado": r[4], "tipo_reclamo": r[5], "aplica": r[6],
                "cubicador_asignado": r[7],
                "cubicador_nombre": ((r[8] or "") + " " + (r[9] or "")).strip() or r[7],
                "respuesta_texto": r[10],
                "categoria_ishikawa": r[11], "sub_causa": r[12], "cod_causa": r[13],
                "fecha_deteccion": r[14], "nombre_proyecto": r[15],
                "presentacion_realizada": r[16] or False,
                "presentacion_fecha": r[17], "presentacion_por": r[18],
                "presentacion_asistentes": r[19], "presentacion_comentarios": r[20],
                "detectado_por": r[21], "area_aplica": r[22],
                "kilos_mal_fabricados": r[23],
                "anio": r[24], "mes": r[25],
                "anio_calidad": r[26], "numero_calidad": r[27],
            }
            for r in rows
        ],
        "cubicadores": [
            {"email": c[0], "nombre": ((c[1] or "") + " " + (c[2] or "")).strip() or c[0]}
            for c in cubicadores
        ],
    }


@router.get("/reclamos/presentaciones-stats")
def presentaciones_stats(user=Depends(get_current_user)):
    """Stats para dashboards del tab de presentaciones."""
    email = user.get("email", "")
    role = user.get("role", "")
    with get_conn() as conn:
        with conn.cursor() as cur:
            role_filter = ""
            params = []
            if role in ("externo", "miembro", "jefe_servicio"):
                role_filter = "AND (r.cubicador_asignado = %s OR r.respuesta_por = %s)"
                params.extend([email, email])
            elif role not in ("admin", "admin_calidad"):
                role_filter, params = build_role_filter(user, cur)

            base = f"""
                FROM reclamos r
                LEFT JOIN users uc ON uc.email = r.cubicador_asignado
                WHERE r.estado = 'cerrado'
                  AND {_PRES_ANIO_SQL} >= %s
                  {role_filter}
            """
            params = [PRESENTACIONES_DESDE_ANIO] + list(params)

            # Presentados por cubicador
            cur.execute(f"""
                SELECT r.cubicador_asignado,
                       COALESCE(uc.nombre, '') || ' ' || COALESCE(uc.apellido, '') AS nombre,
                       COUNT(*) AS total
                {base}
                  AND r.presentacion_realizada = TRUE
                GROUP BY r.cubicador_asignado, uc.nombre, uc.apellido
                ORDER BY total DESC
            """, params)
            presentados_por_cub = [
                {"email": r[0], "nombre": r[1].strip() or r[0], "total": int(r[2])}
                for r in cur.fetchall()
            ]

            # Por presentar por cubicador
            cur.execute(f"""
                SELECT r.cubicador_asignado,
                       COALESCE(uc.nombre, '') || ' ' || COALESCE(uc.apellido, '') AS nombre,
                       COUNT(*) AS total
                {base}
                  AND (r.presentacion_realizada = FALSE OR r.presentacion_realizada IS NULL)
                GROUP BY r.cubicador_asignado, uc.nombre, uc.apellido
                ORDER BY total DESC
            """, params)
            por_presentar_por_cub = [
                {"email": r[0], "nombre": r[1].strip() or r[0], "total": int(r[2])}
                for r in cur.fetchall()
            ]

            # Totals
            cur.execute(f"""
                SELECT
                    COUNT(*) FILTER (WHERE r.presentacion_realizada = TRUE) AS presentados,
                    COUNT(*) FILTER (WHERE r.presentacion_realizada = FALSE OR r.presentacion_realizada IS NULL) AS por_presentar
                {base}
            """, params)
            totals = cur.fetchone()

    return {
        "presentados": int(totals[0]),
        "por_presentar": int(totals[1]),
        "presentados_por_cubicador": presentados_por_cub,
        "por_presentar_por_cubicador": por_presentar_por_cub,
    }


class PresentarReclamoRequest(BaseModel):
    asistentes: List[str]
    comentarios: str


# ========================= RECLAMO DETAIL (parameterized routes below) =========================

@router.post("/reclamos/{reclamo_id}/presentar")
def presentar_reclamo(reclamo_id: int, body: PresentarReclamoRequest, user=Depends(get_current_user)):
    """Marcar un reclamo como presentado."""
    email = user.get("email", "unknown")
    role = user.get("role", "usc")
    now = datetime.now(timezone.utc).isoformat()

    if role not in ("admin", "admin_calidad", "externo", "miembro", "jefe_servicio"):
        raise HTTPException(status_code=403, detail="No tiene permiso para presentar reclamos")

    if not body.asistentes:
        raise HTTPException(status_code=400, detail="Debe seleccionar al menos un asistente")
    if not body.comentarios or not body.comentarios.strip():
        raise HTTPException(status_code=400, detail="Debe ingresar comentarios de la presentación")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, cubicador_asignado, respuesta_texto, presentacion_realizada, respuesta_por
                FROM reclamos WHERE id = %s
            """, (reclamo_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Reclamo no encontrado")
            if not row[1] or not row[2]:
                raise HTTPException(status_code=400, detail="El reclamo no tiene cubicador asignado o respuesta")

            if role in ("externo", "miembro", "jefe_servicio"):
                rec = {"cubicador_asignado": row[1], "respuesta_por": row[4]}
                if not _es_propietario_cubicador(rec, email):
                    raise HTTPException(status_code=403, detail="Solo puede presentar reclamos propios")

            asistentes_str = ",".join(body.asistentes)
            cur.execute("""
                UPDATE reclamos SET
                    presentacion_realizada = TRUE,
                    presentacion_fecha = %s,
                    presentacion_por = %s,
                    presentacion_asistentes = %s,
                    presentacion_comentarios = %s
                WHERE id = %s
            """, (now, email, asistentes_str, body.comentarios.strip(), reclamo_id))

    _invalidate_reclamo_cache(reclamo_id)
    audit(email, "presentar_reclamo", f"Reclamo #{reclamo_id} presentado", "reclamo", str(reclamo_id))
    return {"ok": True, "id": reclamo_id}


# ========================= CACHE EN MEMORIA (FASE 8.2.1) =========================
# M1.7 — un solo mecanismo de caché en la plataforma: cache.py (TTL + lock).
# El detalle de reclamo usa el prefijo "reclamos:detalle:<id>:", así también lo
# barre la invalidación general _invalidate_reclamos_cache ("reclamos:").

_CACHE_DETALLE_TTL = 300  # 5 minutos
_schema_columns_cache = {}

def _get_cache_key(
    reclamo_id: int,
    include_images: bool = True,
    include_seguimientos: bool = True,
    include_acciones: bool = True,
) -> str:
    return (
        f"reclamos:detalle:{reclamo_id}:"
        f"imgs_{include_images}_seg_{include_seguimientos}_acc_{include_acciones}"
    )

def _set_cache(cache_key: str, data):
    _cache.put(cache_key, data, ttl=_CACHE_DETALLE_TTL)

def _invalidate_reclamo_cache(reclamo_id: int):
    _cache.invalidate(f"reclamos:detalle:{reclamo_id}:")
    _invalidate_reclamos_cache()


def _get_table_columns(cur, table_name: str):
    cache_key = table_name.lower()
    if cache_key in _schema_columns_cache:
        return _schema_columns_cache[cache_key]

    cur.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = %s
        """,
        (cache_key,),
    )
    # NO DEPENDE DEL row_factory DEL LLAMADOR (bug del 25-sep: un cubicador no podía
    # subir imágenes al análisis — "'tuple' object has no attribute 'get'").
    # Esto leía row.get("column_name"), o sea exigía un cursor dict_row, pero en este
    # módulo la mayoría de los cursores son de TUPLAS (get_conn no fija row_factory) y
    # subir_imagen es uno de ellos. Un ayudante de ESQUEMA no puede tener como requisito
    # oculto cómo configuró su cursor quien lo llama: son 30+ cursores en este archivo y
    # cualquiera puede llamarlo mañana. Se lee la única columna del SELECT en las dos
    # formas.
    # Por qué fallaba SOLO a veces: _schema_columns_cache. Si otra petición ya había
    # cacheado la tabla (el GET del reclamo la pide con cursor dict_row), esto ni se
    # ejecutaba. Reventaba cuando la subida de imagen era lo PRIMERO que tocaba esa
    # tabla tras reiniciar el servidor.
    def _nombre(row):
        if isinstance(row, dict):
            return row.get("column_name")
        return row[0] if row else None

    columns = {c for c in (_nombre(row) for row in cur.fetchall()) if c}
    _schema_columns_cache[cache_key] = columns
    return columns

def _filtros_de_acciones(solo_mias, email, estado):
    where = []
    params: list = []
    if solo_mias:
        where.append("(ra.responsable_email = %s OR ra.creado_por = %s)")
        params.extend([email, email])
    if estado in ("pendiente", "en_proceso", "completada"):
        where.append("ra.estado = %s")
        params.append(estado)
    return (" WHERE " + " AND ".join(where)) if where else "", params


def _vencimiento_de_accion(estado, fecha_prev, hoy):
    """(vencimiento, dias_para_vencer): vencida | por_vencer | al_dia, o (None, None)
    si la acción está completada o no tiene fecha válida."""
    from datetime import date as _date
    if estado == "completada" or not fecha_prev:
        return None, None
    try:
        fp = _date.fromisoformat(fecha_prev[:10])
    except (ValueError, TypeError):
        return None, None
    dias_para = (fp - hoy).days
    if dias_para < 0:
        return "vencida", dias_para
    if dias_para <= 7:
        return "por_vencer", dias_para
    return "al_dia", dias_para


def _fila_de_accion(a, fecha_prev, venc, dias_para) -> dict:
    return {
        "id": a.get("id"), "reclamo_id": a.get("reclamo_id"),
        "tipo": a.get("tipo"), "descripcion": a.get("descripcion"),
        "responsable": a.get("responsable"), "responsable_email": a.get("responsable_email"),
        "fecha_prevista": fecha_prev, "fecha_completada": _as_text(a.get("fecha_completada")),
        "estado": a.get("estado"), "creado_por": a.get("creado_por"),
        "correlativo": a.get("correlativo"), "titulo_reclamo": a.get("titulo"),
        "reclamo_estado": a.get("reclamo_estado"), "tipo_origen": a.get("tipo_origen"),
        "vencimiento": venc, "dias_para_vencer": dias_para,
    }


# Listado global de acciones (tab Seguimiento de Acciones, 5L.13).
# DEBE ir antes de /reclamos/{reclamo_id} para que FastAPI no matchee
# "acciones" como un id (mismo motivo que /reclamos/cerrados-envio).
@router.get("/reclamos/acciones")
def listar_acciones(scope: Optional[str] = None, estado: Optional[str] = None,
                    vencimiento: Optional[str] = None, user=Depends(get_current_user)):
    """Listado global de acciones para el tab de seguimiento (5L.13).
    - admin/admin_calidad: ven TODAS. Otros roles: solo las asignadas a ellos
      (por responsable_email) o creadas por ellos.
    - scope='mine' fuerza "solo mías" incluso para admin.
    - Filtros opcionales: estado (pendiente|en_proceso|completada),
      vencimiento (vencida|por_vencer|al_dia) — calculado sobre fecha_prevista.
    Devuelve datos del reclamo (correlativo, título) para contexto."""
    email = user.get("email", "unknown")
    role = user.get("role", "usc")
    es_supervisor = role in ("admin", "admin_calidad")
    solo_mias = (scope == "mine") or not es_supervisor
    where_sql, params = _filtros_de_acciones(solo_mias, email, estado)

    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cols = _get_table_columns(cur, "reclamo_acciones")
            if not cols:
                return {"data": []}
            _has_email = "responsable_email" in cols
            cur.execute(f"""
                SELECT ra.id, ra.reclamo_id, ra.tipo, ra.descripcion,
                       ra.responsable, {'ra.responsable_email' if _has_email else 'NULL'} AS responsable_email,
                       ra.fecha_prevista, ra.fecha_completada, ra.estado, ra.creado_por,
                       r.correlativo, r.titulo, r.estado AS reclamo_estado, r.tipo_origen
                FROM reclamo_acciones ra
                JOIN reclamos r ON r.id = ra.reclamo_id
                {where_sql}
                ORDER BY (ra.estado = 'completada'), ra.fecha_prevista NULLS LAST, ra.id DESC
            """, params)
            rows = cur.fetchall()

    from datetime import date as _date
    hoy = _date.today()
    data = []
    for a in rows:
        fecha_prev = _as_text(a.get("fecha_prevista"))
        venc, dias_para = _vencimiento_de_accion(a.get("estado"), fecha_prev, hoy)
        if vencimiento and venc != vencimiento:
            continue
        data.append(_fila_de_accion(a, fecha_prev, venc, dias_para))
    return {"data": data, "scope": "mine" if solo_mias else "all"}


# Lista de reclamos CERRADOS con estado de envío (Mailing → Cierre Reclamos).
# DEBE ir antes de /reclamos/{reclamo_id} para que FastAPI no matchee
# "cerrados-envio" como un id (mismo motivo que /reclamos/para-presentar).
@router.get("/reclamos/cerrados-envio")
def reclamos_cerrados_envio(user=Depends(get_current_user)):
    """Reclamos EXTERNOS cerrados + su estado de envío de informe. Solo admin/admin_calidad.
    Internos no se incluyen: esos usuarios ya tienen acceso al sistema y no requieren
    el envío del informe por correo (decisión 2026-06-17)."""
    if user.get("role") not in ("admin", "admin_calidad"):
        raise HTTPException(status_code=403, detail="Solo Calidad puede ver esta lista")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT r.id,
                       COALESCE(r.correlativo, '#' || r.id) AS correlativo,
                       r.titulo,
                       COALESCE(p.nombre_proyecto, r.id_proyecto, '') AS proyecto,
                       -- Año: usa anio_calidad; si no, los 4 primeros chars de
                       -- fecha_creacion (TEXT ISO 'YYYY-...'), solo si son 4 dígitos.
                       -- Inmune al formato: nada de ::timestamp ni ::int sobre texto
                       -- arbitrario (eso tumbaba la query con reclamos legacy → lista vacía).
                       COALESCE(
                           r.anio_calidad,
                           CASE WHEN LEFT(COALESCE(r.fecha_creacion,''), 4) ~ '^[0-9]{4}$'
                                THEN LEFT(r.fecha_creacion, 4)::int END
                       ) AS anio,
                       r.tipo_origen,
                       (SELECT COUNT(*) FROM reclamo_envios e
                        WHERE e.reclamo_id = r.id AND e.estado = 'enviado') AS envios_ok,
                       (SELECT MAX(e.fecha) FROM reclamo_envios e
                        WHERE e.reclamo_id = r.id AND e.estado = 'enviado') AS ultimo_envio
                FROM reclamos r
                LEFT JOIN proyectos p ON p.id_proyecto = r.id_proyecto
                WHERE r.estado = 'cerrado'
                  AND COALESCE(r.tipo_origen, 'externo') = 'externo'
                ORDER BY anio DESC NULLS LAST, r.id DESC
            """)
            rows = cur.fetchall()
    return [
        {"id": r[0], "correlativo": r[1], "titulo": r[2], "proyecto": r[3],
         "anio": int(r[4]) if r[4] else None, "tipo_origen": r[5],
         "envios_ok": int(r[6] or 0), "ultimo_envio": _as_text(r[7])}
        for r in rows
    ]


# ========================= ENDPOINTS OPTIMIZADOS (FASE 8.2.1) =========================

def _ficha_de_reclamo(row) -> dict:
    """Los campos del reclamo tal como los ve el detalle (sin seguimientos, acciones ni imágenes)."""
    return {
        "id": row.get("id"),
        "id_proyecto": row.get("id_proyecto"),
        "titulo": row.get("titulo"),
        "descripcion": row.get("descripcion"),
        "estado": row.get("estado"),
        "prioridad": row.get("prioridad"),
        "categoria_ishikawa": row.get("categoria_ishikawa"),
        "responsable": row.get("responsable"),
        "creado_por": row.get("creado_por"),
        "fecha_creacion": _as_text(row.get("fecha_creacion")),
        "fecha_actualizacion": _as_text(row.get("fecha_actualizacion")),
        "fecha_cierre": _as_text(row.get("fecha_cierre")),
        "nombre_proyecto": row.get("nombre_proyecto") or "",
        "tipo_origen": row.get("tipo_origen") or "externo",
        "aplica": row.get("aplica"),
        "sub_causa": row.get("sub_causa"),
        "cod_causa": row.get("cod_causa"),
        "detectado_por": row.get("detectado_por"),
        "fecha_deteccion": _as_text(row.get("fecha_deteccion")),
        "analista": row.get("analista"),
        "explicacion_causa": row.get("explicacion_causa"),
        "accion_correctiva": row.get("accion_correctiva"),
        "accion_preventiva": row.get("accion_preventiva"),
        "resolucion": row.get("resolucion"),
        "observaciones": row.get("observaciones"),
        "correlativo": row.get("correlativo"),
        "id_calidad": row.get("id_calidad"),
        "anio_calidad": row.get("anio_calidad"),
        "numero_calidad": row.get("numero_calidad"),
        "tipo_reclamo": row.get("tipo_reclamo"),
        "respuesta_texto": row.get("respuesta_texto"),
        "respuesta_fecha": _as_text(row.get("respuesta_fecha")),
        "respuesta_por": row.get("respuesta_por"),
        "area_aplica": row.get("area_aplica"),
        "area_id": row.get("area_id"),
        "area_nombre": row.get("area_nombre"),
        "area_tiene_revision": row.get("area_tiene_revision"),
        "area_tiene_revision_interno": row.get("area_tiene_revision_interno"),
        "fecha_analisis": _as_text(row.get("fecha_analisis")),
        "fecha_fin_analisis": _as_text(row.get("fecha_fin_analisis")),
        "validacion_resultado": row.get("validacion_resultado"),
        "validacion_observaciones": row.get("validacion_observaciones"),
        "validacion_fecha": _as_text(row.get("validacion_fecha")),
        "validacion_por": row.get("validacion_por"),
        "kilos_mal_fabricados": row.get("kilos_mal_fabricados"),
        "tiempo_respuesta": row.get("tiempo_respuesta"),
        "tiempo_respuesta_unidad": row.get("tiempo_respuesta_unidad"),
        "tiempo_respuesta_actualizado_por": row.get("tiempo_respuesta_actualizado_por"),
        "tiempo_respuesta_fecha_actualizacion": _as_text(row.get("tiempo_respuesta_fecha_actualizacion")),
        "asignado_a": row.get("asignado_a"),
        "cubicador_asignado": row.get("cubicador_asignado"),
        "presentacion_realizada": row.get("presentacion_realizada"),
        "presentacion_fecha": _as_text(row.get("presentacion_fecha")),
        "presentacion_por": row.get("presentacion_por"),
        "presentacion_asistentes": row.get("presentacion_asistentes"),
        "presentacion_comentarios": row.get("presentacion_comentarios"),
        "metodo_rca": row.get("metodo_rca") or "ishikawa",
        "cinco_por_que": row.get("cinco_por_que") or [],
    }


def _seguimientos_del_reclamo(cur, reclamo_id) -> list:
    seg_columns = _get_table_columns(cur, "reclamo_seguimientos")
    if not seg_columns:
        return []
    seg_select = [
        "id",
        "usuario" if "usuario" in seg_columns else "NULL AS usuario",
        "comentario" if "comentario" in seg_columns else "NULL AS comentario",
        "estado_anterior" if "estado_anterior" in seg_columns else "NULL AS estado_anterior",
        "estado_nuevo" if "estado_nuevo" in seg_columns else "NULL AS estado_nuevo",
        ("fecha" if "fecha" in seg_columns else "NULL") + " AS fecha_ref",
    ]
    seg_order = "fecha ASC, id ASC" if "fecha" in seg_columns else "id ASC"
    cur.execute(f"""
        SELECT {", ".join(seg_select)}
        FROM reclamo_seguimientos WHERE reclamo_id = %s
        ORDER BY {seg_order}
    """, (reclamo_id,))
    seguimientos = cur.fetchall()
    return [
        {
            "id": s.get("id"),
            "usuario": s.get("usuario"),
            "comentario": s.get("comentario"),
            "estado_anterior": s.get("estado_anterior"),
            "estado_nuevo": s.get("estado_nuevo"),
            "fecha": _as_text(s.get("fecha_ref")),
        }
        for s in seguimientos
    ]


def _columna_o_null(columnas, nombre, alias=None) -> str:
    """La columna si la tabla la tiene; si no, NULL con el mismo nombre (o con `alias`)."""
    if alias:
        return (nombre if nombre in columnas else "NULL") + f" AS {alias}"
    return nombre if nombre in columnas else f"NULL AS {nombre}"


def _acciones_del_reclamo(cur, reclamo_id) -> list:
    acciones_columns = _get_table_columns(cur, "reclamo_acciones")
    if not acciones_columns:
        return []
    acciones_select = [
        "id",
        _columna_o_null(acciones_columns, "tipo"),
        _columna_o_null(acciones_columns, "descripcion"),
        _columna_o_null(acciones_columns, "responsable"),
        _columna_o_null(acciones_columns, "responsable_email"),
        _columna_o_null(acciones_columns, "fecha_prevista", "fecha_prevista_ref"),
        _columna_o_null(acciones_columns, "fecha_completada", "fecha_completada_ref"),
        _columna_o_null(acciones_columns, "estado"),
        _columna_o_null(acciones_columns, "creado_por"),
        _columna_o_null(acciones_columns, "fecha_creacion", "fecha_creacion_ref"),
    ]
    cur.execute(f"""
        SELECT {", ".join(acciones_select)}
        FROM reclamo_acciones
        WHERE reclamo_id = %s
        ORDER BY id ASC
    """, (reclamo_id,))
    acciones = cur.fetchall()
    return [
        {
            "id": a.get("id"),
            "tipo": a.get("tipo"),
            "descripcion": a.get("descripcion"),
            "responsable": a.get("responsable"),
            "responsable_email": a.get("responsable_email"),
            "fecha_prevista": _as_text(a.get("fecha_prevista_ref")),
            "fecha_completada": _as_text(a.get("fecha_completada_ref")),
            "estado": a.get("estado"),
            "creado_por": a.get("creado_por"),
            "fecha_creacion": _as_text(a.get("fecha_creacion_ref")),
        }
        for a in acciones
    ]


def _url_de_imagen(img, reclamo_id):
    # Si está en R2: presigned URL temporal (carga directo en <img>,
    # ya autorizada; este detalle ya validó acceso al reclamo).
    sk = img.get("storage_key")
    if sk and storage.is_configured():
        try:
            return storage.generate_presigned_url(
                sk, expires=3600,
                content_type=img.get("content_type")
            )
        except Exception:
            pass
    # Fallback (BYTEA o R2 no disponible): endpoint protegido.
    return f"/reclamos/{reclamo_id}/imagenes/{img.get('id')}"


def _imagenes_del_reclamo(cur, reclamo_id) -> list:
    imagenes_columns = _get_table_columns(cur, "reclamo_imagenes")
    if not imagenes_columns:
        return []
    fecha_expr = "fecha" if "fecha" in imagenes_columns else (
        "fecha_subida" if "fecha_subida" in imagenes_columns else "NULL"
    )
    tipo_expr = "tipo" if "tipo" in imagenes_columns else "NULL"
    sk_expr = "storage_key" if "storage_key" in imagenes_columns else "NULL"
    cur.execute(f"""
        SELECT id, filename, content_type, descripcion, subido_por,
               {fecha_expr} AS fecha_ref,
               {tipo_expr} AS tipo_ref,
               {sk_expr} AS storage_key
        FROM reclamo_imagenes WHERE reclamo_id = %s
        ORDER BY id ASC
    """, (reclamo_id,))
    imagenes = cur.fetchall()
    return [
        {
            "id": img.get("id"),
            "filename": img.get("filename"),
            "content_type": img.get("content_type"),
            "descripcion": img.get("descripcion"),
            "subido_por": img.get("subido_por"),
            "fecha": _as_text(img.get("fecha_ref")),
            "fecha_subida": _as_text(img.get("fecha_ref")),
            "tipo": img.get("tipo_ref") or "ImagenesRegistro",
            "url": _url_de_imagen(img, reclamo_id),
            "size_preview": "thumbnail"
        }
        for img in imagenes
    ]


def _leer_detalle_de_reclamo(cur, reclamo_id, user, include_images, include_seguimientos, include_acciones) -> dict:
    cur.execute("""
        SELECT
            r.*,
            CASE
                WHEN r.id_proyecto IS NULL AND r.tipo_origen = 'interno' THEN 'Armacero'
                WHEN r.id_proyecto IS NULL THEN 'Obra eliminada'
                ELSE COALESCE(ao.nombre, p.nombre_proyecto, 'Obra eliminada')
            END AS nombre_proyecto,
            p.nombre_proyecto AS nombre_proyecto_lookup,
            ar.nombre AS area_nombre,
            ar.tiene_revision AS area_tiene_revision,
            ar.tiene_revision_interno AS area_tiene_revision_interno
        FROM reclamos r
        LEFT JOIN proyectos p ON r.id_proyecto = p.id_proyecto
        LEFT JOIN asa_obras ao ON ao.asa_job_id = p.asa_job_id
        LEFT JOIN areas ar ON ar.id = r.area_id
        WHERE r.id = %s
    """, (reclamo_id,))
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Reclamo no encontrado")

    # H2: validar ownership para roles con scope restringido (cierra IDOR)
    if not _puede_ver_reclamo(row, user, cur):
        raise HTTPException(status_code=403, detail="No tiene permiso para ver este reclamo")

    response = _ficha_de_reclamo(row)
    response["seguimientos"] = _seguimientos_del_reclamo(cur, reclamo_id) if include_seguimientos else []
    response["acciones"] = _acciones_del_reclamo(cur, reclamo_id) if include_acciones else []
    response["imagenes"] = _imagenes_del_reclamo(cur, reclamo_id) if include_images else []
    return response


@router.get("/reclamos/{reclamo_id}")
def get_reclamo_optimizado(
    reclamo_id: int,
    user=Depends(get_current_user),
    include_images: bool = Query(True, description="Incluir imágenes (payload grande)"),
    include_seguimientos: bool = Query(True, description="Incluir seguimientos"),
    include_acciones: bool = Query(True, description="Incluir acciones")
):
    """Obtener detalle de un reclamo optimizado con cache y queries eficientes."""

    role = user.get("role", "")

    # Cache solo para roles globales (admin/admin_calidad ven todo sin restricción).
    # Los demás (usc/externo/miembro/jefe_servicio) tienen scope restringido por
    # propiedad o por área — no cachear para evitar que lean reclamos ajenos.
    use_cache = role in ("admin", "admin_calidad")
    cache_key = _get_cache_key(reclamo_id, include_images, include_seguimientos, include_acciones)

    if use_cache:
        cached = _cache.get(cache_key)
        if cached is not None:
            return cached

    try:
        with get_conn() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                response = _leer_detalle_de_reclamo(cur, reclamo_id, user, include_images, include_seguimientos, include_acciones)

        if use_cache:
            _set_cache(cache_key, response)
        return response
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error cargando detalle del reclamo: {exc}")


# ----- PATCH /reclamos/{id}: la ruta y sus pasos -----------------------------------------
# La ruta (`actualizar_reclamo`) sólo ordena los pasos; cada paso es una función chica que
# dice qué hace. Los pasos que tocan la base reciben el cursor de la ruta (una sola
# transacción), y los que arman el UPDATE escriben en `_Cambios`.

CAMPOS_ACTUALIZABLES = (
    "id_proyecto", "titulo", "descripcion", "prioridad", "tipo_reclamo",
    "categoria_ishikawa",
    "sub_causa", "cod_causa", "responsable", "aplica",
    "detectado_por", "fecha_deteccion", "fecha_analisis",
    "analista", "area_aplica", "explicacion_causa",
    "accion_correctiva", "accion_preventiva", "resolucion", "observaciones",
    "id_calidad", "respuesta_texto", "validacion_resultado",
    "validacion_observaciones", "kilos_mal_fabricados", "tiempo_respuesta",
    "tiempo_respuesta_unidad", "tiempo_respuesta_actualizado_por",
    "tiempo_respuesta_fecha_actualizacion", "asignado_a",
    "cubicador_asignado", "anio_calidad", "numero_calidad",
    "metodo_rca", "cinco_por_que",
)
# Fields where empty string should be stored as NULL
CAMPOS_VACIO_ES_NULL = {"id_proyecto", "id_calidad", "sub_causa", "cod_causa", "responsable",
                        "detectado_por", "fecha_deteccion", "fecha_analisis",
                        "analista", "area_aplica", "explicacion_causa",
                        "accion_correctiva", "accion_preventiva", "resolucion", "observaciones",
                        "respuesta_texto", "validacion_resultado", "validacion_observaciones",
                        "tiempo_respuesta_unidad", "tiempo_respuesta_actualizado_por",
                        "tiempo_respuesta_fecha_actualizacion", "asignado_a", "cubicador_asignado"}
# Una TUPLA y no un set: se recorre para escribir el UPDATE, y un set sale en el orden que
# le toque a la semilla de hash del proceso (la misma petición daba otro SQL cada vez).
CAMPOS_ISHIKAWA = ("categoria_ishikawa", "sub_causa", "cod_causa", "explicacion_causa")
CAMPOS_DE_VALIDACION = {"validacion_resultado", "validacion_observaciones"}
ROLES_CALIDAD = ("admin", "admin_calidad")


class _Cambios:
    """Las columnas que el PATCH va a escribir, cada una con SUS valores: pares
    (expresión, valores). Hay expresiones sin parámetro (`x = NULL`) y con `::jsonb`, así que
    la cláusula y los parámetros no se alinean uno a uno; guardados en pares, sacar una
    columna saca también su valor, haya lo que haya antes. `sets` y `params` se arman de los
    pares al escribir el UPDATE."""

    def __init__(self, ahora):
        self._pares = [("fecha_actualizacion = %s", (ahora,))]

    @property
    def sets(self) -> list:
        return [e for e, _ in self._pares]

    @property
    def params(self) -> list:
        return [v for _, vals in self._pares for v in vals]

    def tiene(self, col: str) -> bool:
        return any(s.startswith(f"{col} =") or s == f"{col} = NULL" for s in self.sets)

    def con_valor(self, expresion: str, valor):
        self._pares.append((expresion, (valor,)))

    def en_null(self, expresion: str):
        self._pares.append((expresion, ()))

    def en_null_si_falta(self, col: str):
        if not self.tiene(col):
            self.en_null(f"{col} = NULL")

    def con_valor_si_falta(self, col: str, valor):
        if not self.tiene(col):
            self.con_valor(f"{col} = %s", valor)

    def quitar(self, col: str):
        """Saca la primera escritura de `col`, con sus valores."""
        i = next((k for k, (e, _) in enumerate(self._pares) if e.startswith(col + " =")), None)
        if i is not None:
            self._pares.pop(i)

    def campos(self):
        return [s.split(" =")[0] for s in self.sets if s != "fecha_actualizacion = %s"]


def area_tiene_matriz_ishikawa(cur, area_id) -> bool:
    """Si el área tiene matriz Ishikawa usable (al menos una sub-causa activa). Sin área
    rige la matriz general (ISHIKAWA_SUBCAUSAS), así que también hay matriz."""
    if not area_id:
        return True
    cur.execute("""
        SELECT EXISTS (SELECT 1 FROM area_rca_categorias k
                       JOIN area_rca_subcausas s ON s.categoria_id = k.id AND s.activo = TRUE
                       WHERE k.area_id = %s)
    """, (area_id,))
    return bool(cur.fetchone()[0])


def _exigir_ishikawa_si_hay_matriz(cur, body, rec):
    """5 Por Qué es el método de respaldo: sólo se ofrece cuando el área del reclamo no
    tiene matriz Ishikawa (usuario 02-dic). Con matriz, el análisis va por Ishikawa,
    que es lo que permite tabular las causas."""
    if body.metodo_rca != "5_por_que":
        return
    area = body.area_id if "area_id" in body.__fields_set__ and body.area_id else rec.get("area_id")
    if area_tiene_matriz_ishikawa(cur, area):
        raise HTTPException(status_code=400, detail="Esta área tiene matriz Ishikawa: el análisis se hace con Ishikawa. 5 Por Qué sólo se usa en áreas sin matriz.")


def _validar_valores_de_actualizacion(body):
    """Los valores de catálogo que vienen en el PATCH tienen que ser de la lista."""
    revisiones = (
        (body.estado, ESTADOS_RECLAMO, f"Estado inválido. Válidos: {list(ESTADOS_RECLAMO)}"),
        (body.prioridad, PRIORIDADES, f"Prioridad inválida. Válidas: {list(PRIORIDADES)}"),
        (body.categoria_ishikawa, CATEGORIAS_ISHIKAWA, f"Categoría inválida. Válidas: {list(CATEGORIAS_ISHIKAWA)}"),
        (body.tipo_reclamo, TIPOS_RECLAMO, f"Tipo inválido. Válidos: {list(TIPOS_RECLAMO)}"),
        (body.aplica, APLICA_VALUES, f"Aplica inválido. Válidos: {list(APLICA_VALUES)}"),
        (body.validacion_resultado, VALIDACION_RESULTADOS, f"Resultado validación inválido. Válidos: {list(VALIDACION_RESULTADOS)}"),
        (body.tiempo_respuesta_unidad, ("minutos", "horas", "dias"), "Unidad de tiempo inválida. Válidas: ['minutos', 'horas', 'dias']"),
    )
    for valor, validos, mensaje in revisiones:
        if valor and valor not in validos:
            raise HTTPException(status_code=400, detail=mensaje)


def _adoptar_obra_del_job(cur, body, email):
    """Si vino el job del espejo de aSa y no el id de obra, la obra se adopta sola."""
    if body.asa_job_id and "id_proyecto" not in body.__fields_set__:
        from .programacion import adoptar_obra
        body.id_proyecto = adoptar_obra(cur, body.asa_job_id, email)
        body.__fields_set__.add("id_proyecto")


def _exigir_permiso_usc(rec, email, estado_anterior, enviados):
    if not _es_propietario_usc(rec, email):
        raise HTTPException(status_code=403, detail="Solo puede editar reclamos propios")
    if enviados and estado_anterior != "abierto":
        raise HTTPException(status_code=403, detail="No puede editar el reclamo cuando ya está en análisis o etapas posteriores")
    blocked = enviados & ANALISIS_FIELDS
    if blocked:
        raise HTTPException(status_code=403, detail=f"No tiene permiso para editar campos de análisis: {', '.join(blocked)}")


def _exigir_permiso_cubicador(rec, email, estado_anterior, enviados):
    if not _es_propietario_cubicador(rec, email):
        raise HTTPException(status_code=403, detail="Solo puede editar reclamos propios")
    if enviados and _estado_bloquea_edicion_analisis(estado_anterior):
        raise HTTPException(status_code=403, detail="No puede editar el reclamo luego de enviar a validación")
    blocked = enviados & REGISTRO_FIELDS
    if blocked:
        raise HTTPException(status_code=403, detail=f"No tiene permiso para editar campos de registro: {', '.join(blocked)}")


def _exigir_permiso_de_edicion(role, rec, email, estado_anterior, enviados):
    """Filtra los campos según el rol (admin sin restricción)."""
    if role in ROLES_CALIDAD:
        return
    if role == "usc":
        _exigir_permiso_usc(rec, email, estado_anterior, enviados)
    elif role in ("externo", "miembro", "jefe_servicio"):
        _exigir_permiso_cubicador(rec, email, estado_anterior, enviados)
    else:
        raise HTTPException(status_code=403, detail="No tiene permiso para editar reclamos")


def _exigir_obra_en_envio(body, tipo_origen, id_proyecto_guardado, destino):
    """5L.11.6: un reclamo EXTERNO no puede avanzar sin obra asignada.
    Cierra el agujero que dejaba reclamos huérfanos (sin id_proyecto)
    llegando a validación. La obra puede venir en este PATCH o ya estar
    guardada. Internos NO requieren obra (cliente = Armacero)."""
    if tipo_origen != "externo":
        return
    obra = body.id_proyecto if ("id_proyecto" in body.__fields_set__) else id_proyecto_guardado
    if not (obra and str(obra).strip()):
        raise HTTPException(status_code=400, detail=f"Debe asignar una obra al reclamo antes de enviar a {destino}")


def _exigir_analisis_completo_para_enviar(cur, reclamo_id, body, aplica_actual, respuesta_actual):
    """FASE C — el destino del primer envío lo decide el BACKEND según el flag
    tiene_revision del área del reclamo, NO la heurística del front:
     - área con revisión  → en_revision (paso previo del Jefe de Servicio)
     - área sin revisión  → validacion (directo a Calidad)
    Esto reemplaza el "es Cubicación por el texto" y no se puede falsear desde el cliente.
    Luego exige obra, aplica, explicación y al menos una acción."""
    destino, tipo_origen, id_proyecto = _fijar_destino_del_primer_envio(cur, reclamo_id, body)
    _exigir_obra_en_envio(body, tipo_origen, id_proyecto, destino)
    _exigir_respuesta_y_acciones(cur, reclamo_id, body, aplica_actual, respuesta_actual, destino)


def _fijar_destino_del_primer_envio(cur, reclamo_id, body):
    """Pone en body.estado el destino que corresponde al área del reclamo. Devuelve
    (destino legible, tipo_origen, id_proyecto guardado)."""
    cur.execute("SELECT area_id, tipo_origen, id_proyecto FROM reclamos WHERE id = %s", (reclamo_id,))
    _arow = cur.fetchone()
    _area_id_rec = _arow[0] if _arow else None
    _tipo_origen_rec = (_arow[1] if _arow else None) or "externo"
    _id_proyecto_rec = _arow[2] if _arow else None
    body.estado = "en_revision" if _area_tiene_revision(cur, _area_id_rec, _tipo_origen_rec) else "validacion"
    destino = "revisión" if body.estado == "en_revision" else "validación"
    return destino, _tipo_origen_rec, _id_proyecto_rec


def _exigir_respuesta_y_acciones(cur, reclamo_id, body, aplica_actual, respuesta_actual, destino):
    aplica_efectiva = body.aplica if body.aplica is not None else aplica_actual
    if aplica_efectiva not in ("si", "no"):
        raise HTTPException(status_code=400, detail=f"Debe marcar si el reclamo aplica o no aplica antes de enviar a {destino}")

    respuesta_efectiva = body.respuesta_texto if body.respuesta_texto is not None else respuesta_actual
    if not (respuesta_efectiva and str(respuesta_efectiva).strip()):
        raise HTTPException(status_code=400, detail=f"Debe ingresar la explicación/justificación antes de enviar a {destino}")

    cur.execute("SELECT COUNT(*) FROM reclamo_acciones WHERE reclamo_id = %s", (reclamo_id,))
    acciones_count = int(cur.fetchone()[0] or 0)
    if acciones_count <= 0:
        raise HTTPException(status_code=400, detail=f"Debe registrar al menos una acción antes de enviar a {destino}")


def _campo_se_omite(field, body, role, es_rechazo, cambia_aplica_a_no):
    if field not in body.__fields_set__:
        return True  # no vino en la petición → no se toca
    if es_rechazo and field in CAMPOS_DE_VALIDACION:
        return True  # PA.5: estos se ponen a NULL abajo
    if cambia_aplica_a_no and field in CAMPOS_ISHIKAWA:
        return True  # se nulificarán abajo por la transición a "no aplica"
    # anio_calidad solo editable por admin/admin_calidad
    return field == "anio_calidad" and role not in ROLES_CALIDAD


def _agregar_campos_enviados(body, role, cambios, es_rechazo, cambia_aplica_a_no):
    """PATCH NO DESTRUCTIVO: solo se escriben los campos que vinieron en el JSON
    (body.__fields_set__). Un campo ausente NUNCA se toca. Esto evita que el
    formulario, al reenviar campos vacíos, borre datos que el usuario no editó."""
    for field in CAMPOS_ACTUALIZABLES:
        if _campo_se_omite(field, body, role, es_rechazo, cambia_aplica_a_no):
            continue
        val = getattr(body, field)
        # cinco_por_que es JSONB: serializar lista → string JSON para psycopg
        if field == "cinco_por_que":
            cambios.con_valor(f"{field} = %s::jsonb", json.dumps(val) if val is not None else None)
            continue
        # "" → NULL solo para campos nullable enviados explícitamente vacíos
        cambios.con_valor(f"{field} = %s", val if (val != "" or field not in CAMPOS_VACIO_ES_NULL) else None)


def _proteger_causa_sin_reemplazo(body, cambios):
    """LA CAUSA NO SE BORRA SIN REEMPLAZO (bug del reclamo 51, 22-sep). El front
    mandaba categoria/sub/cod en null cada vez que el metodo era 5 Por Que,
    asi que una respuesta posterior borraba la causa ya clasificada aunque
    nadie la tocara. El front ya no lo hace; esta guarda es la de fondo,
    porque el dato lo protege quien lo escribe: poner la causa en NULL solo
    se acepta cuando la peticion trae un 5 Por Que CON contenido, que es su
    reemplazo legitimo. (La transicion a "no aplica" si la nulifica, mas
    abajo y a proposito.)"""
    _pq = body.cinco_por_que if "cinco_por_que" in body.__fields_set__ else None
    if _pq:
        return
    for _f in ("categoria_ishikawa", "sub_causa", "cod_causa"):
        if _f in body.__fields_set__ and getattr(body, _f) in (None, ""):
            cambios.quitar(_f)


def _responsable_enviado(body):
    """(correo, nombre) tal como vinieron en el PATCH; None si ese campo no vino."""
    _em = (body.cubicador_asignado or "").strip() \
        if "cubicador_asignado" in body.__fields_set__ else None
    _nom = (body.responsable or "").strip() \
        if "responsable" in body.__fields_set__ else None
    return _em, _nom


def _completar_par_del_responsable(cur, body, cambios):
    """EL CORREO Y EL NOMBRE DEL RESPONSABLE VIAJAN JUNTOS. Se filtra por el correo
    (`cubicador_asignado`) y se muestra el nombre (`responsable`): si un PATCH
    toca uno solo, el reclamo queda diciendo una cosa y filtrándose por otra.
    Pasó con el 2026-046 y el 2026-066 —«Gerardo Mendoza» en pantalla, Jose
    Rodriguez en el filtro— y se arregla acá, no en el filtro: el filtro no tiene
    por qué saber que el dato puede estar partido."""
    _toca_resp = ("responsable" in body.__fields_set__
                  or "cubicador_asignado" in body.__fields_set__)
    if not _toca_resp:
        return
    _em, _nom = _responsable_enviado(body)
    _em2, _nom2 = _mismo_responsable(cur, nombre=_nom or None, email=_em or None)
    # Sólo se AGREGA la columna que falta. La que vino en el cuerpo se
    # respeta tal cual: `sets` y `params` no están alineados uno a uno
    # —hay sets con `::jsonb` y sets sin parámetro— y reescribir por índice
    # es la clase de arreglo que corrompe el UPDATE de al lado.
    if _em2:
        cambios.con_valor_si_falta("cubicador_asignado", _em2)
    if _nom2:
        cambios.con_valor_si_falta("responsable", _nom2)


def _reasignar_area_por_responsable(cur, body, cambios, rec) -> bool:
    """Si en esta petición cambió el responsable, recalcular el area_id
    (el área SIEMPRE se infiere del responsable, nunca se elige aparte).
    Devuelve True si el cambio movió el área (5L.4)."""
    if "cubicador_asignado" not in body.__fields_set__ and "asignado_a" not in body.__fields_set__:
        return False
    _nuevo_resp = None
    if "cubicador_asignado" in body.__fields_set__ and body.cubicador_asignado:
        _nuevo_resp = body.cubicador_asignado
    elif "asignado_a" in body.__fields_set__ and body.asignado_a:
        _nuevo_resp = body.asignado_a
    _nuevo_area = _area_id_de_usuario(cur, _nuevo_resp) if _nuevo_resp else None
    if _nuevo_area is None or cambios.tiene("area_id"):
        return False
    cambios.con_valor("area_id = %s", _nuevo_area)
    return _nuevo_area != rec.get("area_id")


def _reasignar_area_de_interno(cur, body, cambios, rec, role) -> bool:
    """INTERNO: el admin reasigna por ÁREA (no por usuario). Si vino area_id
    y el reclamo es interno, se actualiza el área y se recalcula el Jefe
    de Servicio responsable (cubicador_asignado + responsable). area_id no
    está en 'updatable' a propósito: solo se toca por esta vía controlada.
    Devuelve True si el área cambió de valor (5L.4: mismo criterio para internos)."""
    if not ("area_id" in body.__fields_set__ and body.area_id and rec.get("tipo_origen") == "interno"):
        return False
    if role not in ROLES_CALIDAD:
        raise HTTPException(status_code=403, detail="Solo Calidad puede reasignar el área de un reclamo interno")
    _nueva_area = body.area_id
    cambio = _nueva_area != rec.get("area_id")
    _jefe = _responsable_area(cur, _nueva_area)  # 5L.14: fallback a Jefa de Calidad
    cambios.con_valor_si_falta("area_id", _nueva_area)
    cambios.con_valor_si_falta("cubicador_asignado", _jefe)
    cambios.con_valor_si_falta("responsable", _jefe)
    return cambio


def _marcar_respuesta(cur, reclamo_id, body, cambios, role, email, ahora):
    """Auto-set respuesta metadata when respuesta_texto is provided."""
    if not (body.respuesta_texto and body.respuesta_texto.strip()):
        return
    cambios.con_valor("respuesta_fecha = %s", ahora)
    quien = email
    # Admin/admin_calidad: attribute response to cubicador_asignado if set
    if role in ROLES_CALIDAD:
        # Use cubicador_asignado from body (if just assigned) or from existing reclamo
        cub_email = body.cubicador_asignado
        if not cub_email:
            cur.execute("SELECT cubicador_asignado FROM reclamos WHERE id = %s", (reclamo_id,))
            cub_row = cur.fetchone()
            cub_email = cub_row[0] if cub_row and cub_row[0] else None
        quien = cub_email or email
    cambios.con_valor("respuesta_por = %s", quien)


def _marcar_validacion(body, cambios, email, ahora, es_rechazo, estado_anterior):
    """Auto-set validacion metadata when validacion_resultado is provided
    (skip if rechazado — PA.5 will clear these fields below)."""
    if not (body.validacion_resultado and body.validacion_resultado.strip() and not es_rechazo):
        return
    cambios.con_valor("validacion_fecha = %s", ahora)
    cambios.con_valor("validacion_por = %s", email)
    # Auto-transition: validation approved/corrected → estado "cerrado"
    if body.validacion_resultado in ("aprobado", "corregido") and estado_anterior != "cerrado":
        body.estado = "cerrado"


def _reabrir_si_rechazo(body, cambios, es_rechazo, estado_anterior):
    """PA.5 — Auto-reopen on rejection: revert to en_analisis so cubicador can fix."""
    if not (es_rechazo and estado_anterior != "en_analisis"):
        return
    body.estado = "en_analisis"
    # Override: store rejection info temporarily for the seguimiento,
    # but clear the fields in DB so cubicador sees a clean slate
    cambios.en_null("validacion_resultado = NULL")
    cambios.en_null("validacion_observaciones = NULL")
    cambios.en_null("validacion_fecha = NULL")
    cambios.en_null("validacion_por = NULL")
    cambios.en_null("fecha_cierre = NULL")


def _aplicar_cambio_de_estado(body, cambios, estado_anterior, ahora) -> bool:
    """Si el estado cambió, lo escribe junto con la fecha de cierre y la validación.
    Devuelve si cambió."""
    if not (body.estado and body.estado != estado_anterior):
        return False
    cambios.con_valor("estado = %s", body.estado)
    # If closing/validating, set fecha_cierre (unless already set)
    if body.estado in ("cerrado", "rechazado"):
        cambios.con_valor_si_falta("fecha_cierre", ahora)
    # If reopening, clear fecha_cierre and validacion metadata
    elif estado_anterior in ("cerrado", "rechazado"):
        cambios.en_null_si_falta("fecha_cierre")
        cambios.en_null_si_falta("validacion_fecha")
        cambios.en_null_si_falta("validacion_por")
    return True


def _fijar_fecha_fin_de_analisis(body, cambios, estado_anterior):
    """FECHA FIN DE ANÁLISIS, automática: se cierra con la fecha de hoy cuando el
    analista envía a revisión/validación y se borra si el reclamo le vuelve.
    Ya no viene del formulario (se sacó de `updatable`), así que nunca pisa lo
    que escriba el usuario: no hay nada que pisar."""
    _ffa = fecha_fin_analisis_automatica(estado_anterior, body.estado)
    if _ffa == "poner":
        cambios.con_valor("fecha_fin_analisis = %s", _hoy_chile())
    elif _ffa == "borrar":
        cambios.en_null("fecha_fin_analisis = NULL")


def _comentario_de_cambio_de_estado(body, estado_anterior) -> str:
    comment = f"Estado cambiado: {ESTADO_LABELS.get(estado_anterior, estado_anterior)} → {ESTADO_LABELS.get(body.estado, body.estado)}"
    # Include rejection observations in timeline
    if body.validacion_resultado == "rechazado" and body.validacion_observaciones:
        comment += f" — Motivo rechazo: {body.validacion_observaciones}"
    transiciones = (
        # Devolución desde revisión (Jefe de Servicio → cubicador)
        ("en_revision", "en_analisis", body.revision_observaciones, "Devuelto por revisión"),
        # Aprobación desde revisión con explicación del Jefe de Servicio
        ("en_revision", "validacion", body.revision_observaciones, "Revisión aprobada"),
        # Devolución desde validación (Calidad → revisión del Jefe de Servicio)
        ("validacion", "en_revision", body.revision_observaciones, "Devuelto por Calidad"),
        # Aprobación en validación con explicación de Calidad (cierra el reclamo)
        ("validacion", "cerrado", body.validacion_observaciones, "Validación aprobada"),
    )
    for desde, hacia, texto, etiqueta in transiciones:
        if estado_anterior == desde and body.estado == hacia and texto:
            comment += f" — {etiqueta}: {texto}"
    return comment


def _escribir_actualizacion(cur, reclamo_id, body, user, rec, estado_anterior, aplica_actual, respuesta_actual, ahora):
    """Todos los pasos del PATCH dentro de la transacción. Devuelve
    (cambios, estado_cambio, es_rechazo, area_cambio_por_responsable)."""
    email = user.get("email", "unknown")
    role = user.get("role", "usc")
    _adoptar_obra_del_job(cur, body, email)
    enviados = {f for f in body.__fields_set__ if getattr(body, f) is not None}
    _exigir_permiso_de_edicion(role, rec, email, estado_anterior, enviados)
    _exigir_ishikawa_si_hay_matriz(cur, body, rec)

    # Validaciones de completitud del análisis: aplican al PRIMER envío hacia
    # adelante (desde abierto/en_analisis), sea a en_revision (Flujo A) o a
    # validacion (Flujo B). Cuando un reclamo en revisión es APROBADO por el Jefe
    # de Servicio (en_revision → validacion), NO se re-exige: ya se validó al enviar.
    if estado_anterior in ("abierto", "en_analisis") and body.estado in ("en_revision", "validacion"):
        _exigir_analisis_completo_para_enviar(cur, reclamo_id, body, aplica_actual, respuesta_actual)

    return _armar_y_escribir_cambios(cur, reclamo_id, body, user, rec, estado_anterior, aplica_actual, ahora)


def _armar_y_escribir_cambios(cur, reclamo_id, body, user, rec, estado_anterior, aplica_actual, ahora):
    email = user.get("email", "unknown")
    role = user.get("role", "usc")
    cambios = _Cambios(ahora)
    # Detect rejection early so the updatable loop can skip validation fields
    es_rechazo = body.validacion_resultado == "rechazado"
    # ¿El usuario está cambiando 'aplica' a "no" en ESTA petición?
    # Solo en ese caso se borra el Ishikawa (acción explícita). Si 'aplica' no
    # vino en el JSON, no se evalúa: nunca se borra como efecto colateral.
    cambia_aplica_a_no = (
        "aplica" in body.__fields_set__
        and body.aplica == "no"
        and aplica_actual != "no"
    )
    _agregar_campos_enviados(body, role, cambios, es_rechazo, cambia_aplica_a_no)
    _proteger_causa_sin_reemplazo(body, cambios)
    # Borrado de Ishikawa solo en la transición explícita a "no aplica"
    if cambia_aplica_a_no:
        for ishikawa_field in CAMPOS_ISHIKAWA:
            cambios.en_null_si_falta(ishikawa_field)

    # 5L.4: el Ishikawa responde al ÁREA. Si el área CAMBIA de valor, la causa
    # raíz elegida ya no pertenece a la matriz vigente → se limpia (y se avisa).
    # Si el área se mantiene, el Ishikawa NO se toca (antes se perdía siempre).
    _completar_par_del_responsable(cur, body, cambios)
    area_cambio = _reasignar_area_por_responsable(cur, body, cambios, rec)
    area_cambio = _reasignar_area_de_interno(cur, body, cambios, rec, role) or area_cambio
    # 5L.4: limpiar Ishikawa si el área cambió (por responsable en externos, o
    # por reasignación directa en internos) y el usuario no envió causa nueva.
    if area_cambio:
        for ishikawa_field in CAMPOS_ISHIKAWA:
            cambios.en_null_si_falta(ishikawa_field)

    _marcar_respuesta(cur, reclamo_id, body, cambios, role, email, ahora)
    _marcar_validacion(body, cambios, email, ahora, es_rechazo, estado_anterior)
    _reabrir_si_rechazo(body, cambios, es_rechazo, estado_anterior)
    estado_cambio = _aplicar_cambio_de_estado(body, cambios, estado_anterior, ahora)
    _fijar_fecha_fin_de_analisis(body, cambios, estado_anterior)

    cur.execute(f"UPDATE reclamos SET {', '.join(cambios.sets)} WHERE id = %s",
                cambios.params + [reclamo_id])

    # Auto-create seguimiento for state change
    if estado_cambio:
        cur.execute("""
            INSERT INTO reclamo_seguimientos (reclamo_id, usuario, comentario, estado_anterior, estado_nuevo, fecha)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (reclamo_id, email, _comentario_de_cambio_de_estado(body, estado_anterior), estado_anterior, body.estado, ahora))
    return cambios, estado_cambio, es_rechazo, area_cambio


def _tipo_de_aviso_de_estado(estado, es_rechazo) -> str:
    if estado == "cerrado":
        return "reclamo_cerrado"
    if estado == "en_analisis" and es_rechazo:
        return "reclamo_reabierto"
    return {"en_revision": "enviado_a_revision", "validacion": "enviado_a_validacion"}.get(estado, "cambio_estado")


def _avisar_cambio_de_estado(reclamo_id, body, email, es_rechazo):
    """Notificación por cambio de estado."""
    with get_conn() as conn2:
        with conn2.cursor() as cur2:
            cur2.execute("SELECT correlativo, titulo, creado_por, asignado_a, cubicador_asignado FROM reclamos WHERE id = %s", (reclamo_id,))
            rinfo = cur2.fetchone()
    corr = rinfo[0] if rinfo else f"#{reclamo_id}"
    titulo_rec = rinfo[1] if rinfo else ""
    creado_por = rinfo[2] if rinfo else ""
    asignado_a_rec = rinfo[3] if rinfo else ""
    cub_asignado = rinfo[4] if rinfo else ""
    extras = [e for e in [creado_por, asignado_a_rec, cub_asignado] if e and e != email]

    estado_label = ESTADO_LABELS.get(body.estado, body.estado)
    msg = f"{corr}: {titulo_rec} — estado → {estado_label}"
    if body.estado == "en_analisis" and es_rechazo:
        msg += " (rechazado)"
    crear_notificacion(_tipo_de_aviso_de_estado(body.estado, es_rechazo), reclamo_id, msg, destinatarios_extra=extras)


def _avisar_asignacion(reclamo_id, body):
    """Notificación por asignación."""
    with get_conn() as conn3:
        with conn3.cursor() as cur3:
            cur3.execute("SELECT correlativo, titulo FROM reclamos WHERE id = %s", (reclamo_id,))
            ri = cur3.fetchone()
    corr2 = ri[0] if ri else f"#{reclamo_id}"
    titulo2 = ri[1] if ri else ""
    crear_notificacion(
        "reclamo_asignado", reclamo_id,
        f"{corr2}: {titulo2} — asignado a {body.cubicador_asignado}",
        destinatarios_extra=[body.cubicador_asignado]
    )


@router.patch("/reclamos/{reclamo_id}")
def actualizar_reclamo(reclamo_id: int, body: ReclamoUpdate, user=Depends(get_current_user)):
    """Actualizar campos de un reclamo. Si cambia estado, crea seguimiento automático."""
    email = user.get("email", "unknown")
    role = user.get("role", "usc")
    now = datetime.now(timezone.utc).isoformat()

    if role == "cliente":
        raise HTTPException(status_code=403, detail="No tiene permiso para editar reclamos")
    _validar_valores_de_actualizacion(body)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, estado, creado_por, asignado_a, cubicador_asignado, respuesta_por, aplica, respuesta_texto, tipo_origen, area_id
                FROM reclamos WHERE id = %s
                """,
                (reclamo_id,),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Reclamo no encontrado")
            estado_anterior = row[1]
            rec = {"creado_por": row[2], "asignado_a": row[3], "cubicador_asignado": row[4], "respuesta_por": row[5], "tipo_origen": row[8], "area_id": row[9]}
            cambios, estado_changed, is_rejection, area_cambio = _escribir_actualizacion(
                cur, reclamo_id, body, user, rec, estado_anterior, row[6], row[7], now)

    _invalidate_reclamo_cache(reclamo_id)
    audit(email, "actualizar_reclamo", f"campos: {', '.join(cambios.campos())}", "reclamo", str(reclamo_id))

    try:
        if estado_changed:
            _avisar_cambio_de_estado(reclamo_id, body, email, is_rejection)
        if body.cubicador_asignado and body.cubicador_asignado != rec.get("cubicador_asignado"):
            _avisar_asignacion(reclamo_id, body)
    except Exception:
        pass  # No bloquear actualización por error en notificaciones

    return {"ok": True, "id": reclamo_id, "ishikawa_limpiado_por_area": area_cambio}


@router.delete("/reclamos/{reclamo_id}")
def eliminar_reclamo(reclamo_id: int, user=Depends(get_current_user)):
    """Eliminar un reclamo y todos sus datos asociados."""
    email = user.get("email", "unknown")
    role = user.get("role", "usc")

    if role not in ("admin", "admin_calidad", "usc"):
        raise HTTPException(status_code=403, detail="No tiene permiso para eliminar reclamos")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, titulo, creado_por, asignado_a FROM reclamos WHERE id = %s", (reclamo_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Reclamo no encontrado")
            titulo = row[1]

            if role == "usc":
                rec = {"creado_por": row[2], "asignado_a": row[3]}
                if not _es_propietario_usc(rec, email):
                    raise HTTPException(status_code=403, detail="Solo puede eliminar reclamos propios")

            cur.execute("DELETE FROM reclamo_imagenes WHERE reclamo_id = %s", (reclamo_id,))
            cur.execute("DELETE FROM reclamo_acciones WHERE reclamo_id = %s", (reclamo_id,))
            cur.execute("DELETE FROM reclamo_seguimientos WHERE reclamo_id = %s", (reclamo_id,))
            cur.execute("DELETE FROM reclamos WHERE id = %s", (reclamo_id,))

            _invalidate_reclamo_cache(reclamo_id)
    audit(email, "eliminar_reclamo", titulo, "reclamo", str(reclamo_id))
    return {"ok": True, "id": reclamo_id}


# ========================= SEGUIMIENTOS =========================

def _aplicar_estado_de_seguimiento(cur, reclamo_id, estado_nuevo, estado_anterior, now):
    """Update reclamo if state changed; si no, sólo toca la fecha de actualización."""
    if not estado_nuevo:
        cur.execute("UPDATE reclamos SET fecha_actualizacion = %s WHERE id = %s", (now, reclamo_id))
        return
    sets = ["estado = %s", "fecha_actualizacion = %s"]
    params = [estado_nuevo, now]
    if estado_nuevo in ("cerrado", "rechazado"):
        sets.append("fecha_cierre = %s")
        params.append(now)
    elif estado_anterior in ("cerrado", "rechazado"):
        sets.append("fecha_cierre = NULL")
    params.append(reclamo_id)
    cur.execute(f"UPDATE reclamos SET {', '.join(sets)} WHERE id = %s", params)


@router.post("/reclamos/{reclamo_id}/seguimientos")
def crear_seguimiento(reclamo_id: int, body: SeguimientoCreate, user=Depends(get_current_user)):
    """Agregar un seguimiento (comentario) a un reclamo. Opcionalmente cambia estado."""
    email = user.get("email", "unknown")
    role = user.get("role", "usc")
    now = datetime.now(timezone.utc).isoformat()

    if role == "cliente":
        raise HTTPException(status_code=403, detail="No tiene permiso para agregar seguimientos")

    if body.estado_nuevo and body.estado_nuevo not in ESTADOS_RECLAMO:
        raise HTTPException(status_code=400, detail=f"Estado inválido. Válidos: {list(ESTADOS_RECLAMO)}")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, estado FROM reclamos WHERE id = %s", (reclamo_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Reclamo no encontrado")
            estado_anterior = row[1]

            estado_nuevo = body.estado_nuevo
            if estado_nuevo and estado_nuevo == estado_anterior:
                estado_nuevo = None  # no real change

            cur.execute("""
                INSERT INTO reclamo_seguimientos (reclamo_id, usuario, comentario, estado_anterior, estado_nuevo, fecha)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id
            """, (reclamo_id, email, body.comentario,
                  estado_anterior if estado_nuevo else None,
                  estado_nuevo, now))
            seg_id = cur.fetchone()[0]
            _aplicar_estado_de_seguimiento(cur, reclamo_id, estado_nuevo, estado_anterior, now)

    _invalidate_reclamo_cache(reclamo_id)
    audit(email, "seguimiento_reclamo", body.comentario[:100] if body.comentario else "", "reclamo", str(reclamo_id))
    return {"ok": True, "id": seg_id}


# ========================= ACCIONES =========================

@router.post("/reclamos/{reclamo_id}/acciones")
def crear_accion(reclamo_id: int, body: AccionCreate, user=Depends(get_current_user)):
    """Agregar una acción (inmediata/correctiva/preventiva) a un reclamo."""
    email = user.get("email", "unknown")
    role = user.get("role", "usc")
    now = datetime.now(timezone.utc).isoformat()

    if role not in ("admin", "admin_calidad", "externo", "miembro", "jefe_servicio"):
        raise HTTPException(status_code=403, detail="No tiene permiso para agregar acciones")

    if body.tipo not in TIPOS_ACCION:
        raise HTTPException(status_code=400, detail=f"Tipo inválido. Válidos: {list(TIPOS_ACCION)}")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, estado, cubicador_asignado, respuesta_por FROM reclamos WHERE id = %s", (reclamo_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Reclamo no encontrado")

            estado_reclamo = row[1]
            if role not in ("admin", "admin_calidad") and _estado_bloquea_edicion_analisis(estado_reclamo):
                raise HTTPException(status_code=403, detail="No se pueden editar acciones luego de enviar a validación")

            if role in ("externo", "miembro", "jefe_servicio"):
                rec = {"cubicador_asignado": row[2], "respuesta_por": row[3]}
                if not _es_propietario_cubicador(rec, email):
                    raise HTTPException(status_code=403, detail="Solo puede agregar acciones en reclamos propios")

            cur.execute("""
                INSERT INTO reclamo_acciones (reclamo_id, tipo, descripcion, responsable, responsable_email, fecha_prevista, creado_por, fecha_creacion)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
            """, (reclamo_id, body.tipo, body.descripcion, body.responsable, body.responsable_email, body.fecha_prevista, email, now))
            accion_id = cur.fetchone()[0]

            cur.execute("UPDATE reclamos SET fecha_actualizacion = %s WHERE id = %s", (now, reclamo_id))

            _invalidate_reclamo_cache(reclamo_id)
    audit(email, "crear_accion_reclamo", f"{body.tipo}: {body.descripcion[:80]}", "reclamo", str(reclamo_id))
    return {"ok": True, "id": accion_id}


def _exigir_duenio_de_accion(accion_row, email, role):
    """Pueden editarla el creador de la acción, el responsable asignado o Calidad."""
    if not accion_row:
        raise HTTPException(status_code=404, detail="Acción no encontrada")
    _creador = accion_row[1]
    _resp_email = accion_row[2]
    _es_duenio = (_creador and _creador == email) or (_resp_email and _resp_email == email)
    if role not in ("admin", "admin_calidad") and not _es_duenio:
        raise HTTPException(status_code=403, detail="Solo puedes editar acciones que tú creaste o que están asignadas a ti.")


def _cambios_de_accion(body, now):
    """(sets, params) de los campos de la acción que vinieron con valor."""
    sets = []
    params = []
    for field in ["tipo", "descripcion", "responsable", "responsable_email", "fecha_prevista", "estado", "fecha_completada"]:
        val = getattr(body, field)
        if val is not None:
            sets.append(f"{field} = %s")
            params.append(val)

    # 5L.13: mantener fecha_completada coherente con el estado sin exigirla
    # al frontend: completada → fecha de hoy; reabierta → se limpia.
    if body.estado == "completada" and body.fecha_completada is None:
        sets.append("fecha_completada = %s")
        params.append(now[:10])
    elif body.estado in ("pendiente", "en_proceso") and body.fecha_completada is None:
        sets.append("fecha_completada = NULL")
    return sets, params


@router.patch("/reclamos/{reclamo_id}/acciones/{accion_id}")
def actualizar_accion(reclamo_id: int, accion_id: int, body: AccionUpdate, user=Depends(get_current_user)):
    """Actualizar una acción de un reclamo. 5L.3/5L.13: pueden editarla el creador
    de la acción, el responsable asignado (para marcar avance desde el tab de
    seguimiento) o admin/admin_calidad."""
    email = user.get("email", "unknown")
    role = user.get("role", "usc")
    now = datetime.now(timezone.utc).isoformat()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, creado_por, responsable_email FROM reclamo_acciones WHERE id = %s AND reclamo_id = %s", (accion_id, reclamo_id))
            _exigir_duenio_de_accion(cur.fetchone(), email, role)

            sets, params = _cambios_de_accion(body, now)
            if not sets:
                return {"ok": True, "id": accion_id}

            params.append(accion_id)
            cur.execute(f"UPDATE reclamo_acciones SET {', '.join(sets)} WHERE id = %s", params)
            cur.execute("UPDATE reclamos SET fecha_actualizacion = %s WHERE id = %s", (now, reclamo_id))

            _invalidate_reclamo_cache(reclamo_id)
    return {"ok": True, "id": accion_id}


@router.delete("/reclamos/{reclamo_id}/acciones/{accion_id}")
def eliminar_accion(reclamo_id: int, accion_id: int, user=Depends(get_current_user)):
    """Eliminar una acción de un reclamo."""
    email = user.get("email", "unknown")
    role = user.get("role", "usc")

    if role not in ("admin", "admin_calidad", "externo", "usc", "miembro", "jefe_servicio"):
        raise HTTPException(status_code=403, detail="No tiene permiso para eliminar acciones")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT estado, cubicador_asignado, respuesta_por, creado_por, asignado_a FROM reclamos WHERE id = %s",
                (reclamo_id,),
            )
            rec_row = cur.fetchone()
            if not rec_row:
                raise HTTPException(status_code=404, detail="Reclamo no encontrado")

            if role not in ("admin", "admin_calidad") and _estado_bloquea_edicion_analisis(rec_row[0]):
                raise HTTPException(status_code=403, detail="No se pueden editar acciones luego de enviar a validación")

            rec = {
                "cubicador_asignado": rec_row[1],
                "respuesta_por": rec_row[2],
                "creado_por": rec_row[3],
                "asignado_a": rec_row[4],
            }
            if role in ("externo", "miembro", "jefe_servicio") and not _es_propietario_cubicador(rec, email):
                raise HTTPException(status_code=403, detail="Solo puede eliminar acciones en reclamos propios")
            if role == "usc" and not _es_propietario_usc(rec, email):
                raise HTTPException(status_code=403, detail="Solo puede eliminar acciones en reclamos propios")

            cur.execute("DELETE FROM reclamo_acciones WHERE id = %s AND reclamo_id = %s", (accion_id, reclamo_id))
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Acción no encontrada")
    _invalidate_reclamo_cache(reclamo_id)
    audit(email, "eliminar_accion_reclamo", str(accion_id), "reclamo", str(reclamo_id))
    return {"ok": True, "id": accion_id}


# ========================= IMAGENES =========================

_TIPOS_DE_IMAGEN = {
    "antecedente": "ImagenesRegistro",
    "respuesta": "ImagenesAnalisis",
    "ImagenesRegistro": "ImagenesRegistro",
    "ImagenesAnalisis": "ImagenesAnalisis",
}


def _exigir_permiso_de_subir_imagen(role, img_tipo):
    """Permisos por tipo de imagen."""
    if role == "cliente":
        raise HTTPException(status_code=403, detail="No tiene permiso para subir imágenes")
    if img_tipo == "ImagenesRegistro" and role in ("externo", "miembro", "jefe_servicio"):
        raise HTTPException(status_code=403, detail="Solo USC o admin pueden subir imágenes de registro")
    if img_tipo == "ImagenesAnalisis" and role == "usc":
        raise HTTPException(status_code=403, detail="Solo cubicador, externo, miembro o admin pueden subir imágenes de análisis")


def _guardar_imagen_en_r2_y_base(cur, reclamo_id, file, data, descripcion, email, now, img_tipo) -> int:
    """Sube el archivo a R2 y registra la imagen; devuelve el id de la imagen."""
    cur.execute("SELECT id FROM reclamos WHERE id = %s", (reclamo_id,))
    if not cur.fetchone():
        raise HTTPException(status_code=404, detail="Reclamo no encontrado")

    # Detectar nombre de columna fecha (fecha vs fecha_subida)
    img_columns = _get_table_columns(cur, "reclamo_imagenes")
    fecha_col = "fecha" if "fecha" in img_columns else "fecha_subida"

    if not storage.is_configured():
        raise HTTPException(status_code=503, detail="Storage R2 no configurado")
    subcarpeta = "analisis" if img_tipo == "ImagenesAnalisis" else "registro"
    storage_key = storage.build_key(
        "reclamos", subcarpeta, str(reclamo_id), filename=file.filename
    )
    storage.upload_file(storage_key, data, file.content_type or "application/octet-stream")

    cur.execute(f"""
        INSERT INTO reclamo_imagenes (reclamo_id, filename, content_type, storage_key, descripcion, subido_por, {fecha_col}, tipo)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
    """, (reclamo_id, file.filename, file.content_type, storage_key, descripcion, email, now, img_tipo))
    img_id = cur.fetchone()[0]

    cur.execute("UPDATE reclamos SET fecha_actualizacion = %s WHERE id = %s", (now, reclamo_id))
    return img_id


@router.post("/reclamos/{reclamo_id}/imagenes")
async def subir_imagen(
    reclamo_id: int,
    file: UploadFile = File(...),
    descripcion: Optional[str] = Form(None),
    tipo: Optional[str] = Form("antecedente"),
    user=Depends(get_current_user),
):
    """Subir una imagen/evidencia a un reclamo aceptando nomenclatura legacy y canónica."""
    email = user.get("email", "unknown")
    role = user.get("role", "usc")
    now = datetime.now(timezone.utc).isoformat()
    img_tipo = _TIPOS_DE_IMAGEN.get(tipo or "antecedente", "ImagenesRegistro")

    _exigir_permiso_de_subir_imagen(role, img_tipo)

    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(status_code=400, detail=f"Tipo de archivo no permitido. Permitidos: {ALLOWED_IMAGE_TYPES}")

    data = await file.read()
    if len(data) > MAX_IMAGE_SIZE:
        raise HTTPException(status_code=400, detail=f"Imagen demasiado grande. Máximo: {MAX_IMAGE_SIZE // (1024*1024)} MB")

    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                img_id = _guardar_imagen_en_r2_y_base(cur, reclamo_id, file, data, descripcion, email, now, img_tipo)
                _invalidate_reclamo_cache(reclamo_id)
        audit(email, "subir_imagen_reclamo", f"{file.filename} ({img_tipo})", "reclamo", str(reclamo_id))
        return {"ok": True, "id": img_id, "filename": file.filename, "tipo": img_tipo}
    except HTTPException:
        raise
    except Exception as exc:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Error al guardar imagen: {exc}")


@router.get("/reclamos/{reclamo_id}/imagenes/{imagen_id}")
def ver_imagen(reclamo_id: int, imagen_id: int, user=Depends(get_current_user)):
    """
    Servir una imagen inline. Requiere autenticación y permiso sobre el reclamo
    (cierra H1: antes era público; cierra IDOR: valida ownership).
    Sirve desde R2 (storage_key) si existe, o desde BYTEA (data) para imágenes
    aún no migradas.
    """
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            # 1) Validar permiso de ver ESTE reclamo
            cur.execute("""
                SELECT creado_por, asignado_a, cubicador_asignado, respuesta_por, area_id
                FROM reclamos WHERE id = %s
            """, (reclamo_id,))
            rec = cur.fetchone()
            if not rec:
                raise HTTPException(status_code=404, detail="Reclamo no encontrado")
            # Sin area_id, a jefe_servicio y miembro se les negaba toda imagen.
            if not _puede_ver_reclamo(rec, user, cur):
                raise HTTPException(status_code=403, detail="No tiene permiso para ver esta imagen")

            # 2) Cargar metadata de la imagen
            cur.execute("""
                SELECT content_type, filename, storage_key
                FROM reclamo_imagenes
                WHERE id = %s AND reclamo_id = %s
            """, (imagen_id, reclamo_id))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Imagen no encontrada")

    content_type = row.get("content_type") or "application/octet-stream"
    storage_key = row.get("storage_key")

    if not storage_key or not storage.is_configured():
        raise HTTPException(status_code=404, detail="Imagen sin contenido")

    url = storage.generate_presigned_url(storage_key, expires=3600, content_type=content_type)
    return RedirectResponse(url, status_code=307)


def _exigir_dueno_del_reclamo_para_imagen(cur, reclamo_id, role, email):
    """Validar ownership del reclamo para cubicador/externo/usc (Calidad pasa directo)."""
    if role in ("admin", "admin_calidad"):
        return
    cur.execute(
        "SELECT cubicador_asignado, respuesta_por, creado_por, asignado_a FROM reclamos WHERE id = %s",
        (reclamo_id,),
    )
    rec_row = cur.fetchone()
    if not rec_row:
        raise HTTPException(status_code=404, detail="Reclamo no encontrado")
    rec = {
        "cubicador_asignado": rec_row[0],
        "respuesta_por": rec_row[1],
        "creado_por": rec_row[2],
        "asignado_a": rec_row[3],
    }
    if role in ("externo", "miembro", "jefe_servicio") and not _es_propietario_cubicador(rec, email):
        raise HTTPException(status_code=403, detail="Solo puede eliminar imágenes en reclamos propios")
    if role == "usc" and not _es_propietario_usc(rec, email):
        raise HTTPException(status_code=403, detail="Solo puede eliminar imágenes en reclamos propios")


@router.delete("/reclamos/{reclamo_id}/imagenes/{imagen_id}")
def eliminar_imagen(reclamo_id: int, imagen_id: int, user=Depends(get_current_user)):
    """Eliminar una imagen de un reclamo (también del storage R2). Valida ownership (cierra H3)."""
    email = user.get("email", "unknown")
    role = user.get("role", "")

    if role == "cliente":
        raise HTTPException(status_code=403, detail="No tiene permiso para eliminar imágenes")

    storage_key = None
    with get_conn() as conn:
        with conn.cursor() as cur:
            _exigir_dueno_del_reclamo_para_imagen(cur, reclamo_id, role, email)

            cur.execute(
                "SELECT storage_key FROM reclamo_imagenes WHERE id = %s AND reclamo_id = %s",
                (imagen_id, reclamo_id),
            )
            r = cur.fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Imagen no encontrada")
            storage_key = r[0]

            cur.execute("DELETE FROM reclamo_imagenes WHERE id = %s AND reclamo_id = %s", (imagen_id, reclamo_id))

    if storage_key and storage.is_configured():
        try:
            storage.delete_file(storage_key)
        except Exception:
            pass
    _invalidate_reclamo_cache(reclamo_id)
    audit(email, "eliminar_imagen_reclamo", str(imagen_id), "reclamo", str(reclamo_id))
    return {"ok": True, "id": imagen_id}


# ========================= PDF EXPORT =========================

ESTADO_COLORS_RGB = {
    "abierto": (255, 152, 0),
    "en_analisis": (25, 118, 210),
    "en_revision": (2, 136, 209),
    "validacion": (123, 31, 162),
    "cerrado": (56, 142, 60),
    "rechazado": (198, 40, 40),
}

class _ReclamoPDF:
    """Genera un PDF profesional de informe de reclamo usando fpdf2."""

    def __init__(self, rec, acciones, seguimientos, imagenes_registro, imagenes_analisis):
        from fpdf import FPDF

        self.rec = rec
        self.acciones = acciones
        self.seguimientos = seguimientos
        self.imagenes_registro = imagenes_registro
        self.imagenes_analisis = imagenes_analisis

        self.pdf = FPDF(orientation="P", unit="mm", format="A4")
        self.pdf.set_auto_page_break(auto=True, margin=20)
        self.pdf.add_page()
        self.pdf.set_margins(15, 15, 15)
        self._w_usable = 180  # 210 - 15 - 15

        self.correlativo = (_codigo_de_calidad(rec) or rec.get("id_calidad") or rec.get("correlativo")
                            or f"#{rec['id']}")

    @staticmethod
    def _s(text):
        """Sanitize text for Latin-1 PDF output (built-in fonts)."""
        if text is None:
            return ""
        text = str(text)
        text = text.replace("\u2192", "->")   # →
        text = text.replace("\u2190", "<-")   # ←
        text = text.replace("\u2014", "-")    # —
        text = text.replace("\u2013", "-")    # –
        text = text.replace("\u2018", "'")    # '
        text = text.replace("\u2019", "'")    # '
        text = text.replace("\u201c", '"')    # "
        text = text.replace("\u201d", '"')    # "
        text = text.replace("\u2026", "...")  # …
        return text.encode("latin-1", "replace").decode("latin-1")

    def build(self) -> bytes:
        import io
        self._header_section()
        self._antecedentes_section()
        self._imagenes_section("Imágenes de Antecedentes", self.imagenes_registro, (255, 235, 238))
        self._analisis_section()
        self._imagenes_section("Imágenes de Análisis", self.imagenes_analisis, (227, 242, 253))
        self._acciones_section()
        self._validacion_section()
        self._seguimientos_section()
        self._footer()
        buf = io.BytesIO()
        self.pdf.output(buf)
        buf.seek(0)
        return buf.read()

    # ── Header ──
    def _header_section(self):
        pdf = self.pdf
        rec = self.rec
        estado = rec.get("estado") or "abierto"
        rgb = ESTADO_COLORS_RGB.get(estado, (100, 100, 100))

        pdf.set_font("Helvetica", "B", 16)
        pdf.set_text_color(26, 35, 126)
        pdf.cell(0, 8, self._s(f"Informe de Reclamo {self.correlativo}"), new_x="LMARGIN", new_y="NEXT")

        pdf.set_font("Helvetica", "", 10)
        pdf.set_text_color(100, 100, 100)
        pdf.cell(0, 5, self._s(rec.get("titulo") or ""), new_x="LMARGIN", new_y="NEXT")

        # Estado badge + fecha informe
        pdf.ln(2)
        y_badge = pdf.get_y()
        # Badge
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_fill_color(*rgb)
        pdf.set_text_color(255, 255, 255)
        estado_label = self._s(ESTADO_LABELS.get(estado, estado))
        badge_w = pdf.get_string_width(estado_label) + 8
        pdf.cell(badge_w, 6, estado_label, fill=True)
        # Text after badge — position explicitly past the badge
        text_x = 15 + badge_w + 6
        pdf.set_xy(text_x, y_badge)
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(100, 100, 100)
        aplica_label = self._s(APLICA_LABELS.get(rec.get("aplica"), ""))
        aplica_part = f"{aplica_label}      " if aplica_label else ""
        fecha_informe = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        pdf.cell(0, 6, f"{aplica_part}Generado: {fecha_informe}", new_x="LMARGIN", new_y="NEXT")

        # Separator line
        pdf.ln(2)
        pdf.set_draw_color(26, 35, 126)
        pdf.set_line_width(0.5)
        pdf.line(15, pdf.get_y(), 195, pdf.get_y())
        pdf.ln(4)

    # ── Section title helper ──
    def _section_title(self, title, bg_rgb, text_rgb=(255, 255, 255)):
        pdf = self.pdf
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_fill_color(*bg_rgb)
        pdf.set_text_color(*text_rgb)
        pdf.cell(0, 7, self._s(f"  {title}"), fill=True, new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(34, 34, 34)
        pdf.ln(2)

    # ── Field-value row helper ──
    def _field_row(self, label, value, bold_value=False):
        if not value:
            return
        pdf = self.pdf
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_text_color(85, 85, 85)
        pdf.cell(45, 5, self._s(label), new_x="END")
        pdf.set_font("Helvetica", "B" if bold_value else "", 9)
        pdf.set_text_color(34, 34, 34)
        pdf.multi_cell(self._w_usable - 45, 5, self._s(value), new_x="LMARGIN", new_y="NEXT")

    # ── Colored text box helper (description / respuesta) ──
    def _text_box(self, label, text, fill_rgb, border_rgb):
        pdf = self.pdf
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_text_color(85, 85, 85)
        pdf.cell(0, 5, self._s(label), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)
        # Draw filled rounded rect with border
        x = pdf.get_x()
        y = pdf.get_y()
        pdf.set_fill_color(*fill_rgb)
        pdf.set_draw_color(*border_rgb)
        pdf.set_line_width(0.3)
        # Calculate text height first
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(34, 34, 34)
        inner_w = self._w_usable - 12  # padding 6mm each side
        # Measure height with a dry run
        n_lines = pdf.multi_cell(inner_w, 4.5, self._s(text), dry_run=True, output="LINES")
        text_h = len(n_lines) * 4.5 + 8  # 4mm padding top + 4mm bottom
        pdf.rect(x, y, self._w_usable, text_h, style="DF")
        pdf.set_xy(x + 6, y + 4)
        pdf.multi_cell(inner_w, 4.5, self._s(text), new_x="LMARGIN", new_y="NEXT")
        pdf.set_y(y + text_h + 1)

    # ── Antecedentes ──
    def _antecedentes_section(self):
        rec = self.rec
        self._section_title("Antecedentes del Reclamo", (198, 40, 40))

        tipo_label = {"error": "Error", "faltante": "Faltante", "atraso": "Atraso"}.get(
            rec.get("tipo_reclamo"), rec.get("tipo_reclamo") or "-"
        )
        self._field_row("Proyecto / Obra:", rec.get("nombre_proyecto"))
        self._field_row("Título:", rec.get("titulo"))
        self._field_row("Tipo:", tipo_label)
        self._field_row("Detectado por:", rec.get("detectado_por"))
        self._field_row("Fecha detección:", _as_text(rec.get("fecha_deteccion")))
        self._field_row("Creado por:", rec.get("creado_por"))
        self._field_row("Fecha creación:", _as_text(rec.get("fecha_creacion")))
        self._field_row("Cub. Responsable:", rec.get("responsable"))
        self._field_row("USC Responsable:", rec.get("asignado_a"))
        if rec.get("kilos_mal_fabricados") is not None:
            self._field_row("Kilos mal fabricados:", f"{rec['kilos_mal_fabricados']} kg", bold_value=True)

        if rec.get("descripcion"):
            self._text_box("Descripcion:", rec["descripcion"], (255, 235, 238), (255, 205, 210))

        self.pdf.ln(4)

    @staticmethod
    def _img_rendered_h(raw: bytes, w_mm: float, max_h_mm: float) -> float:
        """Calcula la altura en mm que ocupará la imagen al renderizarse con ancho w_mm."""
        try:
            from PIL import Image
            import io
            img = Image.open(io.BytesIO(raw))
            px_w, px_h = img.size
            if px_w == 0:
                return max_h_mm
            h = w_mm * px_h / px_w
            return min(h, max_h_mm)
        except Exception:
            return max_h_mm

    # ── Imagenes helper (2 per row grid) ──
    def _imagenes_section(self, title, imagenes, bg_rgb):
        if not imagenes:
            return
        import io
        pdf = self.pdf
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_text_color(85, 85, 85)
        pdf.cell(0, 5, self._s(title), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)

        img_w = 85       # width per image (2 fit in 180mm usable)
        img_max_h = 65   # max height per image slot
        gap = 10         # horizontal gap between columns
        col = 0          # current column (0 or 1)
        row_y = pdf.get_y()
        row_actual_h = 0  # altura real de la fila actual (max de ambas columnas)

        for img_data in imagenes:
            raw = img_data.get("raw_bytes")
            fname = img_data.get("filename", "imagen")
            if not raw:
                continue

            img_h = self._img_rendered_h(raw, img_w, img_max_h)

            # Salto de página si no cabe la imagen
            if row_y + img_h > 270:
                if col > 0:
                    # cerrar fila parcial antes de saltar
                    row_y += row_actual_h + 4
                pdf.add_page()
                row_y = pdf.get_y()
                col = 0
                row_actual_h = 0
                img_h = self._img_rendered_h(raw, img_w, img_max_h)

            row_actual_h = max(row_actual_h, img_h)
            x = 15 + col * (img_w + gap)
            try:
                img_buf = io.BytesIO(raw)
                pdf.image(img_buf, x=x, y=row_y, w=img_w, h=img_h)
            except Exception:
                pdf.set_xy(x, row_y)
                pdf.set_font("Helvetica", "I", 8)
                pdf.cell(img_w, 4, self._s(f"[No se pudo incluir: {fname}]"))

            col += 1
            if col >= 2:
                col = 0
                row_y += row_actual_h + 4
                row_actual_h = 0

        # Avanzar cursor al final de la última fila
        pdf.set_y(row_y + row_actual_h + 4)
        pdf.ln(2)

    # ── Análisis ──
    def _analisis_section(self):
        rec = self.rec
        self._section_title("Análisis y Respuesta", (21, 101, 192))

        cat_label = ISHIKAWA_LABELS.get(rec.get("categoria_ishikawa"), rec.get("categoria_ishikawa"))
        tiene_analisis = any([
            cat_label, rec.get("sub_causa"), rec.get("cod_causa"),
            rec.get("area_aplica"), rec.get("respuesta_por"), rec.get("respuesta_texto"),
        ])

        if not tiene_analisis:
            self.pdf.set_font("Helvetica", "I", 9)
            self.pdf.set_text_color(150, 150, 150)
            self.pdf.cell(0, 5, "Sin analisis registrado", new_x="LMARGIN", new_y="NEXT")
            self.pdf.set_text_color(34, 34, 34)
        else:
            self._field_row("Causa Ishikawa:", cat_label)
            self._field_row("Sub-causa:", rec.get("sub_causa"))
            self._field_row("Código causa:", rec.get("cod_causa"))
            self._field_row("Área que aplica:", rec.get("area_aplica"))
            self._field_row("Respondido por:", rec.get("respuesta_por"))
            self._field_row("Fecha respuesta:", _as_text(rec.get("respuesta_fecha")))

            if rec.get("respuesta_texto"):
                self._text_box("Respuesta del cubicador:", rec["respuesta_texto"], (227, 242, 253), (187, 222, 251))

        self.pdf.ln(4)

    # ── Acciones ──
    def _celdas_de_accion(self, a):
        return [
            self._s(a.get("tipo_label") or "-"),
            self._s(a.get("descripcion") or "-"),
            self._s(a.get("responsable") or "-"),
            self._s(a.get("fecha_prevista") or "-"),
            self._s(a.get("fecha_completada") or "-"),
            self._s(a.get("estado_label") or "-"),
        ]

    def _alto_de_fila(self, vals, col_widths, row_h):
        """Measure max height across all cells."""
        cell_h = row_h
        for i, v in enumerate(vals):
            lines = self.pdf.multi_cell(col_widths[i], row_h, v, dry_run=True, output="LINES")
            cell_h = max(cell_h, len(lines) * row_h)
        return cell_h

    def _acciones_section(self):
        if not self.acciones:
            return
        self._section_title("Acciones Correctivas / Preventivas", (230, 81, 0))

        pdf = self.pdf
        col_widths = [25, 65, 30, 22, 22, 16]
        headers = ["Tipo", "Descripción", "Responsable", "F.Prevista", "F.Complet.", "Estado"]
        row_h = 4.5

        # Header row
        pdf.set_font("Helvetica", "B", 7)
        pdf.set_fill_color(245, 245, 245)
        pdf.set_text_color(34, 34, 34)
        for i, h in enumerate(headers):
            pdf.cell(col_widths[i], 5, h, border=1, fill=True, new_x="END")
        pdf.ln()

        # Data rows — height expands to fit wrapped text
        pdf.set_font("Helvetica", "", 7)
        pdf.set_text_color(34, 34, 34)
        for a in self.acciones:
            vals = self._celdas_de_accion(a)
            cell_h = self._alto_de_fila(vals, col_widths, row_h)

            # Salto de página si no cabe la fila completa
            if pdf.get_y() + cell_h > 272:
                pdf.add_page()

            x0 = pdf.get_x()
            y0 = pdf.get_y()
            for i, v in enumerate(vals):
                pdf.set_xy(x0, y0)
                pdf.multi_cell(col_widths[i], cell_h, v, border=1, new_x="END", new_y="TOP", max_line_height=row_h)
                x0 += col_widths[i]
            pdf.set_xy(15, y0 + cell_h)

        pdf.ln(4)

    # ── Validación ──
    def _validacion_section(self):
        rec = self.rec
        self._section_title("Validación", (46, 125, 50))

        if rec.get("validacion_resultado"):
            val_label = {"aprobado": "Aprobado", "rechazado": "Rechazado", "corregido": "Corregido"}.get(
                rec["validacion_resultado"], rec["validacion_resultado"]
            )
            self._field_row("Resultado:", val_label, bold_value=True)
            self._field_row("Validado por:", rec.get("validacion_por"))
            self._field_row("Fecha validación:", _as_text(rec.get("validacion_fecha")))
            self._field_row("Observaciones:", rec.get("validacion_observaciones"))
        else:
            self.pdf.set_font("Helvetica", "I", 9)
            self.pdf.set_text_color(150, 150, 150)
            self.pdf.cell(0, 5, "Pendiente de validacion", new_x="LMARGIN", new_y="NEXT")
            self.pdf.set_text_color(34, 34, 34)

        self.pdf.ln(4)

    # ── Seguimientos ──
    def _seguimientos_section(self):
        if not self.seguimientos:
            return
        self._section_title("Seguimientos", (66, 66, 66))

        pdf = self.pdf
        for s in self.seguimientos:
            fecha = self._s(s.get("fecha") or "-")
            usuario = self._s(s.get("usuario") or "Sistema")
            estado_change = ""
            if s.get("estado_anterior") and s.get("estado_nuevo"):
                estado_change = self._s(f" cambio estado: {s['estado_anterior']} -> {s['estado_nuevo']}")

            pdf.set_font("Helvetica", "", 7)
            pdf.set_text_color(136, 136, 136)
            pdf.cell(30, 4, fecha, new_x="END")
            pdf.set_font("Helvetica", "B", 7)
            pdf.set_text_color(51, 51, 51)
            pdf.cell(35, 4, usuario, new_x="END")
            if estado_change:
                pdf.set_font("Helvetica", "I", 7)
                pdf.set_text_color(136, 136, 136)
                pdf.cell(0, 4, estado_change, new_x="LMARGIN", new_y="NEXT")
            else:
                pdf.ln()

            if s.get("comentario"):
                pdf.set_font("Helvetica", "", 7)
                pdf.set_text_color(34, 34, 34)
                pdf.multi_cell(self._w_usable, 3.5, self._s(s["comentario"]), new_x="LMARGIN", new_y="NEXT")

            pdf.set_draw_color(224, 224, 224)
            pdf.line(15, pdf.get_y(), 195, pdf.get_y())
            pdf.ln(1)

    # ── Footer ──
    def _footer(self):
        pdf = self.pdf
        pdf.ln(6)
        pdf.set_draw_color(200, 200, 200)
        pdf.line(15, pdf.get_y(), 195, pdf.get_y())
        pdf.ln(2)
        pdf.set_font("Helvetica", "I", 7)
        pdf.set_text_color(150, 150, 150)
        fecha = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        pdf.cell(0, 4, self._s(f"ArmaHub - Informe generado el {fecha} - {self.correlativo}"), align="C")


def _codigo_de_calidad(rec: dict) -> str:
    """El código año-número de Calidad (2026-067), o "" si el reclamo no lo tiene."""
    if rec.get("anio_calidad") and rec.get("numero_calidad"):
        return f"{rec['anio_calidad']}-{str(rec['numero_calidad']).zfill(3)}"
    return ""


_ETIQUETA_ESTADO_ACCION = {"completada": "Completada", "en_proceso": "En proceso"}


def _seguimientos_para_pdf(cur, reclamo_id) -> list:
    cur.execute("""
        SELECT id, usuario, comentario, estado_anterior, estado_nuevo, fecha
        FROM reclamo_seguimientos WHERE reclamo_id = %s ORDER BY fecha ASC, id ASC
    """, (reclamo_id,))
    return [
        {**s, "fecha": _as_text(s.get("fecha"))}
        for s in cur.fetchall()
    ]


def _acciones_para_pdf(cur, reclamo_id) -> list:
    cur.execute("""
        SELECT id, tipo, descripcion, responsable, fecha_prevista, fecha_completada, estado
        FROM reclamo_acciones WHERE reclamo_id = %s ORDER BY id ASC
    """, (reclamo_id,))
    return [
        {
            "tipo_label": TIPO_ACCION_LABELS.get(a.get("tipo"), a.get("tipo") or "—"),
            "descripcion": a.get("descripcion"),
            "responsable": a.get("responsable"),
            "fecha_prevista": _as_text(a.get("fecha_prevista")),
            "fecha_completada": _as_text(a.get("fecha_completada")),
            "estado_label": _ETIQUETA_ESTADO_ACCION.get(a.get("estado"), "—"),
        }
        for a in cur.fetchall()
    ]


def _descargar_imagen_para_pdf(img):
    """Los bytes de la imagen desde R2, o None si no tiene storage_key o falla la descarga."""
    sk = img.get("storage_key")
    if sk and storage.is_configured():
        try:
            return storage.download_file(sk)
        except Exception:
            return None
    return None


def _imagenes_para_pdf(cur, reclamo_id):
    """Imágenes → raw bytes para fpdf2 (desde R2). Devuelve (registro, análisis)."""
    cur.execute("""
        SELECT id, filename, content_type, storage_key, tipo
        FROM reclamo_imagenes WHERE reclamo_id = %s ORDER BY id ASC
    """, (reclamo_id,))
    imagenes_registro = []
    imagenes_analisis = []
    for img in cur.fetchall():
        if not (img.get("content_type") or "").startswith("image/"):
            continue
        raw = _descargar_imagen_para_pdf(img)
        if raw is None:
            continue  # imagen sin storage_key o error al descargar, se omite del PDF
        entry = {"raw_bytes": raw, "filename": img.get("filename")}
        if (img.get("tipo") or "ImagenesRegistro") == "ImagenesAnalisis":
            imagenes_analisis.append(entry)
        else:
            imagenes_registro.append(entry)
    return imagenes_registro, imagenes_analisis


def _generar_pdf_reclamo(reclamo_id: int):
    """Genera el PDF del informe de un reclamo. Reutilizable por el endpoint de
    descarga y por el envío de informe por correo (5B). Devuelve
    (pdf_bytes, filename, rec). Lanza HTTPException 404 si el reclamo no existe.
    NO valida permisos: el caller (endpoint) es responsable de eso."""
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""
                SELECT r.*, COALESCE(p.nombre_proyecto, r.id_proyecto, 'Obra eliminada') AS nombre_proyecto
                FROM reclamos r
                LEFT JOIN proyectos p ON r.id_proyecto = p.id_proyecto
                WHERE r.id = %s
            """, (reclamo_id,))
            rec = cur.fetchone()
            if not rec:
                raise HTTPException(status_code=404, detail="Reclamo no encontrado")

            seguimientos = _seguimientos_para_pdf(cur, reclamo_id)
            acciones = _acciones_para_pdf(cur, reclamo_id)
            imagenes_registro, imagenes_analisis = _imagenes_para_pdf(cur, reclamo_id)

    # Generate PDF
    gen = _ReclamoPDF(rec, acciones, seguimientos, imagenes_registro, imagenes_analisis)
    pdf_bytes = gen.build()

    correlativo = _codigo_de_calidad(rec) or rec.get("id_calidad") or rec.get("correlativo") or f"#{rec['id']}"
    filename = f"Reclamo_{correlativo.replace('#', '').replace('/', '-')}.pdf"

    return pdf_bytes, filename, rec


@router.get("/reclamos/{reclamo_id}/pdf")
def exportar_reclamo_pdf(reclamo_id: int, user=Depends(get_current_user)):
    """Generar PDF del informe de reclamo (descarga inline)."""
    role = user.get("role")
    email = user.get("email", "")
    if role not in ("admin", "admin_calidad", "usc", "miembro", "jefe_servicio"):
        raise HTTPException(status_code=403, detail="Sin permisos para generar PDF")

    pdf_bytes, filename, rec = _generar_pdf_reclamo(reclamo_id)

    # Ownership para roles de scope restringido
    if role in ("externo", "miembro", "jefe_servicio") and not _es_propietario_cubicador(rec, email):
        raise HTTPException(status_code=403, detail="Solo puedes exportar tus propios reclamos")
    if role == "usc" and not _es_propietario_usc(rec, email):
        raise HTTPException(status_code=403, detail="Solo puedes exportar tus propios reclamos")

    audit(email, "exportar_pdf_reclamo", str(reclamo_id), "reclamo", str(reclamo_id))
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


# ========================= ENVÍO DE INFORME POR CORREO (5B) =========================

def _valores_de_plantilla(rec: dict) -> dict:
    correlativo = _codigo_de_calidad(rec) or rec.get("id_calidad") or rec.get("correlativo") or f"#{rec.get('id')}"
    obra = rec.get("nombre_proyecto") or ""
    return {
        "correlativo": correlativo,
        "titulo": rec.get("titulo") or "",
        "proyecto": obra,
        "cliente": obra,
        "estado": rec.get("estado") or "",
        "responsable": rec.get("responsable") or rec.get("cubicador_asignado") or "",
        "fecha_cierre": _as_text(rec.get("fecha_actualizacion")) or "",
    }


def _render_template_vars(texto: str, rec: dict) -> str:
    """Reemplaza variables {{clave}} en asunto/cuerpo de plantilla con datos del reclamo."""
    if not texto:
        return ""
    out = texto
    for k, v in _valores_de_plantilla(rec).items():
        out = out.replace("{{" + k + "}}", str(v))
    return out


class EnviarInformeIn(BaseModel):
    destinatarios: List[str]
    asunto: Optional[str] = None
    cuerpo: Optional[str] = None
    template_clave: Optional[str] = "informe_validado"


@router.get("/reclamos/{reclamo_id}/involucrados")
def get_involucrados_reclamo(reclamo_id: int, user=Depends(get_current_user)):
    """Correos sugeridos para enviar el informe: usuarios del proyecto del reclamo
    (proyecto_usuarios). Para pre-cargar el modal de envío (todos tildados)."""
    if user.get("role") not in ("admin", "admin_calidad"):
        raise HTTPException(status_code=403, detail="Solo Calidad puede consultar involucrados")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id_proyecto FROM reclamos WHERE id = %s", (reclamo_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Reclamo no encontrado")
            id_proyecto = row[0]
            if not id_proyecto:
                return {"data": []}
            cur.execute("""
                SELECT u.email,
                       COALESCE(NULLIF(TRIM(COALESCE(u.nombre,'') || ' ' || COALESCE(u.apellido,'')), ''), u.email) AS display,
                       pu.rol
                FROM proyecto_usuarios pu
                JOIN users u ON u.id = pu.user_id
                WHERE pu.id_proyecto = %s AND u.activo = TRUE
                ORDER BY display
            """, (id_proyecto,))
            rows = cur.fetchall()
    return {"data": [{"email": r[0], "display": r[1], "rol": r[2]} for r in rows]}


@router.get("/reclamos/{reclamo_id}/envios")
def get_envios_reclamo(reclamo_id: int, user=Depends(get_current_user)):
    """Historial de envíos de informe de un reclamo (trazabilidad)."""
    if user.get("role") not in ("admin", "admin_calidad"):
        raise HTTPException(status_code=403, detail="Solo Calidad puede ver el historial de envíos")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, enviado_por, destinatarios, asunto, estado, error, fecha
                FROM reclamo_envios WHERE reclamo_id = %s ORDER BY fecha DESC, id DESC
            """, (reclamo_id,))
            rows = cur.fetchall()
    return {"data": [
        {"id": r[0], "enviado_por": r[1], "destinatarios": r[2], "asunto": r[3],
         "estado": r[4], "error": r[5], "fecha": _as_text(r[6])}
        for r in rows
    ]}


def _asunto_y_cuerpo_del_informe(body, rec):
    """Asunto/cuerpo: usa lo que mande el front (cuerpo editado) o la plantilla por clave."""
    asunto = body.asunto
    cuerpo = body.cuerpo
    if not asunto or not cuerpo:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT asunto, cuerpo FROM correo_templates WHERE clave = %s",
                            (body.template_clave or "informe_validado",))
                trow = cur.fetchone()
        if trow:
            asunto = asunto or trow[0]
            cuerpo = cuerpo or trow[1]
    return (_render_template_vars(asunto or "Informe de reclamo", rec),
            _render_template_vars(cuerpo or "<p>Adjuntamos el informe del reclamo.</p>", rec))


def _mandar_correo(**datos):
    """Manda el correo y dice cómo salió: (estado, error, message_id). Un fallo del
    proveedor no se propaga: queda como «fallido» para registrarlo."""
    try:
        from .mailer import send_email
        resp = send_email(**datos)
    except Exception as exc:
        return "fallido", str(exc), None
    return "enviado", None, (resp.get("id") if isinstance(resp, dict) else None)


@router.post("/reclamos/{reclamo_id}/enviar-informe")
def enviar_informe_reclamo(reclamo_id: int, body: EnviarInformeIn, user=Depends(get_current_user)):
    """Envía el informe del reclamo (PDF adjunto) por correo a los destinatarios.
    Solo admin/admin_calidad, y solo reclamos en estado 'cerrado'. Registra el
    envío en reclamo_envios (trazabilidad)."""
    role = user.get("role")
    email = user.get("email", "")
    if role not in ("admin", "admin_calidad"):
        raise HTTPException(status_code=403, detail="Solo Calidad puede enviar el informe")

    destinatarios = [d.strip() for d in (body.destinatarios or []) if d and d.strip()]
    if not destinatarios:
        raise HTTPException(status_code=400, detail="Debe indicar al menos un destinatario")

    # Generar PDF + obtener datos del reclamo (valida existencia)
    pdf_bytes, filename, rec = _generar_pdf_reclamo(reclamo_id)

    if rec.get("estado") != "cerrado":
        raise HTTPException(status_code=400, detail="Solo se puede enviar el informe de reclamos cerrados")

    asunto, cuerpo = _asunto_y_cuerpo_del_informe(body, rec)

    estado_envio, error_txt, message_id = _mandar_correo(
        to=destinatarios,
        subject=asunto,
        html=cuerpo,
        reply_to=email,
        attachments=[{"filename": filename, "content": pdf_bytes}],
    )

    # Registrar trazabilidad (siempre, éxito o fallo)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO reclamo_envios (reclamo_id, enviado_por, destinatarios, asunto, estado, message_id, error)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (reclamo_id, email, ", ".join(destinatarios), asunto, estado_envio, message_id, error_txt))
        conn.commit()

    audit(email, "enviar_informe_reclamo", str(reclamo_id), "reclamo", ", ".join(destinatarios))

    if estado_envio == "fallido":
        raise HTTPException(status_code=502, detail=f"No se pudo enviar el correo: {error_txt}")
    return {"ok": True, "message_id": message_id, "destinatarios": destinatarios}


# ===== Motor de avisos automáticos (Parte 1, sin disparo aún) =====

def _emails_jefa_calidad(cur) -> list:
    """Correos de usuarios con rol admin_calidad (la 'Jefa de Calidad')."""
    cur.execute("SELECT email FROM users WHERE role = 'admin_calidad' AND activo = TRUE")
    return [r[0] for r in cur.fetchall() if r[0]]


def _destinatarios_aviso_reclamo(cur, rec: dict) -> dict:
    """Calcula los destinatarios del aviso automático de un reclamo según su tipo.
    Devuelve {'asignado':..., 'creador':..., 'jefa_calidad':[...]} con emails (o None).
    - EXTERNO: responsable asignado (cubicador_asignado) + jefa calidad + USC creador.
    - INTERNO: jefe del área destino + jefa calidad + creador.
    Roles relativos al reclamo, no genéricos."""
    es_interno = (rec.get("tipo_origen") == "interno")
    if es_interno:
        # 5L.14: jefe del área o, si no hay, Jefa de Calidad (mismo fallback que al crear).
        asignado = rec.get("cubicador_asignado") or _responsable_area(cur, rec.get("area_id"))
    else:
        asignado = rec.get("cubicador_asignado")
    return {
        "asignado": asignado,
        "creador": rec.get("creado_por"),
        "jefa_calidad": _emails_jefa_calidad(cur),
    }


def _destinatarios_del_aviso(incluir: dict, dest_map: dict) -> list:
    """Los roles tildados en `incluir`, sin vacíos ni repetidos y en el mismo orden."""
    destinatarios = []
    if incluir.get("asignado") and dest_map["asignado"]:
        destinatarios.append(dest_map["asignado"])
    if incluir.get("creador") and dest_map["creador"]:
        destinatarios.append(dest_map["creador"])
    if incluir.get("jefa_calidad"):
        destinatarios.extend(dest_map["jefa_calidad"])
    # Únicos, sin vacíos
    return [d for i, d in enumerate(destinatarios) if d and d not in destinatarios[:i]]


def _preparar_aviso(cur, reclamo_id, incluir):
    """El evento, los destinatarios y el asunto/cuerpo ya con las variables del reclamo."""
    cur.execute("""
        SELECT r.*, COALESCE(p.nombre_proyecto, r.id_proyecto, '') AS nombre_proyecto
        FROM reclamos r LEFT JOIN proyectos p ON p.id_proyecto = r.id_proyecto
        WHERE r.id = %s
    """, (reclamo_id,))
    rec = cur.fetchone()
    if not rec:
        raise HTTPException(status_code=404, detail="Reclamo no encontrado")

    es_interno = (rec.get("tipo_origen") == "interno")
    evento = "aviso_reclamo_interno" if es_interno else "aviso_reclamo_externo"

    destinatarios = _destinatarios_del_aviso(incluir, _destinatarios_aviso_reclamo(cur, rec))

    # Plantilla del evento
    cur.execute("SELECT asunto, cuerpo FROM correo_templates WHERE clave = %s", (evento,))
    trow = cur.fetchone()
    asunto = _render_template_vars((trow["asunto"] if trow else "Aviso de reclamo {{correlativo}}"), rec)
    cuerpo = _render_template_vars((trow["cuerpo"] if trow else "<p>Se registró un reclamo.</p>"), rec)
    return evento, destinatarios, asunto, cuerpo


def _enviar_aviso_reclamo(reclamo_id: int, enviado_por: str = "sistema",
                          incluir: dict = None) -> dict:
    """Envía el aviso automático de un reclamo (sin PDF). Calcula destinatarios por
    tipo, usa la plantilla del evento y registra en trazabilidad con el evento.
    `incluir` permite (Parte 2) destildar roles: {'asignado':bool,'creador':bool,
    'jefa_calidad':bool}; por defecto todos True. Devuelve {ok, destinatarios}.
    NO se dispara solo todavía — lo llamará la Parte 3 (creación + warning)."""
    incluir = incluir or {"asignado": True, "creador": True, "jefa_calidad": True}
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            evento, destinatarios, asunto, cuerpo = _preparar_aviso(cur, reclamo_id, incluir)

    if not destinatarios:
        # Sin destinatarios válidos: no se envía (decisión de fallback pendiente).
        return {"ok": False, "destinatarios": [], "motivo": "sin_destinatarios"}

    estado_envio, error_txt, message_id = _mandar_correo(to=destinatarios, subject=asunto, html=cuerpo)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO reclamo_envios (reclamo_id, enviado_por, destinatarios, asunto, estado, message_id, error, evento)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """, (reclamo_id, enviado_por, ", ".join(destinatarios), asunto, estado_envio, message_id, error_txt, evento))
        conn.commit()

    return {"ok": estado_envio == "enviado", "destinatarios": destinatarios,
            "estado": estado_envio, "error": error_txt}


@router.post("/reclamos/{reclamo_id}/aviso-automatico")
def disparar_aviso_reclamo(reclamo_id: int, user=Depends(get_current_user)):
    """Dispara MANUALMENTE el aviso automático de un reclamo (para probar el motor
    mientras no esté el disparo en la creación, Parte 3). Solo admin/admin_calidad."""
    if user.get("role") not in ("admin", "admin_calidad"):
        raise HTTPException(status_code=403, detail="Solo Calidad puede disparar avisos")
    res = _enviar_aviso_reclamo(reclamo_id, enviado_por=user.get("email", "sistema"))
    audit(user.get("email", ""), "aviso_automatico_reclamo", str(reclamo_id), "reclamo",
          ", ".join(res.get("destinatarios", [])))
    return res
