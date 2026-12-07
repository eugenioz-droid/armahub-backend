# -*- coding: utf-8 -*-
"""
OBRAS (caluga Obras, 4-dic-2026, SPECS §5) — las rutas. La lógica vive en obras_registro.py; acá el
permiso, la conexión y la bitácora (audit).

    GET  /obras/registro              las obras agregadas, cada una con su estado global      [interno]
    GET  /obras/registro/asa          «Agregar obra»: las obras de aSa (sin los gemelos BARRAS) [interno]
    POST /obras/registro/agregar      la obra de aSa entra a ArmaHub (obra_asa) y a Obras    [interno]
    POST /obras/registro/quitar       la obra sale de Obras (no borra nada más)                [admin]
    GET  /obras/registro/{job}        Estado de obra: estado global, aSa por estado, obras de ArmaHub [interno]
    GET  /obras/registro/{job}/edificio  Estado de obra: el Edificio de obra, de aSa en vivo           [interno]

Quién: cualquier usuario interno (usuario 4-dic); el cliente, no (tampoco pasa auth.CLIENTE_PUEDE).
"""
import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from . import edificio_obra, obra_asa, obras_registro as OR
from .asa import AsaError
from .auth import get_current_user, require_admin_or_admin_calidad
from .db import audit, get_conn
from .protocolo import es_interno

router = APIRouter(tags=["obras"])
log = logging.getLogger("armahub.obras_registro")


def _interno(user) -> None:
    if not es_interno(user.get("role")):
        raise HTTPException(status_code=403, detail="Obras es para los usuarios internos.")


@router.get("/obras/registro")
def lista(user=Depends(get_current_user)):
    _interno(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            return {"obras": OR.lista(cur), "admin": user.get("role") in ("admin", "admin_calidad")}


@router.get("/obras/registro/asa")
def obras_asa(user=Depends(get_current_user)):
    _interno(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            return {"obras": OR.obras_asa(cur)}


class ObraAsa(BaseModel):
    asa: str


@router.post("/obras/registro/agregar")
def agregar(datos: ObraAsa, user=Depends(get_current_user)):
    """La obra de aSa entra a ArmaHub por la única puerta (obra_asa.adoptar) y queda en Obras. Un gemelo
    «- BARRAS» no se agrega solo: va con su obra."""
    _interno(user)
    job = (datos.asa or "").strip()
    if OR.es_gemelo_barras(job):
        raise HTTPException(status_code=400, detail="Es el trabajo «- BARRAS»: agrega la obra principal.")
    email = user.get("email", "?")
    with get_conn() as conn:
        with conn.cursor() as cur:
            try:
                obra = obra_asa.adoptar(cur, job, email)
            except obra_asa.ObraNoAdoptable as e:
                raise HTTPException(status_code=e.codigo, detail=str(e))
            nueva = OR.agregar(cur, job, obra, email)
    if nueva:
        audit(email, "obras_agregar", f"aSa {job}", "proyecto", obra)
    return {"ok": True, "asa": job, "id": obra, "ya_estaba": not nueva}


@router.post("/obras/registro/quitar")
def quitar(datos: ObraAsa, admin=Depends(require_admin_or_admin_calidad)):
    job = (datos.asa or "").strip()
    with get_conn() as conn:
        with conn.cursor() as cur:
            if not OR.quitar(cur, job):
                raise HTTPException(status_code=404, detail="Esa obra no está en Obras.")
    audit(admin.get("email", "?"), "obras_quitar", f"aSa {job}", "proyecto", job)
    return {"ok": True}


@router.get("/obras/registro/{job}")
def ficha(job: str, user=Depends(get_current_user)):
    _interno(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            o = OR.ficha(cur, job)
    if not o:
        raise HTTPException(status_code=404, detail="Esa obra no está en Obras.")
    return o


@router.get("/obras/registro/{job}/edificio")
def edificio(job: str, response: Response, user=Depends(get_current_user)):
    """El edificio de la obra y de su «- BARRAS», sin auditar: el Edificio de obra, el componente común que
    también pinta Deep Audit (edificio_obra.edificio_vivo). aSa se lee entre dos conexiones a la base, nunca con
    una abierta; lo leído se guarda unos minutos (edificio_obra.leer_edificio). Cuánto tardó cada parte va en la cabecera Server-Timing y en el log."""
    _interno(user)
    t0 = time.perf_counter()
    with get_conn() as conn:
        with conn.cursor() as cur:
            if not OR.esta_agregada(cur, job):
                raise HTTPException(status_code=404, detail="Esa obra no está en Obras.")
            jobs = edificio_obra.jobs_de(cur, job)
    t1 = time.perf_counter()
    try:
        leido, guardado = edificio_obra.leer_edificio(jobs)
    except AsaError as e:
        raise HTTPException(status_code=502, detail="aSa no respondió: %s" % e)
    t2 = time.perf_counter()
    with get_conn() as conn:
        with conn.cursor() as cur:
            out = edificio_obra.edificio_vivo(cur, jobs, leido)
    t3 = time.perf_counter()
    response.headers["Server-Timing"] = 'base;dur=%.0f, asa;dur=%.0f;desc="%s", armar;dur=%.0f' % (
        1000 * (t1 - t0), 1000 * (t2 - t1), "guardado" if guardado else "aSa", 1000 * (t3 - t2))
    log.info("Estado de obra %s: base %.1f s, aSa %.1f s%s, armar %.1f s, %d CC", job, t1 - t0, t2 - t1,
             " (guardado)" if guardado else "", t3 - t2, len(out["foto"]))
    return out
