# -*- coding: utf-8 -*-
"""
PROTOCOLO DE CUBICACIÓN (caluga Obras, SPECS §5.3; programa filas 8.1 y 8.2) — las rutas. La lógica vive en
protocolo.py; acá el permiso, la conexión y la bitácora (audit).

    GET  /protocolo/plantilla                    la plantilla en edición (borrador o vigente)   [admin]
    POST /protocolo/plantilla                    guarda el borrador                            [admin]
    POST /protocolo/plantilla/publicar           el borrador pasa a vigente                    [admin]
    POST /protocolo/plantilla/descartar          borra el borrador                             [admin]
    POST /protocolo/plantilla/inicial            carga inicial desde el Excel (si no hay nada) [admin]
    POST /protocolo/plantilla/croquis            sube un croquis a R2                          [admin]
    GET  /protocolo/obras                        el estado del protocolo de cada obra
    GET  /protocolo/obra/{id}                    el protocolo de la obra (?version=n)
    POST /protocolo/obra/{id}/crear              versión 1, desde la plantilla vigente
    POST /protocolo/obra/{id}/guardar            respuestas (sólo toca los criterios enviados)
    POST /protocolo/obra/{id}/estado             borrador ⇄ revisado → cerrado
    POST /protocolo/obra/{id}/nueva-version      desde la última, si está cerrada
    POST /protocolo/obra/{id}/actualizar-plantilla   pasa el borrador a la plantilla vigente
    GET  /protocolo/obra/{id}/vigente            los criterios acordados, planos (para ArmaScanner, fila 8.5)
    GET  /protocolo/obra/{id}/pdf                el PDF de una versión (?version=n; si no, la última), sin dibujos
    POST /protocolo/obra/{id}/pdf                {version, laminas}: el PDF con lo dibujado (Detalle de armadura, tablas)
    POST /protocolo/obra/{id}/enviar             el PDF por correo; queda en el registro de envíos (fila 8.4)

Quién: el protocolo de la obra lo ve y lo edita cualquier usuario interno (usuario 3-dic); el cliente, no
(tampoco pasa el filtro global de auth.CLIENTE_PUEDE). La plantilla, sólo administración. En pantalla la
plantilla se llama «Protocolo de cubicación (base)» (usuario 7-dic); las rutas conservan su nombre.
"""
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel

from . import mailer, protocolo, protocolo_laminas, protocolo_pdf, storage
from .auth import get_current_user, require_admin_or_admin_calidad
from .db import audit, get_conn

router = APIRouter(tags=["protocolo"])


def _interno(user) -> None:
    if not protocolo.es_interno(user.get("role")):
        raise HTTPException(status_code=403, detail="El protocolo es para los usuarios internos.")


def _con_cursor(funcion, *args):
    """Corre funcion(cur, *args) en una transacción; un ErrorProtocolo sale como HTTPException."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            try:
                return funcion(cur, *args)
            except protocolo.ErrorProtocolo as e:
                raise HTTPException(status_code=e.codigo, detail=str(e))


# ══════ Plantilla de la empresa (administrador) ══════

@router.get("/protocolo/plantilla")
def leer_plantilla(admin=Depends(require_admin_or_admin_calidad)):
    """La plantilla que edita el administrador: el borrador si hay uno; si no, la vigente."""
    return _con_cursor(protocolo.leer_plantilla)


class GuardarPlantilla(BaseModel):
    contenido: dict
    revision: Optional[int] = None


@router.post("/protocolo/plantilla")
def guardar_plantilla(datos: GuardarPlantilla, admin=Depends(require_admin_or_admin_calidad)):
    """Guarda el borrador. No cambia nada para las obras hasta «Publicar»."""
    r = _con_cursor(protocolo.guardar_plantilla, admin.get("email", "?"), datos.contenido, datos.revision)
    return dict(r, ok=True)


@router.post("/protocolo/plantilla/publicar")
def publicar_plantilla(admin=Depends(require_admin_or_admin_calidad)):
    """El borrador pasa a vigente; la anterior la siguen usando los protocolos que nacieron de ella."""
    email = admin.get("email", "?")
    r, version = _con_cursor(protocolo.publicar_plantilla, email)
    audit(email, "protocolo_plantilla_publicar", f"v{version}", "protocolo_plantilla", str(version))
    return dict(r, ok=True)


@router.post("/protocolo/plantilla/descartar")
def descartar_plantilla(admin=Depends(require_admin_or_admin_calidad)):
    """Borra el borrador: la pestaña vuelve a mostrar la plantilla vigente."""
    return dict(_con_cursor(protocolo.descartar_plantilla), ok=True)


@router.post("/protocolo/plantilla/inicial")
def cargar_plantilla_inicial(admin=Depends(require_admin_or_admin_calidad)):
    """Carga inicial: el Excel «Protocolo 2025» (armahub/data/protocolo_2025.json) entra como versión 1,
    vigente, con sus croquis en R2. Sólo si todavía no hay ninguna plantilla."""
    email = admin.get("email", "?")
    if _con_cursor(protocolo.hay_plantilla):
        raise HTTPException(status_code=409, detail="Ya hay una base: se edita en pantalla.")
    if not storage.is_configured():
        raise HTTPException(status_code=503, detail="El almacenamiento de archivos no está configurado.")
    try:
        limpio = protocolo.contenido_inicial(storage.upload_file)
    except protocolo.ErrorProtocolo as e:
        raise HTTPException(status_code=e.codigo, detail=str(e))
    r = _con_cursor(protocolo.guardar_inicial, email, limpio)
    audit(email, "protocolo_plantilla_inicial", f"{len(protocolo.criterios_de(limpio))} criterios",
          "protocolo_plantilla", "1")
    return dict(r, ok=True)


@router.post("/protocolo/plantilla/croquis")
async def subir_croquis(archivo: UploadFile = File(...), admin=Depends(require_admin_or_admin_calidad)):
    """Sube el croquis de una opción (o de un criterio) y devuelve su clave."""
    contenido = await archivo.read()
    try:
        return dict(protocolo.subir_croquis(contenido), ok=True)
    except protocolo.ErrorProtocolo as e:
        raise HTTPException(status_code=e.codigo, detail=str(e))


# ══════ Protocolo de la obra (usuarios internos) ══════

@router.get("/protocolo/obras")
def obras(user=Depends(get_current_user)):
    """El estado del protocolo de cada obra que lo tiene (columna Protocolo de Mis obras)."""
    _interno(user)
    return _con_cursor(protocolo.estados_por_obra)


@router.get("/protocolo/obra/{id_proyecto}")
def protocolo_de_obra(id_proyecto: str, version: int = 0, user=Depends(get_current_user)):
    """El protocolo de la obra: la ficha (aSa y programa), sus versiones y la versión pedida (o la última)."""
    _interno(user)
    return _con_cursor(protocolo.vista_obra, id_proyecto, version)


@router.post("/protocolo/obra/{id_proyecto}/crear")
def crear_protocolo(id_proyecto: str, user=Depends(get_current_user)):
    """Abre el protocolo de la obra: versión 1, en borrador, con la plantilla vigente."""
    _interno(user)
    email = user.get("email", "?")
    vista = _con_cursor(protocolo.crear, id_proyecto, email)
    audit(email, "protocolo_crear", "v1", "proyecto", id_proyecto)
    return dict(vista, ok=True)


class GuardarRespuestas(BaseModel):
    version: int
    respuestas: dict


@router.post("/protocolo/obra/{id_proyecto}/guardar")
def guardar_respuestas(id_proyecto: str, datos: GuardarRespuestas, user=Depends(get_current_user)):
    """Guarda respuestas del borrador; sólo toca los criterios enviados."""
    _interno(user)
    email = user.get("email", "?")
    vista = _con_cursor(protocolo.guardar_respuestas, id_proyecto, email, datos.version, datos.respuestas)
    audit(email, "protocolo_guardar", f"v{datos.version}: {', '.join(sorted(datos.respuestas))[:500]}",
          "proyecto", id_proyecto)
    return dict(vista, ok=True)


class CambioEstado(BaseModel):
    version: int
    estado: str


@router.post("/protocolo/obra/{id_proyecto}/estado")
def cambiar_estado(id_proyecto: str, datos: CambioEstado, user=Depends(get_current_user)):
    """borrador → revisado (con el cliente) → cerrado; de revisado se puede volver a borrador."""
    _interno(user)
    email = user.get("email", "?")
    vista, antes = _con_cursor(protocolo.cambiar_estado, id_proyecto, email, datos.version, datos.estado)
    audit(email, "protocolo_estado", f"v{datos.version}: {antes} → {datos.estado}", "proyecto", id_proyecto)
    return dict(vista, ok=True)


@router.post("/protocolo/obra/{id_proyecto}/nueva-version")
def nueva_version(id_proyecto: str, user=Depends(get_current_user)):
    """Desde un protocolo cerrado: la versión siguiente, en borrador, que hereda las respuestas."""
    _interno(user)
    email = user.get("email", "?")
    vista, version, perdidas = _con_cursor(protocolo.nueva_version, id_proyecto, email)
    audit(email, "protocolo_nueva_version", f"v{version} desde v{version - 1}", "proyecto", id_proyecto)
    return dict(vista, ok=True, perdidas=perdidas)


@router.post("/protocolo/obra/{id_proyecto}/actualizar-plantilla")
def actualizar_plantilla(id_proyecto: str, user=Depends(get_current_user)):
    """Pasa el borrador a la plantilla vigente; dice cuántas respuestas se pierden."""
    _interno(user)
    email = user.get("email", "?")
    vista, version, plantilla_v, perdidas = _con_cursor(protocolo.actualizar_plantilla, id_proyecto, email)
    audit(email, "protocolo_actualizar_plantilla", f"v{version} a plantilla v{plantilla_v}", "proyecto", id_proyecto)
    return dict(vista, ok=True, perdidas=perdidas)


@router.get("/protocolo/obra/{id_proyecto}/vigente")
def criterios_de_la_obra(id_proyecto: str, en_curso: int = 0, user=Depends(get_current_user)):
    """Los criterios acordados de la obra (última versión cerrada; con en_curso=1, la última)."""
    _interno(user)
    return _con_cursor(protocolo.vigente_de_obra, id_proyecto, bool(en_curso))


# ══════ PDF y correo (7-dic, programa fila 8.4) ══════

def _croquis(clave: str):
    """El croquis para el PDF, desde R2. Sin almacenamiento o si no se pudo leer, None: el PDF dice «No disponible»."""
    if not storage.is_configured():
        return None
    try:
        return storage.download_file(clave)
    except Exception:
        return None


def _pdf(id_proyecto: str, version: int, email: str, laminas=None) -> tuple:
    """(la vista de la versión, el nombre de quien la pide, el PDF). `laminas`: los dibujos que manda la pantalla
    (Detalle de armadura y tablas dibujadas), revisados contra la versión guardada."""
    vista, nombre = _con_cursor(protocolo.para_enviar, id_proyecto, version, email)
    p = vista["protocolo"]
    try:
        revisadas = protocolo_laminas.laminas_validas(protocolo.criterios_de(p["contenido"]), p.get("respuestas") or {}, laminas)
    except protocolo_laminas.LaminaInvalida as e:
        raise HTTPException(status_code=400, detail=str(e))
    return vista, nombre, protocolo_pdf.InformeProtocolo(vista, _croquis, revisadas).build()


def _respuesta_pdf(id_proyecto: str, version: int, user, laminas=None) -> Response:
    email = user.get("email", "?")
    vista, _, pdf = _pdf(id_proyecto, version, email, laminas)
    audit(email, "protocolo_pdf", f"v{vista['protocolo']['version']}", "proyecto", id_proyecto)
    from urllib.parse import quote
    nombre = protocolo_pdf.nombre_archivo(vista)
    plano = nombre.encode("ascii", "replace").decode("ascii").replace('"', "'")
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f"inline; filename=\"{plano}\"; filename*=UTF-8''{quote(nombre)}"})


@router.get("/protocolo/obra/{id_proyecto}/pdf")
def pdf_del_protocolo(id_proyecto: str, version: int = 0, user=Depends(get_current_user)):
    """El PDF de la versión pedida (o de la última), para verlo en el navegador, imprimirlo o mandarlo."""
    _interno(user)
    return _respuesta_pdf(id_proyecto, version, user)


class PedirPdf(BaseModel):
    version: int = 0
    laminas: dict = {}


@router.post("/protocolo/obra/{id_proyecto}/pdf")
def pdf_con_dibujos(id_proyecto: str, datos: PedirPdf, user=Depends(get_current_user)):
    """El mismo PDF con lo dibujado: la pantalla manda los SVG del Detalle de armadura y de las tablas dibujadas."""
    _interno(user)
    return _respuesta_pdf(id_proyecto, datos.version, user, datos.laminas)


class EnviarProtocolo(BaseModel):
    version: int = 0
    para: str
    mensaje: str = ""
    laminas: dict = {}


@router.post("/protocolo/obra/{id_proyecto}/enviar")
def enviar_protocolo(id_proyecto: str, datos: EnviarProtocolo, user=Depends(get_current_user)):
    """Manda el PDF de la versión por correo (el correo de ArmaHub: mailer.py; la respuesta llega a quien lo
    mandó) y lo anota en el registro de envíos. Devuelve el registro."""
    _interno(user)
    email = user.get("email", "?")
    if not mailer.is_configured():
        raise HTTPException(status_code=503, detail="El correo de ArmaHub no está configurado.")
    try:
        para = protocolo.destinatarios(datos.para)
    except protocolo.ErrorProtocolo as e:
        raise HTTPException(status_code=e.codigo, detail=str(e))
    vista, nombre, pdf = _pdf(id_proyecto, datos.version, email, datos.laminas)
    asunto = protocolo.asunto_envio(vista)
    try:
        mailer.send_email(para, asunto, protocolo.html_envio(vista, datos.mensaje[:4000], nombre), reply_to=email,
                          attachments=[{"filename": protocolo_pdf.nombre_archivo(vista), "content": pdf}])
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=f"No se pudo enviar el correo: {str(e)[:200]}")
    p = vista["protocolo"]
    envios = _con_cursor(protocolo.registrar_envio, id_proyecto, p, para, asunto, email)
    audit(email, "protocolo_enviar", f"v{p['version']} a {', '.join(para)}"[:500], "proyecto", id_proyecto)
    return {"ok": True, "envios": envios}
